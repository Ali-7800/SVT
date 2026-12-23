"""Static, dynamic and interactive plots of data in different units."""

import numpy as np

from svt import SI, MatplotlibFigure, Measured, MiscUnits, PlotlyFigure


def tensile_tests():
    """Two tests of the same material, recorded in different units."""
    strain = np.linspace(0, 0.02, 50)
    stress = 400 * (1 - np.exp(-strain / 0.004))
    gauge_length = 50
    return [
        Measured.Curve(
            x=Measured(gauge_length * strain, SI.m("m")),
            y=Measured(stress, SI.Pa("M")),
        ),
        Measured.Curve(
            x=Measured(gauge_length * 1e-3 * strain, SI.m()),
            y=Measured(1.1e6 * stress, SI.Pa()),
        ),
    ]


def rod_temperature(time):
    """Temperature along a rod that is heated in the middle."""
    x = np.linspace(-1, 1, 200)
    width = 0.05 + 0.04 * time
    return Measured.Curve(
        x=Measured(x, SI.m()),
        y=Measured(293.15 + 4 / width * np.exp(-((x / width) ** 2)), SI.K()),
    )


def membrane(time):
    """Deflection of a vibrating square membrane."""
    x, y = np.meshgrid(np.linspace(0, 1, 40), np.linspace(0, 1, 40))
    z = 5 * np.cos(2 * np.pi * time) * np.sin(2 * np.pi * x) * np.sin(np.pi * y)
    return Measured.Surface(
        x=Measured(x, SI.m()), y=Measured(y, SI.m()), z=Measured(z, SI.m("m"))
    )


if __name__ == "__main__":
    # Static: an image. Every curve is converted to the units of the figure.
    figure = MatplotlibFigure(SI.m("m"), SI.Pa("M"), title="Tensile tests")
    curves = tensile_tests()
    figure.plotCurvesAsShadedRegion(curves, "spread", "Extension", "Stress")
    figure.plotCurve(curves[0], "test 1 (mm, MPa)", color="k")
    figure.plotCurve(curves[1], "test 2 (m, Pa)", color="k", linestyle="--")
    figure.save_image("tensile_tests.png", dpi=200)

    # Dynamic: a video of a function of time.
    figure = MatplotlibFigure(SI.m("c"), MiscUnits.celsius(), title="Heated rod")
    figure.plotCurve(rod_temperature(0), "start", "Position", "Temperature")
    figure.plotCurve(rod_temperature, "now")
    figure.animate(np.linspace(0, 5, 101), fps=20, time_unit=SI.s())
    figure.save_video("heated_rod.mp4")

    # Interactive: a page with a play button and a time slider.
    figure = PlotlyFigure(SI.m(), SI.m(), SI.m("m"), title="Membrane")
    figure.plotSurface(membrane, "membrane", z_label="Deflection")
    figure.animate(np.linspace(0, 1, 41), fps=20, time_unit=SI.s())
    figure.save_html("membrane")
