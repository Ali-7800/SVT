<div align='center'>
<h1> SVT </h1>
</div>

The scientific visualization toolbox (SVT) is a Python package that contains a collection of tools for creating static and interactive renderings and dashboards for
scientific visualization purposes.

## Installation

### Prerequisites

- **[uv](https://docs.astral.sh/uv/getting-started/installation/)** for dependency management.
- **[POV-Ray](https://www.povray.org/)** — SVT generates POV-Ray scene scripts and shells out to the `povray` binary to render them, so it must be installed separately and available on your `PATH`.
  - Debian/Ubuntu: `sudo apt install povray`
  - macOS: `brew install povray`
  - Windows: download an installer from the [POV-Ray downloads page](http://www.povray.org/download/)

  > Any POV-Ray 3.6+ install works.

- **[FFmpeg](https://ffmpeg.org/)** — after rendering per-frame PNGs, SVT calls `ffmpeg` to stitch them into a video, so it also needs to be on your `PATH`.
  - Debian/Ubuntu: `sudo apt install ffmpeg`
  - macOS: `brew install ffmpeg`
  - Windows: download a build from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) or [ffmpeg.org/download.html](https://ffmpeg.org/download.html) and add the `bin` folder to your `PATH`

  > SVT encodes videos as ProRes 4444 (`.mov`, with an alpha channel via `yuva444p10le`) to preserve transparency for compositing. Standard FFmpeg builds from the sources above include `prores_ks` support out of the box; no extra build flags are needed.

### Steps

```bash
pip install svt-render
```

The package is called `svt-render` on PyPI, and `svt` in Python: `from svt import Scene`.

To work on SVT itself, clone it instead:

```bash
git clone https://github.com/Ali-7800/SVT.git
cd svt
uv sync
```

This installs SVT and its dependencies into a local `.venv` managed by uv. Run any script or the test suite through `uv run`, e.g.:

```bash
uv run python my_scene.py
```

## Usage

A minimal example: build a scene, add a camera and light, drop in a couple of primitives with different textures, and render it.

```python
from svt import Scene, Sphere, Plane

scene = Scene()
scene.background.color = [0.02, 0.02, 0.05, 0]

camera_id = scene.add_camera(
    name="main",
    location=[0, 5, -14],
    angle=50,
    look_at=[0, 1, 0],
)
scene.add_light(location=[-8, 12, -10], color=[1, 1, 1])

ground = Plane("ground", normal=[0, 1, 0], distance=-1)
ground.color = [0.6, 0.6, 0.6]
scene.append(ground)

sphere = Sphere("sphere", position=[0, 1, 0], radius=1)
sphere.color = [0.2, 0.6, 0.9]
sphere.finish.metallic = True
sphere.finish.reflection = 0.4
scene.append(sphere)

if __name__ == "__main__":
    scene.render_frames(
        output_images_directory="",
        times=[0],
        name="Frame",
    )


```

### Interactive pages

`render_interactive` writes the scene as one HTML page that you can orbit, play and view from any of its cameras. It does not need POV-Ray, and the page opens without a server or an internet connection, so you can share the file as is:

```python
scene.render_interactive("my_scene", times=[frame / 20 for frame in range(100)])  # my_scene.html
```

The page draws the scene with [ThreeJS](https://threejs.org) and approximates the POV-Ray render. For example, planes do not show reflections, and transparent objects cast either a full shadow or none. Every frame of a moving object is stored in the file, in compressed form, so long animations of large meshes still make large files. Image and bump maps are embedded, scaled down to at most `max_image_size` pixels (2048 by default).

### Exporting for the browser

To build your own viewer, `export_json` writes the scene as plain numbers. Functions of time are sampled at the times you pass:

```python
scene.export_json("my_scene", times=[frame / 20 for frame in range(100)])  # my_scene.json
```

A fixed value is stored once, and a function of time is stored as `{"frames": [...]}` with one entry per time. Image and bump maps are stored as file paths, so serve those files next to the viewer. `Scene.generate_data` returns the same data as a dictionary, and its docstring describes the format.

### Plots with units

Figures plot measured data in the units you choose. Data in any compatible unit is converted for you, so datasets recorded in different units can share one figure:

```python
import numpy as np
from svt import SI, MatplotlibFigure, Measured

figure = MatplotlibFigure(x_unit=SI.m("m"), y_unit=SI.Pa("M"), title="Tensile test")
curve = Measured.Curve(
    x=Measured(np.array([0, 1e-4, 2e-4]), SI.m()),
    y=Measured(np.array([0, 2e8, 3e8]), SI.Pa()),
)
figure.plotCurve(curve, "steel", x_label="Extension", y_label="Stress")  # mm and MPa
figure.save_image("tensile_test.png")
```

`plotPoint`, `plotCurve`, `plotSurface` and `plotCurvesAsShadedRegion` work the same on both kinds of figure. Add a `z_unit` for a 3D figure.

- `MatplotlibFigure` makes images with `save_image` and videos with `save_video`. Pass `axes=` to draw on axes of your own.
- `PlotlyFigure` makes interactive plots that you can zoom, rotate and hover. `save_html` writes a page that opens without an internet connection.

As with scenes, you can pass a function of time instead of data. `animate` chooses the times to show, which gives a video with matplotlib, and a play button and time slider with plotly:

```python
figure.plotCurve(lambda t: Measured.Curve(...), "simulation")
figure.animate(times=[frame / 20 for frame in range(100)], fps=20, time_unit=SI.s())
```

Both kinds of figure can go on a [dashboard](#dashboards) with `add_plot`, and their `figure` attribute holds the underlying matplotlib or plotly figure. See `examples/PlottingExample` for all three kinds of plots.

### Dashboards

`Dashboard` puts scenes and plots together on one page, using [Dash](https://dash.plotly.com/):

```python
from svt import Dashboard

dashboard = Dashboard("Pendulum")
dashboard.add_scene(scene, times=[frame / 20 for frame in range(100)], title="Motion")
dashboard.add_plot(figure, title="Energy", follow_time=True)
dashboard.run()  # open http://127.0.0.1:8050
```

- `add_scene` shows a scene as in `render_interactive`. Playing or scrubbing one scene moves every other scene to the same time.
- `add_plot` takes a plotly figure, which stays interactive, or a matplotlib figure, which is shown as an image. With `follow_time=True`, a plotly figure marks the current time of the scenes on its x axis.
- `add_image` shows an image file, such as a frame rendered with POV-Ray, and `add_text` shows Markdown.
- `add_component` takes any Dash component, and `dashboard.app` is the Dash app, so you can add your own controls and callbacks.

Panels fill a grid of 12 columns in the order you add them, and `width` sets how many columns a panel takes. See `examples/DashboardExample` for a complete dashboard.

### Available objects

- **Primitives**: `Sphere`, `Cylinder`, `Cone`, `Plane`, `SphereSweep`, `Mesh`
- **Stage**: `Scene` (cameras, lights, and the objects to render)

Every object supports a shared texture/finish API:

- `color`, `transmit` — base pigment
- `image_map` — UV/planar/spherical/cylindrical/torus image textures
- `bump_map` — normal mapping
- `finish` — `ambient`, `diffuse`, `specular`, `roughness`, `phong`, `metallic`, `reflection`, `iridescence`, and related parameters

Most numeric attributes accept either a static value or a time-varying callable, so scenes can be animated across frames.

### Data with units

`Measured` wraps numbers or NumPy arrays with a unit. Arithmetic, comparisons and NumPy functions then work on data in different units without converting it first, and raise an error if the units do not match:

```python
import numpy as np
from svt import SI, Measured, MiscUnits, Unit

force = Measured(np.array([1.0, 2.0, 3.0]), SI.N("k"))
area = Measured(25.0, SI.m("m") ** 2)

stress = force / area
stress.to(SI.Pa("M"))  # [ 40.  80. 120.] MPa
stress.to(MiscUnits.psi())
np.mean(stress) > Measured(1.0, MiscUnits.atm())  # True
```

`to` returns a converted copy, and `value` is the plain array in the current unit.

`SI` has the SI base units and the named derived units, all with an optional prefix, and `MiscUnits` has common units outside of SI. Define your own with `MiscUnit.from_factor("in", SI.m("c"), 2.54)`, and combine units with `*`, `/` and `**`.

A `Unit.Collection` is your own system of units. Converting to it picks the right unit for every quantity, including ones you did not list, such as areas in mm^2 here:

```python
lab = Unit.Collection(SI.m("m"), SI.Pa("M"), MiscUnits.minute(), MiscUnits.celsius())
```

`Measured.Point`, `Measured.Curve` and `Measured.Surface` group 2 or 3 measured components. Convert a whole dataset to a system of units, to the units of another dataset, or one component at a time:

```python
curve = Measured.Curve(
    x=Measured(np.array([0.0, 1.0, 2.0]), MiscUnits.hour()),
    y=Measured(np.array([68.0, 86.0, 104.0]), MiscUnits.fahrenheit()),
)
curve.to(lab)  # minutes and °C
curve.to(x=SI.s("k"))
Measured.Curve.max(curve, curve.to(lab))  # the curves can be in different units
```

Temperatures in °C and °F have an offset, so sums and differences of them are in K: 30 °C - 10 °C is 20 K.

## Releasing

1. Change `version` in `pyproject.toml`, run `uv lock`, and merge that into `main`.
2. Publish a release on GitHub with the tag `v` and that version, such as `v0.1.0`.

The Release workflow then runs the tests, builds the package and publishes it as [svt-render](https://pypi.org/project/svt-render/). This needs a trusted publisher on PyPI for this repository, with the workflow `release.yml` and the environment `pypi`.

## License

SVT is released under the [MIT License](https://github.com/Ali-7800/SVT/blob/main/LICENSE).
