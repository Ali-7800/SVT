from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Union

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FFMpegWriter, FuncAnimation, PillowWriter

from svt._check import Check
from svt.data.measured_data import Measured
from svt.data.units import MiscUnit, Unit
from svt.plotting.labels import axis_label, unit_label


@dataclass
class _Element:
    """Something plotted on a figure."""

    kind: str  # point, curve, surface or region
    source: Any  # measured data, or a function of time that returns it
    label: Union[str, None]
    style: dict
    values: Any = None  # plain arrays, unless they depend on time
    artists: list = field(default_factory=list)  # only used by matplotlib

    @property
    def dynamic(self):
        return callable(self.source)


class Figure:
    """Base class of the figures, which plot measured data in chosen units.

    Data in any compatible unit can be plotted. It is converted to the units of
    the figure, and the data passed in is left unchanged.

    Every plot method also accepts a function of time that returns the data.
    Such a plot is dynamic: call `animate` to choose the times to show.

    Parameters
    ----------
    x_unit, y_unit : Unit or MiscUnit
        Units of the axes.
    z_unit : Unit or MiscUnit, optional
        Unit of the z axis. The figure is 3D if it is given, and 2D otherwise.
    title : str, optional
    """

    def __init__(
        self,
        x_unit: Union[Unit, MiscUnit],
        y_unit: Union[Unit, MiscUnit],
        z_unit=None,
        title="",
    ) -> None:
        # Creating Measured data can change the prefix of the unit it is given,
        # so the figure keeps units of its own
        self.x_unit = deepcopy(x_unit)
        self.y_unit = deepcopy(y_unit)
        self.dimension = 2
        if z_unit is not None:
            self.z_unit = deepcopy(z_unit)
            self.dimension = 3
        self.title = title
        self._axis_names = "xyz"[: self.dimension]
        self._units = [getattr(self, name + "_unit") for name in self._axis_names]
        for name, unit in zip(self._axis_names, self._units):
            Check.object_class(
                unit,
                (Unit, MiscUnit),
                name + " unit",
                "{0} unit must be a Unit or a MiscUnit".format(name),
            )
        self._labels = list(self._axis_names)
        self._elements = []
        self._times = None
        self._fps = 20
        self._time_unit = None

    def plotPoint(
        self,
        point,
        point_label=None,
        x_label=None,
        y_label=None,
        z_label=None,
        **kwargs,
    ):
        """Plot a Measured.Point, or a function of time that returns one.

        The labels name the axes, without the unit. An axis keeps its earlier
        name if none is given. Other keyword arguments, such as color, go to
        the plotting library.
        """
        self._set_labels(x_label, y_label, z_label)
        self._add("point", point, point_label, kwargs)

    def plotCurve(
        self,
        curve,
        curve_label=None,
        x_label=None,
        y_label=None,
        z_label=None,
        **kwargs,
    ):
        """Plot a Measured.Curve, or a function of time that returns one.

        See `plotPoint` for the other arguments.
        """
        self._set_labels(x_label, y_label, z_label)
        self._add("curve", curve, curve_label, kwargs)

    def plotSurface(
        self,
        surface,
        surface_label=None,
        x_label=None,
        y_label=None,
        z_label=None,
        **kwargs,
    ):
        """Plot a Measured.Surface, or a function of time that returns one.

        The components must be 2D arrays, such as those of numpy.meshgrid. A 2D
        figure shows the lines of the grid. See `plotPoint` for the other
        arguments.
        """
        self._set_labels(x_label, y_label, z_label)
        self._add("surface", surface, surface_label, kwargs)

    def plotCurvesAsShadedRegion(
        self,
        curve_list,
        curves_label=None,
        x_label=None,
        y_label=None,
        color="b",
        alpha=0.2,
    ):
        """Shade the region between the lowest and highest of several 2D curves.

        `curve_list` can also be a function of time that returns the list. The
        region covers the range of x that all the curves share.
        """
        Check.condition(
            self.dimension == 2,
            RuntimeError,
            "This method can only be used for 2D Figures",
        )
        self._set_labels(x_label, y_label, None)
        self._add("region", curve_list, curves_label, {"color": color, "alpha": alpha})

    def animate(self, times, fps=20, time_unit=None):
        """Choose the times at which functions of time are shown.

        Parameters
        ----------
        times : iterable of float
            One time per frame. They are passed to the functions as they are.
        fps : float, optional
            Frames per second. [default=20]
        time_unit : Unit or MiscUnit, optional
            Shown next to the time.
        """
        times = list(times)
        Check.condition(times, ValueError, "times must contain at least one time")
        Check.condition(fps > 0, ValueError, "fps must be positive")
        if time_unit is not None:
            Check.object_class(
                time_unit,
                (Unit, MiscUnit),
                "time unit",
                "time unit must be a Unit or a MiscUnit",
            )
        self._times = times
        self._fps = fps
        self._time_unit = time_unit
        self._changed()

    @property
    def dynamic(self):
        """Whether anything on the figure is a function of time."""
        return any(element.dynamic for element in self._elements)

    def _changed(self):
        """Called after the contents or the times change."""

    def _set_labels(self, *labels):
        for i, label in enumerate(labels[: self.dimension]):
            if label is not None:
                self._labels[i] = label

    def _add(self, kind, source, label, style):
        label = None if label is None else str(label)
        element = _Element(kind, source, label, style)
        if not element.dynamic:
            element.values = self._convert_all(kind, source)
        self._elements.append(element)
        self._changed()

    def _axis_labels(self, superscript):
        return [
            axis_label(label, unit, superscript)
            for label, unit in zip(self._labels, self._units)
        ]

    def _time_label(self, time):
        unit = "" if self._time_unit is None else " " + unit_label(self._time_unit)
        return "t = {0:.6g}{1}".format(time, unit)

    def _frame_times(self):
        """The times to show, or [None] if nothing depends on time."""
        if not self.dynamic:
            return [None]
        Check.condition(
            self._times is not None,
            ValueError,
            "The figure has functions of time, call animate(times) first",
        )
        return self._times

    def _values(self, element, time=None):
        """Return the plain arrays of an element, in the units of the figure."""
        if element.dynamic:
            return self._convert_all(element.kind, element.source(time))
        return element.values

    def _convert_all(self, kind, data):
        if kind == "region":
            return self._region_values(data)
        return self._convert(data, kind)

    def _convert(self, data, kind):
        data_class = {
            "point": Measured.Point,
            "curve": Measured.Curve,
            "surface": Measured.Surface,
        }[kind]
        Check.object_class(data, data_class, kind.capitalize())
        Check.condition(
            len(data) == self.dimension,
            ValueError,
            "Can't plot a {0}D {1} on a {2}D Figure".format(
                len(data), kind, self.dimension
            ),
        )
        values = [
            self._convert_component(getattr(data, name), i)
            for i, name in enumerate(self._axis_names)
        ]
        if kind == "surface":
            Check.condition(
                all(v.ndim == 2 and v.shape == values[0].shape for v in values),
                ValueError,
                "Surface components must be 2D arrays of the same shape",
            )
        return values

    def _convert_component(self, component, axis):
        unit = self._units[axis]
        Check.condition(
            (component.unit == unit) > 0,
            ValueError,
            "The {0} component is in {1}, which can't be converted to {2}".format(
                self._axis_names[axis],
                unit_label(component.unit, "^{0}".format) or "no unit",
                unit_label(unit, "^{0}".format) or "no unit",
            ),
        )
        component = component.copy()
        component.match_unit_to(unit)
        values = np.asarray(component.value, dtype=float)
        if isinstance(unit, Unit):
            # Measured data only uses powers of ten that have an SI prefix, so
            # in cm^2 for example it is off by a factor
            shift = component.unit.alternate_prefix.power - unit.alternate_prefix.power
            if shift:
                values = values * 10.0 ** int(shift)
        return values

    def _region_values(self, curves):
        """Return x, and the lowest and highest y of the curves there."""
        curves = [self._convert(curve, "curve") for curve in curves]
        Check.condition(curves, ValueError, "Curve list must not be empty")
        curves = [(x[order], y[order]) for x, y in curves for order in [np.argsort(x)]]
        start = max(x[0] for x, _ in curves)
        end = min(x[-1] for x, _ in curves)
        Check.condition(
            start < end, ValueError, "The curves must share a range of x to shade"
        )
        x = np.unique(np.concatenate([x for x, _ in curves]))
        x = x[(x >= start) & (x <= end)]
        y = np.array([np.interp(x, *curve) for curve in curves])
        return [x, y.min(axis=0), y.max(axis=0)]

    def _ranges(self, times):
        """Return the range of each axis that fits every frame, with a margin."""
        parts = [[] for _ in self._units]
        for element in self._elements:
            for time in times if element.dynamic else [None]:
                values = self._values(element, time)
                if element.kind == "region":
                    values = [values[0], np.concatenate(values[1:])]
                for part, value in zip(parts, values):
                    value = value[np.isfinite(value)]
                    if value.size:
                        part += [value.min(), value.max()]
        ranges = []
        for part in parts:
            low, high = (min(part), max(part)) if part else (0.0, 1.0)
            margin = 0.05 * (high - low) or 0.05 * abs(high) or 1.0
            ranges.append((float(low - margin), float(high + margin)))
        return ranges

    @staticmethod
    def _grid_lines(x, y):
        """Join the lines of a 2D grid into one line with gaps."""

        def join(values):
            padded = np.pad(values, ((0, 0), (0, 1)), constant_values=np.nan)
            turned = np.pad(values.T, ((0, 0), (0, 1)), constant_values=np.nan)
            return np.concatenate([padded.ravel(), turned.ravel()])

        return join(x), join(y)


class MatplotlibFigure(Figure):
    """A figure drawn with matplotlib, for images and videos.

    Keyword arguments of the plot methods go to `Axes.plot`, or to
    `Axes.plot_surface` for a 3D surface.

    Parameters
    ----------
    axes : matplotlib Axes, optional
        Axes to draw on, for example one of `plt.subplots`. They must be 3D
        axes for a 3D figure. [default=the axes of a new matplotlib figure]

    See `Figure` for the other parameters.
    """

    def __init__(
        self,
        x_unit: Union[Unit, MiscUnit],
        y_unit: Union[Unit, MiscUnit],
        z_unit=None,
        title="",
        axes=None,
    ) -> None:
        super().__init__(x_unit, y_unit, z_unit, title)
        projection = "3d" if self.dimension == 3 else "rectilinear"
        if axes is None:
            axes = plt.figure().add_subplot(projection=projection)
        Check.condition(
            (axes.name == "3d") == (self.dimension == 3),
            ValueError,
            "A 3D Figure needs 3D axes, and a 2D Figure needs 2D axes",
        )
        self.axes = axes
        self._drawn_time = None
        self._decorate()

    @property
    def figure(self):
        """The matplotlib figure. A dynamic figure shows its first time."""
        if any(element.dynamic and not element.artists for element in self._elements):
            time = self._drawn_time
            self.draw(self._frame_times()[0] if time is None else time)
        return self.axes.figure

    def draw(self, time):
        """Draw the functions of time at a time."""
        for element in self._elements:
            if element.dynamic:
                self._draw(element, time)
        self._drawn_time = time
        if self.dynamic:
            self.axes.set_title(self._time_label(time), loc="right", fontsize="medium")
        self._decorate()

    def save_image(self, filename: str, time=None, **kwargs):
        """Write the figure to an image, whose type follows from the extension.

        `time` is the time to show, by default the one that is drawn already or
        else the first of `animate`. Other keyword arguments go to
        `matplotlib.figure.Figure.savefig`.
        """
        if time is not None:
            self.draw(time)
        self.figure.savefig(filename, **kwargs)

    def save_video(self, filename: str, **kwargs):
        """Write the times given to `animate` to a video.

        The extension chooses the type. A .gif needs nothing else, and other
        types such as .mp4 need FFmpeg. Other keyword arguments go to
        `matplotlib.animation.Animation.save`.
        """
        writer = PillowWriter if filename.lower().endswith(".gif") else FFMpegWriter
        kwargs.setdefault("writer", writer(fps=self._fps))
        self._animation().save(filename, **kwargs)

    def show(self):
        """Show the figure in a window, playing it if it is dynamic."""
        # matplotlib stops an animation that nothing refers to
        self._playing = self._animation() if self.dynamic else None
        plt.show()

    def _animation(self):
        Check.condition(
            self.dynamic, ValueError, "Nothing on the figure is a function of time"
        )
        times = self._frame_times()
        ranges = self._ranges(times)
        # Limits that were set by hand are kept
        limits = [
            (getattr(self.axes, f"set_{name}lim"), limit)
            for name, limit in zip(self._axis_names, ranges)
            if getattr(self.axes, f"get_autoscale{name}_on")()
        ]
        for element in self._elements:
            if element.dynamic and element.kind == "surface" and self.dimension == 3:
                # Keep the meaning of the colors the same in every frame
                element.style.setdefault("vmin", ranges[2][0])
                element.style.setdefault("vmax", ranges[2][1])

        def update(time):
            self.draw(time)
            for set_limit, limit in limits:
                set_limit(limit, auto=None)

        return FuncAnimation(
            self.axes.figure,
            update,
            frames=times,
            init_func=lambda: None,
            interval=1000 / self._fps,
        )

    def _changed(self):
        for element in self._elements:
            if not element.dynamic and not element.artists:
                self._draw(element, None)
        self._decorate()

    def _decorate(self):
        superscript = "$^{{{0}}}$".format
        for name, label in zip(self._axis_names, self._axis_labels(superscript)):
            getattr(self.axes, f"set_{name}label")(label)
        if self.title:
            self.axes.set_title(self.title)
        self.axes.grid(True)
        if self.axes.get_legend_handles_labels()[0]:
            self.axes.legend()

    def _draw(self, element, time):
        values = self._values(element, time)
        for artist in element.artists:
            artist.remove()
        element.artists = []
        style = element.style
        if element.kind == "region":
            x, low, high = values
            color, alpha = style["color"], style["alpha"]
            element.artists = [
                *self.axes.plot(x, low, color=color, label=element.label),
                *self.axes.plot(x, high, color=color),
                self.axes.fill_between(x, low, high, color=color, alpha=alpha),
            ]
            return
        if element.kind == "surface" and self.dimension == 3:
            if not {"color", "facecolors", "cmap"} & style.keys():
                style["cmap"] = "viridis"
            element.artists = [
                self.axes.plot_surface(*values, label=element.label, **style)
            ]
            return
        if element.kind == "surface":
            values = self._grid_lines(*values)
        elif element.kind == "point":
            values = [np.atleast_1d(value) for value in values]
            if not {"linestyle", "ls"} & style.keys():
                style["linestyle"] = "none"
            style.setdefault("marker", "o")
        element.artists = self.axes.plot(*values, label=element.label, **style)
        if element.dynamic and "c" not in style:
            # Otherwise every frame would take the next color of the cycle
            style.setdefault("color", element.artists[0].get_color())
