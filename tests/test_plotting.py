import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.colors import to_hex
from PIL import Image

from svt import SI, MatplotlibFigure, Measured, MiscUnits, PlotlyFigure
from svt.plotting.labels import unit_label

BOTH = pytest.mark.parametrize("figure_class", [MatplotlibFigure, PlotlyFigure])


@pytest.fixture(autouse=True)
def close_figures():
    yield
    plt.close("all")


def measured(values, unit):
    return Measured(np.array(values, dtype=float), unit)


def line(scale=1.0):
    return Measured.Curve(
        x=measured([0, 1, 2], SI.m()), y=measured([0, scale, 2 * scale], SI.Pa("M"))
    )


def bowl(scale=1.0):
    x, y = np.meshgrid(np.linspace(-1, 1, 4), np.linspace(-1, 1, 3))
    return Measured.Surface(
        *(measured(v, SI.m()) for v in (x, y, scale * (x**2 + y**2)))
    )


def drawn(figure, index=0, axes="xy"):
    """The numbers that a figure shows for one of its lines."""
    if isinstance(figure, PlotlyFigure):
        trace = figure.figure.data[index]
        return [np.asarray(trace[name], dtype=float) for name in axes]
    artist = figure.figure.axes[0].lines[index]
    data = artist.get_data() if axes == "xy" else artist.get_data_3d()
    return [np.asarray(values, dtype=float) for values in data]


@pytest.mark.parametrize(
    "unit, label",
    [
        (SI.m("m"), "mm"),
        (SI.Pa("M"), "MPa"),
        (SI.Kg(), "kg"),
        (SI.Kg(""), "g"),
        (SI.m() / SI.s() ** 2, "m/s^2"),
        (SI.m("m") ** 2, "mm^2"),
        (SI.m("c") ** 2, "cm^2"),
        (SI.N() / SI.m("m") ** 2, "MN/m^2"),
        (1 / SI.s("m"), "1/ms"),
        (SI.J() / (SI.Kg() * SI.K()), "J/(kg·K)"),
        (SI.Kg() * SI.m() ** 2, "kg·m^2"),
        (SI.m("k") / SI.m(), "10^3"),
        (SI.m() / SI.m(), ""),
        (MiscUnits.per_celsius(), "1/°C"),
    ],
)
def test_unit_labels(unit, label):
    assert unit_label(unit, "^{0}".format) == label


@BOTH
def test_data_is_converted_and_left_unchanged(figure_class):
    curve = line()
    figure = figure_class(SI.m("m"), SI.Pa("k"))
    figure.plotCurve(curve, "steel")
    x, y = drawn(figure)
    np.testing.assert_allclose(x, [0, 1000, 2000])
    np.testing.assert_allclose(y, [0, 1000, 2000])
    np.testing.assert_array_equal(curve.x.value, [0, 1, 2])
    assert str(curve.x.unit) == "m"


@BOTH
def test_temperatures(figure_class):
    figure = figure_class(MiscUnits.fahrenheit(), MiscUnits.celsius())
    figure.plotCurve(
        Measured.Curve(
            x=measured([0, 100], MiscUnits.celsius()),
            y=measured([273.15, 373.15], SI.K()),
        )
    )
    x, y = drawn(figure)
    np.testing.assert_allclose(x, [32, 212])
    np.testing.assert_allclose(y, [0, 100], atol=1e-9)


@BOTH
def test_powers_of_prefixed_units(figure_class):
    area = SI.m("c") ** 2
    figure = figure_class(area, SI.m("m") ** 2)
    # Creating data with the same unit object must not affect the figure
    data = measured([1, 2], area)
    figure.plotCurve(Measured.Curve(x=data, y=data))
    x, y = drawn(figure)
    np.testing.assert_allclose(x, [1, 2])
    np.testing.assert_allclose(y, [100, 200])
    assert figure._axis_labels("^{0}".format) == ["x (cm^2)", "y (mm^2)"]


@BOTH
def test_axis_names_are_kept(figure_class):
    figure = figure_class(SI.m("m"), SI.Pa("M"), title="Test")
    figure.plotCurve(line(), 1, x_label="Length", y_label="Stress")
    figure.plotCurve(line(2), 2)
    if figure_class is PlotlyFigure:
        layout = figure.figure.layout
        found = layout.xaxis.title.text, layout.yaxis.title.text, layout.title.text
        assert "Stress (MPa): %{y}" in figure.figure.data[0].hovertemplate
    else:
        axes = figure.axes
        found = axes.get_xlabel(), axes.get_ylabel(), axes.get_title()
        assert axes.xaxis.get_gridlines()[0].get_visible()
    assert found == ("Length (mm)", "Stress (MPa)", "Test")


@BOTH
def test_3d_plots(figure_class):
    figure = figure_class(SI.m("m"), SI.m(), SI.m("c"))
    one = measured([1, 2], SI.m())
    figure.plotCurve(Measured.Curve(one, one, one), "curve")
    point = Measured(1.0, SI.m())
    figure.plotPoint(Measured.Point(point, point, point), "point", color="r")
    figure.plotSurface(bowl(), "surface")
    np.testing.assert_allclose(
        drawn(figure, axes="xyz"), [[1000, 2000], [1, 2], [100, 200]]
    )
    np.testing.assert_allclose(drawn(figure, 1, "xyz"), [[1000], [1], [100]])
    if figure_class is PlotlyFigure:
        assert figure.figure.data[2].z.max() == pytest.approx(200)
        assert figure.figure.layout.scene.zaxis.title.text == "z (cm)"
    else:
        assert figure.axes.zz_dataLim.intervalx[1] == pytest.approx(200)
        assert figure.axes.get_zlabel() == "z (cm)"
        figure.figure.canvas.draw()


@BOTH
def test_2d_surface_shows_its_grid(figure_class):
    x, y = np.meshgrid([0.0, 1.0, 2.0], [0.0, 1.0])
    figure = figure_class(SI.m("m"), SI.m())
    figure.plotSurface(Measured.Surface(measured(x, SI.m()), measured(y, SI.m())))
    x, y = drawn(figure)
    assert np.isnan(x).sum() == 2 + 3  # a gap after each row and column
    np.testing.assert_allclose(x[:3], [0, 1000, 2000])
    np.testing.assert_allclose(y[-3:-1], [0, 1])


@BOTH
def test_shaded_region(figure_class):
    figure = figure_class(MiscUnits.celsius(), MiscUnits.celsius())
    kelvin = Measured.Curve(
        x=measured([273.15, 293.15], SI.K()), y=measured([283.15, 283.15], SI.K())
    )
    # Its points are not in order, and it covers a smaller range
    celsius = Measured.Curve(
        x=measured([15, 5], MiscUnits.celsius()),
        y=measured([20, 0], MiscUnits.celsius()),
    )
    figure.plotCurvesAsShadedRegion([kelvin, celsius], "range")
    np.testing.assert_allclose(drawn(figure), [[5, 15], [0, 10]], atol=1e-9)
    np.testing.assert_allclose(drawn(figure, 1), [[5, 15], [10, 20]], atol=1e-9)


@BOTH
def test_data_that_does_not_fit(figure_class):
    figure = figure_class(SI.m(), SI.s())
    with pytest.raises(ValueError, match="y component is in MPa"):
        figure.plotCurve(line())
    with pytest.raises(ValueError, match="3D surface on a 2D"):
        figure.plotSurface(bowl())
    with pytest.raises(ValueError, match="must be a Unit"):
        figure_class("m", SI.s())
    with pytest.raises(RuntimeError, match="2D"):
        figure_class(SI.m(), SI.m(), SI.m()).plotCurvesAsShadedRegion([])


@BOTH
def test_dynamic_figures_need_times(figure_class):
    figure = figure_class(SI.m(), SI.Pa())
    figure.plotCurve(lambda t: line(t))
    with pytest.raises(ValueError, match="animate"):
        figure.figure
    with pytest.raises(ValueError, match="times"):
        figure.animate([])


def test_plotly_frames():
    figure = PlotlyFigure(SI.m("m"), SI.Pa("M"))
    figure.plotCurve(line(), "fixed")
    figure.plotCurve(lambda t: line(t), "moving")
    figure.plotCurvesAsShadedRegion(lambda t: [line(t), line(2 * t)], "region")
    figure.animate([1, 2, 4], time_unit=SI.s("m"))
    result = figure.figure
    assert [frame.traces for frame in result.frames] == [(1, 2, 3)] * 3
    np.testing.assert_allclose(result.frames[2].data[0].y, [0, 4, 8])
    assert result.data[1].line == result.frames[2].data[0].line
    assert result.layout.sliders[0].steps[2].label == "t = 4 ms"
    low, high = result.layout.yaxis.range
    assert low < 0 and high > 16  # fits the highest curve of the last frame

    still = figure.figure_at(4)
    assert not still.frames and not still.layout.sliders
    np.testing.assert_allclose(still.data[1].y, [0, 4, 8])


def test_plotly_figure_can_be_customized_and_saved(tmp_path):
    figure = PlotlyFigure(SI.m(), SI.Pa())
    figure.plotCurve(line(), "a", line={"dash": "dot"}, color="r")
    figure.figure.update_layout(title="mine")
    assert figure.figure.layout.title.text == "mine"
    assert figure.figure.data[0].line.dash == "dot"
    assert figure.figure.data[0].line.color == "rgba(255, 0, 0, 1)"
    figure.save_html(str(tmp_path / "page"))
    page = (tmp_path / "page.html").read_text(encoding="utf-8")
    assert "<script src=" not in page.replace('charset="utf-8" ', "")


def test_matplotlib_video(tmp_path):
    figure = MatplotlibFigure(SI.m(), SI.Pa("M"))
    figure.plotCurve(line(), "fixed")
    figure.plotCurve(lambda t: line(t), "moving")
    figure.animate([1, 2, 4], fps=10, time_unit=SI.s())
    figure.save_video(str(tmp_path / "video.gif"))
    with Image.open(tmp_path / "video.gif") as video:
        assert video.n_frames == 3
    assert len(figure.axes.lines) == 2
    assert to_hex(figure.axes.lines[1].get_color()) == to_hex("C1")
    np.testing.assert_allclose(figure.axes.lines[1].get_ydata(), [0, 4, 8])
    assert figure.axes.get_ylim() == pytest.approx((-0.4, 8.4))
    assert figure.axes.get_title("right") == "t = 4 s"


def test_matplotlib_draws_a_chosen_time(tmp_path):
    figure = MatplotlibFigure(SI.m(), SI.m(), SI.m())
    figure.plotSurface(lambda t: bowl(t), "surface")
    figure.save_image(str(tmp_path / "image.png"), time=3)
    assert (tmp_path / "image.png").exists()
    assert len(figure.axes.collections) == 1
    assert figure.axes.get_zlim()[1] >= 6


def test_matplotlib_draws_on_given_axes():
    _, axes = plt.subplots(1, 2)
    MatplotlibFigure(SI.m(), SI.Pa(), axes=axes[1]).plotCurve(line())
    assert len(axes[0].lines) == 0 and len(axes[1].lines) == 1
    with pytest.raises(ValueError, match="3D axes"):
        MatplotlibFigure(SI.m(), SI.m(), SI.m(), axes=axes[0])
