/* Draws the output of Scene.generate_data() with ThreeJS.
 *
 * Colors, highlights and texture projections follow POV-Ray's own formulas, so
 * a scene looks close to its POV-Ray render. Reflections, shadows of
 * transparent objects and iridescence turbulence are approximations.
 */
(() => {
  "use strict";

  const SEGMENTS = 64; // around spheres, cylinders, cones and sweeps
  const MAX_SHADOW_LIGHTS = 8; // each one uses a texture unit, of which 16 are guaranteed
  const MAX_REFLECTIVE_OBJECTS = 8; // each one redraws the scene six times per frame
  const PLANE_EXTENT = 5000; // in scene radii, far enough to look infinite

  const element = (id) => document.getElementById(id);
  const data = JSON.parse(element("scene-data").textContent);
  const vec = (values) => new THREE.Vector3(...values);

  // --- Data: arrays packed by svt/rendering/packing.py -----------------------

  /** An array of numbers, with one entry per frame if it is animated. */
  class PackedArray {
    constructor({ shape, animated }, values) {
      this.animated = animated;
      this.shape = animated ? shape.slice(1) : shape;
      this.size = this.shape.reduce((product, n) => product * n, 1);
      this.values = values;
    }

    /** The numbers of a frame in one flat array. */
    flat(frame) {
      const start = this.animated ? frame * this.size : 0;
      return this.values.subarray(start, start + this.size);
    }

    /** The numbers of a frame as a number, list or list of rows. */
    at(frame) {
      const flat = this.flat(frame);
      if (this.shape.length === 0) return flat[0];
      if (this.shape.length === 1) return Array.from(flat);
      const [rows, columns] = this.shape;
      return Array.from({ length: rows }, (_, i) =>
        Array.from(flat.subarray(i * columns, (i + 1) * columns)),
      );
    }
  }

  async function readBlock(node) {
    const text = atob(node.textContent);
    node.remove(); // the text is no longer needed, so free its memory
    const bytes = new Uint8Array(text.length);
    for (let i = 0; i < bytes.length; i++) bytes[i] = text.charCodeAt(i);
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    return new Uint8Array(await new Response(stream).arrayBuffer());
  }

  function readArray(reference, bytes) {
    const { packed, shape, order, offset, step } = reference;
    const [, start, planes] = packed;
    const count = shape.reduce((product, n) => product * n, 1);
    const stride = count / shape[0]; // differences are taken along the first axis
    const columns = offset.length;
    const integers = new Float64Array(stride);
    const changes = new Float64Array(stride);
    const isIndex = step.every(Number.isInteger) && offset.every((n) => Number.isInteger(n) && n >= 0);
    const values = isIndex ? new Uint32Array(count) : new Float32Array(count);
    for (let i = 0, k = 0, column = 0; i < count; i++) {
      let unsigned = 0;
      for (let plane = planes - 1; plane >= 0; plane--) {
        unsigned = unsigned * 256 + bytes[start + plane * count + i];
      }
      const difference = unsigned % 2 ? -(unsigned + 1) / 2 : unsigned / 2;
      changes[k] = order === 2 ? changes[k] + difference : difference;
      integers[k] += changes[k];
      values[i] = offset[column] + step[column] * integers[k];
      if (++k === stride) k = 0;
      if (++column === columns) column = 0;
    }
    return new PackedArray(reference, values);
  }

  /** Replace the packed arrays in the scene data, one block at a time. */
  async function unpackData() {
    const references = [];
    const collect = (parent) => {
      for (const [key, value] of Object.entries(parent)) {
        if (value === null || typeof value !== "object") continue;
        if (value.packed) (references[value.packed[0]] ||= []).push([parent, key, value]);
        else collect(value);
      }
    };
    collect(data);
    const nodes = document.querySelectorAll(".scene-block");
    for (let i = 0; i < nodes.length; i++) {
      const bytes = await readBlock(nodes[i]);
      for (const [parent, key, reference] of references[i]) parent[key] = readArray(reference, bytes);
    }
  }

  /** Value of an exported property at a frame, see Scene.generate_data. */
  function at(property, frame) {
    if (property instanceof PackedArray) return property.at(frame);
    if (property !== null && typeof property === "object" && "frames" in property) {
      return at(property.frames[frame], frame);
    }
    return property;
  }

  /** Like `at`, but with all numbers in one flat array. */
  function flatAt(property, frame) {
    if (property instanceof PackedArray) return property.flat(frame);
    if (property !== null && typeof property === "object" && "frames" in property) {
      return flatAt(property.frames[frame], frame);
    }
    return property === null ? null : property.flat();
  }

  function isAnimated(value) {
    if (value === null || typeof value !== "object" || Array.isArray(value)) return false;
    if (value instanceof PackedArray) return value.animated;
    return "frames" in value || Object.values(value).some(isAnimated);
  }

  // --- Material: POV-Ray's lighting model in a ThreeJS material -------------

  const VERTEX_DECLARATIONS = `
    varying vec3 vPoint;
    #ifdef POV_UV
      attribute vec2 povUv;
    #endif
    void main() {`;

  // Textures are projected from the world position, or for image-mapped meshes
  // from their UV vectors.
  const VERTEX_POINT = `
    #include <project_vertex>
    #ifdef POV_UV
      vPoint = vec3( povUv, 0.0 );
    #else
      vPoint = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;
    #endif`;

  // Moves the point that is looked up in the shadow map off the surface, toward
  // the light. ThreeJS moves it along the normal, which is wrong for the back
  // of a mesh.
  const VERTEX_SHADOW = `
    #if defined( USE_SHADOWMAP ) && NUM_POINT_LIGHT_SHADOWS > 0
      vec3 surfaceNormal = inverseTransformDirection( transformedNormal, viewMatrix );
      vec4 fromLight;
      #pragma unroll_loop_start
      for ( int i = 0; i < NUM_POINT_LIGHT_SHADOWS; i ++ ) {
        fromLight = pointShadowMatrix[ i ] * worldPosition;
        vPointShadowCoord[ i ] = fromLight - vec4( surfaceNormal * sign( dot( surfaceNormal, fromLight.xyz ) ) * pointLightShadows[ i ].shadowNormalBias, 0.0 );
      }
      #pragma unroll_loop_end
    #endif`;

  const FRAGMENT_DECLARATIONS = `
    varying vec3 vPoint;
    uniform float ambient, diffuseAmount, brilliance;
    uniform float specularAmount, roughness, phong, phongSize;
    uniform float metallic, reflectionAmount, metallicReflection;
    uniform float iridescence, iridescenceThickness, iridescenceTurbulence;
    uniform samplerCube reflectionMap;
    #ifdef POV_IMAGE_MAP
      uniform sampler2D imageMap;
    #endif
    #ifdef POV_BUMP_MAP
      uniform sampler2D bumpImage;
      uniform vec2 bumpImageSize;
      uniform float bumpSize;
    #endif

    // POV-Ray map types: 0 planar, 1 spherical, 2 cylindrical, 5 torus.
    vec2 mapPoint( const in vec3 p, const in int type ) {
      if ( type == 0 ) return p.xy;
      float u = fract( atan( p.z, p.x ) / PI2 );
      if ( type == 1 ) return vec2( u, 0.5 + asin( clamp( p.y / max( length( p ), 1e-9 ), - 1.0, 1.0 ) ) / PI );
      if ( type == 2 ) return vec2( u, p.y );
      return vec2( u, fract( 0.5 + atan( p.y, length( p.xz ) - 1.0 ) / PI2 ) );
    }

    // Derivatives that ignore the jump where an angle wraps around.
    vec2 mapGradient( const in vec2 gradient, const in int type ) {
      return type == 0 ? gradient : gradient - floor( gradient + 0.5 );
    }

    float hash( vec3 p ) {
      p = fract( p * 0.3183099 + 0.1 );
      p *= 17.0;
      return fract( p.x * p.y * p.z * ( p.x + p.y + p.z ) );
    }

    float valueNoise( const in vec3 p ) {
      vec3 i = floor( p );
      vec3 f = p - i;
      f = f * f * ( 3.0 - 2.0 * f );
      return mix(
        mix( mix( hash( i ), hash( i + vec3( 1, 0, 0 ) ), f.x ),
             mix( hash( i + vec3( 0, 1, 0 ) ), hash( i + vec3( 1, 1, 0 ) ), f.x ), f.y ),
        mix( mix( hash( i + vec3( 0, 0, 1 ) ), hash( i + vec3( 1, 0, 1 ) ), f.x ),
             mix( hash( i + vec3( 0, 1, 1 ) ), hash( i + vec3( 1, 1, 1 ) ), f.x ), f.y ), f.z );
    }

    vec3 iridescentTint( const in float cosLight, const in float cosEye ) {
      if ( iridescence <= 0.0 ) return vec3( 1.0 );
      float thickness = iridescenceThickness;
      if ( iridescenceTurbulence != 0.0 ) {
        float noise = 0.0, weight = 1.0, scale = 1.0;
        for ( int i = 0; i < 5; i ++ ) {
          noise += weight * valueNoise( vPoint * scale );
          weight *= 0.5;
          scale *= 2.0;
        }
        thickness *= 1.0 + iridescenceTurbulence * ( 2.0 * noise - 1.0 );
      }
      float phase = PI2 * thickness * ( abs( cosLight ) + abs( cosEye ) );
      return 1.0 + iridescence * cos( phase / vec3( 0.70, 0.52, 0.48 ) );
    }

    // Metallic highlights and reflections take the surface color, except at
    // grazing angles.
    vec3 metallicTint( const in float cosAngle, const in vec3 surface, const in float amount ) {
      float x = acos( clamp( cosAngle, - 1.0, 1.0 ) ) / ( 0.5 * PI ) - 1.12;
      float fresnel = saturate( 0.014567225 / ( x * x ) - 0.011612903 );
      return 1.0 + amount * ( 1.0 - fresnel ) * ( surface - 1.0 );
    }

    void addLight( const in IncidentLight light, const in bool highlights, const in vec3 normal, const in vec3 eye, const in vec3 surface, const in float opacity, inout ReflectedLight result ) {
      float cosLight = dot( normal, light.direction );
      if ( cosLight <= 0.0 ) return;
      vec3 tint = iridescentTint( cosLight, dot( normal, eye ) );
      result.directDiffuse += tint * light.color * surface * diffuseAmount * opacity * pow( cosLight, brilliance );
      if ( ! highlights ) return;
      float amount = 0.0;
      float cosReflected = dot( reflect( - eye, normal ), light.direction );
      if ( phong > 0.0 && cosReflected > 0.0 ) amount += phong * pow( cosReflected, phongSize );
      float cosHalfway = dot( normalize( eye + light.direction ), normal );
      if ( specularAmount > 0.0 && cosHalfway > 0.0 ) amount += specularAmount * pow( cosHalfway, 1.0 / max( roughness, 1e-4 ) );
      result.directSpecular += amount * tint * light.color * metallicTint( cosLight, surface, metallic );
    }

    // "decay" marks lights without highlights, see createLight.
    #define RE_Direct( light, position, normal, eye, coatNormal, material, result ) addLight( light, pointLight.decay == 0.0, normal, eye, diffuseColor.rgb, diffuseColor.a, result )
    `;

  const FRAGMENT_IMAGE_MAP = `
    #ifdef POV_IMAGE_MAP
    {
      vec2 mapUv = mapPoint( vPoint, POV_IMAGE_MAP );
      vec2 dx = mapGradient( dFdx( mapUv ), POV_IMAGE_MAP );
      vec2 dy = mapGradient( dFdy( mapUv ), POV_IMAGE_MAP );
      // POV-Ray reads the pixel that starts at mapUv. When several pixels are
      // averaged, that takes half a pixel to center on it.
      vec2 size = vec2( textureSize( imageMap, 0 ) );
      bool averaged = max( length( dx * size ), length( dy * size ) ) > 1.0;
      diffuseColor = textureGrad( imageMap, mapUv + ( averaged ? 0.5 : 0.01 ) / size, dx, dy );
    }
    #endif`;

  const FRAGMENT_BUMP_MAP = `
    #ifdef POV_BUMP_MAP
    {
      vec2 mapUv = mapPoint( vPoint, 0 );
      vec2 dx = dFdx( mapUv ), dy = dFdy( mapUv );
      vec2 pixel = 1.0 / bumpImageSize;
      mapUv += 0.5 * pixel;
      const vec3 gray = vec3( 0.297, 0.589, 0.114 );
      float h1 = bumpSize * dot( gray, textureGrad( bumpImage, mapUv, dx, dy ).rgb );
      float h2 = bumpSize * dot( gray, textureGrad( bumpImage, mapUv + pixel * vec2( - 1, - 1 ), dx, dy ).rgb );
      float h3 = bumpSize * dot( gray, textureGrad( bumpImage, mapUv + pixel * vec2( 1, - 1 ), dx, dy ).rgb );
      vec3 bump = normalize( cross( vec3( 2.0, h3 - h2, 0.0 ), vec3( 1.0, h1 - h2, - 1.0 ) ) );
      vec3 up = inverseTransformDirection( normal, viewMatrix );
      vec3 side = cross( up, vec3( 0.0, 1.0, 0.0 ) );
      side = length( side ) < 1e-6 ? vec3( 1.0, 0.0, 0.0 ) : normalize( side );
      vec3 forward = normalize( cross( side, up ) );
      vec3 bumped = side * bump.x + up * bump.y - forward * bump.z;
      normal = normalize( ( viewMatrix * vec4( bumped, 0.0 ) ).xyz );
    }
    #endif`;

  // The result is premultiplied, because transparency dims the surface color
  // but not its highlights and reflections.
  const FRAGMENT_OUTPUT = `
    #ifdef OPAQUE
      diffuseColor.a = 1.0;
    #endif
    vec3 total = diffuseColor.rgb * ambient * diffuseColor.a + reflectedLight.directDiffuse + reflectedLight.directSpecular;
    if ( reflectionAmount > 0.0 ) {
      vec3 mirrored = reflect( - geometryViewDir, normal );
      float cosEye = dot( geometryViewDir, normal );
      total += reflectionAmount
        * textureCube( reflectionMap, inverseTransformDirection( mirrored, viewMatrix ) ).rgb
        * metallicTint( cosEye, diffuseColor.rgb, metallicReflection )
        * iridescentTint( dot( mirrored, normal ), cosEye );
    }
    gl_FragColor = vec4( total, diffuseColor.a );`;

  function replaceOnce(source, search, replacement) {
    if (!source.includes(search)) throw new Error(`ThreeJS shader has no "${search}"`);
    return source.replace(search, () => replacement);
  }

  function patchShader(shader) {
    let { vertexShader, fragmentShader } = shader;
    vertexShader = replaceOnce(vertexShader, "void main() {", VERTEX_DECLARATIONS);
    vertexShader = replaceOnce(vertexShader, "#include <project_vertex>", VERTEX_POINT);
    vertexShader = replaceOnce(vertexShader, "#include <shadowmap_vertex>", VERTEX_SHADOW);
    for (const [search, replacement] of [
      ["#include <lights_phong_pars_fragment>", "varying vec3 vViewPosition;" + FRAGMENT_DECLARATIONS],
      ["#include <map_fragment>", FRAGMENT_IMAGE_MAP],
      ["#include <normal_fragment_maps>", FRAGMENT_BUMP_MAP],
      ["#include <lights_phong_fragment>", ""],
      ["#include <opaque_fragment>", FRAGMENT_OUTPUT],
      ["#include <premultiplied_alpha_fragment>", ""],
    ]) {
      fragmentShader = replaceOnce(fragmentShader, search, replacement);
    }
    Object.assign(shader, { vertexShader, fragmentShader });
    Object.assign(shader.uniforms, this.userData.uniforms);
  }

  function createMaterial(item, textures) {
    const defines = {};
    const uniforms = { reflectionMap: { value: null } };
    if (item.image_map) {
      defines.POV_IMAGE_MAP = item.image_map.type;
      uniforms.imageMap = { value: textures[item.image_map.path] };
      if (item.type === "mesh") defines.POV_UV = "";
    }
    if (item.bump_map) {
      const { width, height } = data.images[item.bump_map.path];
      defines.POV_BUMP_MAP = "";
      uniforms.bumpImage = { value: textures[item.bump_map.path] };
      uniforms.bumpImageSize = { value: [width, height] };
      uniforms.bumpSize = { value: item.bump_map.size };
    }
    for (const name of [
      "ambient", "diffuseAmount", "brilliance", "specularAmount", "roughness", "phong",
      "phongSize", "metallic", "reflectionAmount", "metallicReflection", "iridescence",
      "iridescenceThickness", "iridescenceTurbulence",
    ]) {
      uniforms[name] = { value: 0 };
    }
    const material = new THREE.MeshPhongMaterial({
      side: THREE.DoubleSide,
      premultipliedAlpha: true,
      vertexColors: item.type === "mesh" && Boolean(item.face_color) && !item.image_map,
    });
    material.defines = { ...material.defines, ...defines };
    material.userData.uniforms = uniforms;
    material.onBeforeCompile = patchShader;
    return material;
  }

  function setTransparent(material, transparent, depthWrite = !transparent) {
    if (material.transparent !== transparent) material.needsUpdate = true;
    material.transparent = transparent;
    material.depthWrite = depthWrite;
  }

  function updateMaterial(material, item, frame) {
    const { finish } = item;
    const { uniforms } = material.userData;
    uniforms.ambient.value = at(finish.ambient, frame);
    uniforms.diffuseAmount.value = at(finish.diffuse, frame);
    uniforms.brilliance.value = at(finish.brilliance, frame);
    uniforms.specularAmount.value = at(finish.specular, frame);
    uniforms.roughness.value = at(finish.roughness, frame);
    uniforms.phong.value = at(finish.phong, frame);
    uniforms.phongSize.value = at(finish.phong_size, frame);
    uniforms.metallic.value = Number(finish.metallic);
    uniforms.reflectionAmount.value = at(finish.reflection, frame);
    uniforms.metallicReflection.value = Number(finish.metallic_reflection);
    uniforms.iridescence.value = at(finish.iridescence, frame);
    uniforms.iridescenceThickness.value = at(finish.iridescence_thickness, frame);
    uniforms.iridescenceTurbulence.value = at(finish.iridescence_turbulence, frame);

    if (item.image_map) {
      const { alpha } = data.images[item.image_map.path];
      setTransparent(material, alpha, true);
    } else if (!material.vertexColors) {
      material.color.setRGB(...at(item.color, frame));
      material.opacity = 1 - at(item.transmit, frame);
      setTransparent(material, material.opacity < 1);
    }
  }

  // --- Geometry -------------------------------------------------------------

  const unitSphere = new THREE.SphereGeometry(1, SEGMENTS, SEGMENTS / 2);
  const UP = new THREE.Vector3(0, 1, 0);

  function replaceGeometry(mesh, geometry) {
    mesh.geometry.dispose();
    mesh.geometry = geometry;
  }

  function placeFrustum(mesh, start, startRadius, end, endRadius, open) {
    const axis = vec(end).sub(vec(start));
    const height = axis.length();
    replaceGeometry(
      mesh,
      new THREE.CylinderGeometry(endRadius, startRadius, height, SEGMENTS, 1, open),
    );
    mesh.position.copy(vec(start)).addScaledVector(axis, 0.5);
    mesh.quaternion.setFromUnitVectors(UP, height > 0 ? axis.normalize() : UP);
  }

  /** A disc whose rings grow with distance, so that it stays precise nearby. */
  function planeGeometry() {
    const rings = 32;
    const positions = [0, 0, 0];
    const normals = [0, 1, 0];
    const index = [];
    for (let ring = 0; ring < rings; ring++) {
      const radius = 0.01 * (PLANE_EXTENT / 0.01) ** (ring / (rings - 1));
      for (let i = 0; i < SEGMENTS; i++) {
        const angle = (2 * Math.PI * i) / SEGMENTS;
        positions.push(radius * Math.cos(angle), 0, radius * Math.sin(angle));
        normals.push(0, 1, 0);
        const a = 1 + ring * SEGMENTS + i;
        const b = 1 + ring * SEGMENTS + ((i + 1) % SEGMENTS);
        if (ring === 0) index.push(0, b, a);
        else index.push(a, a - SEGMENTS, b, b, a - SEGMENTS, b - SEGMENTS);
      }
    }
    return buildGeometry(positions, normals, index);
  }

  function buildGeometry(positions, normals, index) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(positions), 3));
    geometry.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(normals), 3));
    if (index) geometry.setIndex(index);
    return geometry;
  }

  // Rows weight four consecutive control points for u^3, u^2, u and 1.
  const SPLINES = {
    cubic_spline: [
      [-0.5, 1.5, -1.5, 0.5],
      [1, -2.5, 2, -0.5],
      [-0.5, 0, 0.5, 0],
      [0, 1, 0, 0],
    ],
    b_spline: [
      [-1 / 6, 0.5, -0.5, 1 / 6],
      [0.5, -1, 0.5, 0],
      [-0.5, 0, 0.5, 0],
      [1 / 6, 2 / 3, 1 / 6, 0],
    ],
  };

  /** Center, radius and their derivatives along a sweep, split into segments. */
  function sampleSweep(points, radii, method) {
    const controls = points.map((point, i) => [...point, radii[i]]);
    const segments = [];
    const matrix = SPLINES[method];
    if (!matrix) {
      for (let i = 0; i + 1 < controls.length; i++) {
        const slope = controls[i].map((value, k) => controls[i + 1][k] - value);
        if (Math.hypot(...slope.slice(0, 3)) === 0) continue;
        segments.push([
          { value: controls[i], slope },
          { value: controls[i + 1], slope },
        ]);
      }
      return segments;
    }
    if (controls.length < 4) throw new Error(`A ${method} sweep needs at least 4 points`);
    const steps = 24;
    for (let i = 0; i + 3 < controls.length; i++) {
      const coefficients = matrix.map((row) =>
        [0, 1, 2, 3].map((k) => row.reduce((sum, w, j) => sum + w * controls[i + j][k], 0)),
      );
      const [a, b, c, d] = coefficients;
      const samples = [];
      for (let step = 0; step <= steps; step++) {
        const u = step / steps;
        samples.push({
          value: [0, 1, 2, 3].map((k) => ((a[k] * u + b[k]) * u + c[k]) * u + d[k]),
          slope: [0, 1, 2, 3].map((k) => (3 * a[k] * u + 2 * b[k]) * u + c[k]),
        });
      }
      segments.push(samples);
    }
    return segments;
  }

  /** Surface swept by a sphere: the circles where each sphere touches the
   * envelope, joined into one tube with rounded ends and corners. */
  function sweepGeometry(points, radii, method) {
    const positions = [];
    const normals = [];
    const index = [];
    const tangent = new THREE.Vector3();
    const previous = new THREE.Vector3();
    const side = new THREE.Vector3();
    const other = new THREE.Vector3();
    const turn = new THREE.Quaternion();
    let rings = 0;
    let last = null;

    // A circle on the sphere, at an angle from the direction of travel.
    const addRing = (center, radius, angle) => {
      other.crossVectors(tangent, side);
      for (let i = 0; i < SEGMENTS; i++) {
        const around = (2 * Math.PI * i) / SEGMENTS;
        const normal = tangent
          .clone()
          .multiplyScalar(Math.cos(angle))
          .addScaledVector(side, Math.sin(angle) * Math.cos(around))
          .addScaledVector(other, Math.sin(angle) * Math.sin(around));
        normals.push(normal.x, normal.y, normal.z);
        positions.push(
          center[0] + radius * normal.x,
          center[1] + radius * normal.y,
          center[2] + radius * normal.z,
        );
        if (rings > 0) {
          const a = rings * SEGMENTS + i;
          const b = rings * SEGMENTS + ((i + 1) % SEGMENTS);
          index.push(a, a - SEGMENTS, b, b, a - SEGMENTS, b - SEGMENTS);
        }
      }
      rings++;
    };

    const capSteps = 12;
    for (const { value, slope } of sampleSweep(points, radii, method).flat()) {
      const speed = Math.hypot(slope[0], slope[1], slope[2]);
      if (speed > 1e-12) tangent.set(slope[0], slope[1], slope[2]).divideScalar(speed);
      else if (last) tangent.copy(previous);
      else tangent.copy(UP);
      const radius = value[3];
      const cosine = speed > 1e-12 ? -slope[3] / speed : 0;
      const angle = Math.acos(Math.min(1, Math.max(-1, cosine)));

      if (!last) {
        side.set(1, 0, 0);
        if (Math.abs(tangent.x) > 0.9) side.set(0, 1, 0);
        side.addScaledVector(tangent, -side.dot(tangent)).normalize();
        for (let i = 0; i < capSteps; i++) {
          addRing(value, radius, Math.PI + ((angle - Math.PI) * i) / capSteps);
        }
      } else {
        // Turn the circle with the path, in small steps at sharp corners.
        const target = tangent.clone();
        const bend = previous.angleTo(target);
        const steps = Math.max(1, Math.ceil(bend / 0.15));
        const from = previous.clone();
        const startSide = side.clone();
        turn.setFromUnitVectors(from, target);
        for (let i = 1; i <= steps; i++) {
          const partial = new THREE.Quaternion().slerp(turn, i / steps);
          tangent.copy(from).applyQuaternion(partial);
          side.copy(startSide).applyQuaternion(partial);
          const blend = last.angle + ((angle - last.angle) * i) / steps;
          if (i < steps) addRing(value, radius, blend);
        }
        tangent.copy(target);
        side.addScaledVector(tangent, -side.dot(tangent)).normalize();
      }
      addRing(value, radius, angle);
      previous.copy(tangent);
      last = { value, radius, angle };
    }
    if (last) {
      for (let i = 1; i <= capSteps; i++) {
        addRing(last.value, last.radius, last.angle * (1 - i / capSteps));
      }
    }
    return buildGeometry(positions, normals, index);
  }

  function meshGeometry(item, frame) {
    const vertices = flatAt(item.vertices, frame);
    const faces = flatAt(item.faces_indices, frame);
    const vertexNormals = flatAt(item.vertex_normals, frame);
    const uvs = item.image_map ? flatAt(item.uv_vectors, frame) : null;
    const palette = !item.image_map && item.face_color ? flatAt(item.face_color.list, frame) : null;
    const paletteIndices = palette ? flatAt(item.face_color.indices, frame) : null;

    // Opaque faces come first, because transparent ones are drawn separately.
    const faceCount = faces.length / 3;
    let order = Array.from({ length: faceCount }, (_, i) => i);
    let opaqueCount = faceCount;
    if (palette) {
      const isOpaque = (i) => palette[4 * paletteIndices[i] + 3] <= 0;
      const opaque = order.filter(isOpaque);
      opaqueCount = opaque.length;
      order = opaque.concat(order.filter((i) => !isOpaque(i)));
    }

    const corners = faceCount * 3;
    const positions = new Float32Array(corners * 3);
    const normals = vertexNormals ? new Float32Array(corners * 3) : null;
    const uvArray = uvs ? new Float32Array(corners * 2) : null;
    const colors = palette ? new Float32Array(corners * 4) : null;
    let corner = 0;
    for (const face of order) {
      for (let i = 0; i < 3; i++) {
        const vertex = faces[3 * face + i];
        for (let k = 0; k < 3; k++) {
          positions[3 * corner + k] = vertices[3 * vertex + k];
          if (normals) normals[3 * corner + k] = vertexNormals[3 * vertex + k];
          if (colors) colors[4 * corner + k] = palette[4 * paletteIndices[face] + k];
        }
        if (colors) colors[4 * corner + 3] = 1 - palette[4 * paletteIndices[face] + 3];
        if (uvArray) {
          uvArray[2 * corner] = uvs[2 * vertex];
          uvArray[2 * corner + 1] = uvs[2 * vertex + 1];
        }
        corner++;
      }
    }
    const geometry = new THREE.BufferGeometry();
    const add = (name, array, size) => {
      if (array) geometry.setAttribute(name, new THREE.BufferAttribute(array, size));
    };
    add("position", positions, 3);
    add("normal", normals, 3);
    if (!normals) geometry.computeVertexNormals(); // one per face, as no corner is shared
    add("povUv", uvArray, 2);
    add("color", colors, 4);
    if (palette) {
      geometry.addGroup(0, opaqueCount * 3, 0);
      geometry.addGroup(opaqueCount * 3, corners - opaqueCount * 3, 1);
    }
    return geometry;
  }

  const placeObject = {
    sphere(mesh, item, frame) {
      mesh.position.set(...at(item.position, frame));
      mesh.scale.setScalar(Math.max(at(item.radius, frame), 1e-9));
    },
    cylinder(mesh, item, frame) {
      const radius = at(item.radius, frame);
      placeFrustum(mesh, at(item.start_position, frame), radius, at(item.end_position, frame), radius, false);
    },
    cone(mesh, item, frame) {
      placeFrustum(
        mesh,
        at(item.base_position, frame), at(item.base_radius, frame),
        at(item.cap_position, frame), at(item.cap_radius, frame),
        item.open,
      );
    },
    plane(mesh, item, frame) {
      const normal = vec(at(item.normal, frame)).normalize();
      mesh.quaternion.setFromUnitVectors(UP, normal);
      mesh.userData.plane = { normal, distance: at(item.distance, frame) };
    },
    sphere_sweep(mesh, item, frame) {
      replaceGeometry(
        mesh,
        sweepGeometry(at(item.position, frame), at(item.radius, frame), item.interpolation_method),
      );
    },
    mesh(mesh, item, frame) {
      replaceGeometry(mesh, meshGeometry(item, frame));
    },
  };

  const TEXTURE_FIELDS = ["color", "transmit", "finish", "image_map", "bump_map"];

  /** Create one exported object and a function that moves it to a frame. */
  function createObject(item, textures) {
    if (!(item.type in placeObject)) throw new Error(`Unknown object type "${item.type}"`);
    const material = createMaterial(item, textures);
    let materials = [material];
    if (material.vertexColors) {
      materials.push(createMaterial(item, textures));
      setTransparent(materials[1], true);
    }
    const geometry = { sphere: unitSphere, plane: item.type === "plane" ? planeGeometry() : null }[item.type];
    const mesh = new THREE.Mesh(
      geometry || new THREE.BufferGeometry(),
      materials.length > 1 ? materials : material,
    );
    mesh.name = item.name;
    mesh.receiveShadow = true;
    mesh.frustumCulled = item.type !== "plane";

    const shape = Object.fromEntries(
      Object.entries(item).filter(([name]) => !TEXTURE_FIELDS.includes(name)),
    );
    const isMoving = isAnimated(shape);
    let placed = false;
    const update = (frame) => {
      if (isMoving || !placed) placeObject[item.type](mesh, item, frame);
      placed = true;
      for (const entry of materials) updateMaterial(entry, item, frame);
      // ThreeJS shadows are all or nothing, so mostly transparent objects cast none.
      mesh.castShadow = item.shadow && item.type !== "plane" && material.opacity > 0.501;
    };
    return { item, mesh, materials, update };
  }

  function createLight(item, castShadow) {
    const light = new THREE.PointLight(0xffffff, 1, 0, item.shadow ? 0 : 1e-7);
    // POV-Ray's shadowless lights create no highlights either. The shader reads
    // that from the decay, which is too small here to dim the light.
    light.castShadow = castShadow;
    light.shadow.mapSize.set(2048, 2048);
    const update = (frame) => {
      light.position.set(...at(item.location, frame));
      light.color.setRGB(...at(item.color, frame));
    };
    return { light, update };
  }

  async function loadTextures() {
    const textures = {};
    // POV-Ray does not smooth enlarged images. Bumps look better smoothed.
    const bumpPaths = Object.fromEntries(data.objects.flatMap(({ bump_map }) => (bump_map ? [[bump_map.path, 1]] : [])));
    await Promise.all(
      Object.entries(data.images).map(async ([path, { uri }]) => {
        const image = new Image();
        image.src = uri;
        await image.decode();
        const texture = new THREE.Texture(image);
        texture.magFilter = path in bumpPaths ? THREE.LinearFilter : THREE.NearestFilter;
        texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
        texture.needsUpdate = true;
        textures[path] = texture;
      }),
    );
    return textures;
  }

  // --- Page -----------------------------------------------------------------

  async function start() {
    const view = element("view");
    // POV-Ray 3.6 scenes, which SVT writes, compute directly in display colors.
    THREE.ColorManagement.enabled = false;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.autoUpdate = false;
    await unpackData();
    const textures = await loadTextures();

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera();
    const objects = data.objects.map((item) => createObject(item, textures));
    const shadowCount = data.lights.filter((item) => item.shadow).length;
    if (shadowCount > MAX_SHADOW_LIGHTS) {
      console.warn(`Only the first ${MAX_SHADOW_LIGHTS} of ${shadowCount} lights cast shadows`);
    }
    let shadowsLeft = MAX_SHADOW_LIGHTS;
    const lights = data.lights.map((item) => createLight(item, item.shadow && shadowsLeft-- > 0));
    for (const { mesh } of objects) scene.add(mesh);
    for (const { light } of lights) scene.add(light);

    // Each reflective object sees the scene from its own center. Planes have
    // none, so they are drawn without reflections.
    const reflective = objects.filter(({ item }) => {
      const { reflection } = item.finish;
      return item.type !== "plane" && data.times.some((_, i) => at(reflection, i) > 0);
    });
    if (reflective.length > MAX_REFLECTIVE_OBJECTS) {
      console.warn(`Only the first ${MAX_REFLECTIVE_OBJECTS} of ${reflective.length} reflective objects show reflections`);
    }
    const probes = reflective.slice(0, MAX_REFLECTIVE_OBJECTS).map((object) => {
      const target = new THREE.WebGLCubeRenderTarget(512, {
        generateMipmaps: true,
        minFilter: THREE.LinearMipmapLinearFilter,
      });
      const cube = new THREE.CubeCamera(0.01, 1000, target);
      for (const material of object.materials) {
        material.userData.uniforms.reflectionMap.value = target.texture;
      }
      return { object, cube };
    });

    const pixel = new THREE.WebGLRenderTarget(1, 1);

    const lastFrame = data.times.length - 1;
    let frame = 0;
    let followed = -1; // index of the exported camera on screen, or -1 when free
    let controls = null;
    let target = new THREE.Vector3();
    let radius = 1; // of a sphere around everything except planes
    const center = new THREE.Vector3();
    let renderQueued = false;
    let reflectionsStale = true;

    function measureScene() {
      const spheres = objects
        .filter(({ item }) => item.type !== "plane")
        .map(({ mesh }) => {
          mesh.updateMatrixWorld();
          if (!mesh.geometry.boundingSphere) mesh.geometry.computeBoundingSphere();
          return mesh.geometry.boundingSphere.clone().applyMatrix4(mesh.matrixWorld);
        })
        .filter((sphere) => sphere.radius >= 0);
      if (spheres.length === 0) {
        center.set(0, 0, 0);
        radius = 1;
        return;
      }
      const low = new THREE.Vector3(Infinity, Infinity, Infinity);
      const high = low.clone().negate();
      for (const sphere of spheres) {
        low.min(sphere.center.clone().subScalar(sphere.radius));
        high.max(sphere.center.clone().addScalar(sphere.radius));
      }
      center.addVectors(low, high).multiplyScalar(0.5);
      radius = Math.max(high.distanceTo(low) / 2, 1e-6);
    }

    function setClipping() {
      const distance = camera.position.distanceTo(center);
      const reach = Math.max(distance, radius);
      camera.near = reach / 1000;
      camera.far = 2 * PLANE_EXTENT * reach;
      camera.updateProjectionMatrix();
    }

    /** Slide planes under the camera, so that their edge stays out of sight. */
    function placePlanes() {
      const reach = Math.max(camera.position.distanceTo(center), radius);
      for (const { mesh } of objects) {
        const { plane } = mesh.userData;
        if (!plane) continue;
        const height = camera.position.dot(plane.normal) - plane.distance;
        mesh.position.copy(camera.position).addScaledVector(plane.normal, -height);
        mesh.scale.setScalar(reach);
      }
    }

    function updateReflections() {
      if (probes.length === 0) return;
      // Update the shadows first, while no object is hidden from its own probe.
      renderer.setRenderTarget(pixel);
      renderer.render(scene, camera);
      renderer.setRenderTarget(null);
      for (const { object, cube } of probes) {
        const { boundingSphere } = object.mesh.geometry;
        cube.position.copy(boundingSphere.center).applyMatrix4(object.mesh.matrixWorld);
        for (const face of cube.children) {
          face.near = radius / 1000;
          face.far = 1000 * radius;
          face.updateProjectionMatrix();
        }
        object.mesh.visible = false;
        cube.update(renderer, scene);
        object.mesh.visible = true;
      }
    }

    function render() {
      renderQueued = false;
      setClipping();
      placePlanes();
      if (reflectionsStale) updateReflections();
      reflectionsStale = false;
      renderer.render(scene, camera);
    }

    function requestRender() {
      if (renderQueued) return;
      renderQueued = true;
      requestAnimationFrame(render);
    }

    /** OrbitControls reads the up direction only when it is created. */
    function resetControls() {
      if (controls) controls.dispose();
      controls = new THREE.OrbitControls(camera, renderer.domElement);
      controls.addEventListener("start", () => selectCamera(-1));
      controls.addEventListener("change", requestRender);
    }

    function applyCamera() {
      if (followed < 0) return;
      const item = data.cameras[followed];
      const up = vec(at(item.sky, frame)).normalize();
      const turned = !controls || up.distanceTo(camera.up) > 1e-6;
      camera.up.copy(up);
      camera.position.set(...at(item.location, frame));
      target = vec(at(item.look_at, frame));
      if (turned) resetControls();
      controls.target.copy(target);
      camera.lookAt(target);
    }

    let horizontalAngle = 50;
    function resize() {
      const width = Math.max(view.clientWidth, 1);
      const height = Math.max(view.clientHeight, 1);
      renderer.setSize(width, height);
      camera.aspect = width / height;
      // SVT cameras fix the horizontal field of view, ThreeJS the vertical one.
      const half = Math.tan((horizontalAngle * Math.PI) / 360) / camera.aspect;
      camera.fov = (Math.atan(half) * 360) / Math.PI;
      camera.updateProjectionMatrix();
      render();
    }

    /** Follow an exported camera, or leave the view where it is for -1. */
    function selectCamera(index) {
      followed = index;
      element("camera").value = String(index);
      if (index < 0) return;
      const item = data.cameras[index];
      horizontalAngle = item.angle;
      lights.forEach(({ light }, i) => {
        light.visible = item.lights.includes(i);
      });
      renderer.shadowMap.needsUpdate = true;
      reflectionsStale = true;
      applyCamera();
      resize();
    }

    function setFrame(next) {
      frame = next;
      const [r, g, b, transmit] = at(data.background.color, frame);
      // Only transparent backgrounds use the alpha channel, as in POV-Ray.
      renderer.setClearColor(new THREE.Color(r, g, b), data.background.transparent ? 1 - transmit : 1);
      for (const object of objects) object.update(frame);
      for (const light of lights) light.update(frame);
      measureScene();
      for (const { light } of lights) {
        const distance = light.position.distanceTo(center);
        // Depth is measured along the axes, which can shorten it by sqrt(3).
        light.shadow.camera.near = Math.max(0.5 * (distance - radius), radius / 100);
        light.shadow.camera.far = distance + 20 * radius;
        light.shadow.camera.updateProjectionMatrix();
        // Shift by about the size of a shadow map pixel, to avoid false shadows.
        const shift = (3 * distance) / light.shadow.mapSize.x;
        light.shadow.normalBias = shift;
        light.shadow.bias = (-shift * light.shadow.camera.near) / distance ** 2;
      }
      renderer.shadowMap.needsUpdate = true;
      reflectionsStale = true;
      applyCamera();
      element("slider").value = String(frame);
      const label = `t = ${Number(data.times[frame].toPrecision(6))}`;
      element("time").textContent = label;
      element("slider").setAttribute("aria-valuetext", label);
      requestRender();
    }

    // --- Shared time, when the page is embedded in another one ---

    const embedded = window.parent !== window;
    // Times received before the page around has accepted an action are outdated.
    let unaccepted = 0;

    function sendTime(event) {
      if (!embedded) return;
      if (event === "control") unaccepted += 1;
      window.parent.postMessage({ source: "svt-scene", event, time: data.times[frame] }, "*");
    }

    function receiveTime(time) {
      if (unaccepted > 0) return;
      setPlaying(false);
      let nearest = 0;
      data.times.forEach((value, i) => {
        if (Math.abs(value - time) < Math.abs(data.times[nearest] - time)) nearest = i;
      });
      if (nearest !== frame) setFrame(nearest);
    }

    let playing = false;
    let frameStart = 0;
    const frameDuration = (index) => {
      const next = Math.min(index + 1, lastFrame);
      const seconds = data.times[next] - data.times[next - 1];
      return 1000 * (seconds > 0 ? seconds : 0.05);
    };

    function advance(now) {
      if (!playing) return;
      let next = frame;
      // After a pause, such as a hidden tab, continue instead of catching up.
      if (now - frameStart > 1000 + frameDuration(next)) frameStart = now - frameDuration(next);
      while (now - frameStart >= frameDuration(next)) {
        frameStart += frameDuration(next);
        next = next === lastFrame ? 0 : next + 1;
      }
      if (next !== frame) {
        setFrame(next);
        sendTime("time");
      }
      requestAnimationFrame(advance);
    }

    function setPlaying(value) {
      if (value === playing) return;
      playing = value;
      element("play").textContent = playing ? "Pause" : "Play";
      if (playing) {
        frameStart = performance.now();
        requestAnimationFrame(advance);
      }
    }

    const picker = element("camera");
    data.cameras.forEach((item, i) => picker.add(new Option(item.name, String(i))));
    picker.add(new Option("Free view", "-1"));
    picker.addEventListener("change", () => selectCamera(Number(picker.value)));

    element("timeline").hidden = lastFrame === 0;
    element("slider").max = String(lastFrame);
    element("slider").addEventListener("input", () => {
      setPlaying(false);
      setFrame(Number(element("slider").value));
      sendTime("control");
    });
    element("play").addEventListener("click", () => {
      setPlaying(!playing);
      sendTime("control");
    });

    view.prepend(renderer.domElement);
    setFrame(0);
    if (data.cameras.length > 0) {
      selectCamera(0);
    } else {
      camera.position.copy(center).add(new THREE.Vector3(0, radius, -3 * radius));
      resetControls();
      controls.target.copy(center);
      camera.lookAt(center);
      selectCamera(-1);
      resize();
    }
    new ResizeObserver(resize).observe(view);
    element("message").hidden = true;

    window.addEventListener("message", (event) => {
      if (!embedded || event.source !== window.parent) return;
      if (!event.data || event.data.source !== "svt-dashboard") return;
      if (event.data.event === "accepted") unaccepted -= 1;
      else if (event.data.event === "time") receiveTime(event.data.time);
    });
    sendTime("ready");
  }

  start().catch((error) => {
    console.error(error);
    element("message").hidden = false;
    element("message").textContent = `This scene could not be displayed.\n${error.message}`;
  });
})();
