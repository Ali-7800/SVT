# Interactive viewer

`Scene.render_interactive()` combines these files into one HTML page:

- `template.html`: page layout and styles.
- `viewer.js`: draws the data from `Scene.generate_data()` with ThreeJS. Edit it directly, there is no build step.
- `three.min.js`: the parts of ThreeJS r188 that the viewer uses, exposed as the global `THREE`.

`three.min.js` is generated. To upgrade ThreeJS, or after adding a name to `three_entry.js`, rebuild it in this folder:

```bash
npm install --no-save three@0.188.0 esbuild
npx esbuild three_entry.js --bundle --minify --format=iife --global-name=THREE \
  --banner:js="/*! three.js r188 https://threejs.org
$(cat node_modules/three/LICENSE)
*/" --outfile=three.min.js
rm -r node_modules
```

`viewer.js` replaces parts of ThreeJS's Phong shader, so check the showcase page after an upgrade.
