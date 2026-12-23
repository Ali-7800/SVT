import plotly.graph_objects as go
from matplotlib.colors import to_rgba
from plotly.colors import qualitative

from svt.plotting.plotting import Figure


def _css_color(color, alpha=None):
    """Return a color as plotly expects it, also for names such as "b"."""
    try:
        red, green, blue, own_alpha = to_rgba(color)
    except ValueError:
        return color  # such as "rgb(1, 2, 3)", which only plotly knows
    return "rgba({0:.0f}, {1:.0f}, {2:.0f}, {3:g})".format(
        255 * red, 255 * green, 255 * blue, own_alpha if alpha is None else alpha
    )


class PlotlyFigure(Figure):
    """An interactive figure drawn with plotly, for web pages and dashboards.

    It can be zoomed, rotated and hovered, and shows values with their units. A
    dynamic figure also gets a play button and a time slider.

    The plot methods accept `color`, as those of `MatplotlibFigure` do. Other
    keyword arguments go to the plotly trace: `Scatter` or `Scatter3d`, or
    `Surface` for a 3D surface.

    See `Figure` for the parameters.
    """

    _figure = None

    @property
    def figure(self):
        """The plotly figure, for example for `dash.dcc.Graph`.

        It can be customized, but plotting more or calling `animate` creates a
        new one, so do that last.
        """
        if self._figure is None:
            self._figure = self._build(self._frame_times())
        return self._figure

    def figure_at(self, time):
        """Return a plotly figure of a single time, without play controls."""
        return self._build([time])

    def save_html(self, filename: str, include_plotlyjs=True, **kwargs):
        """Write the figure to `filename` + ".html".

        The page contains plotly, so it opens without a server or an internet
        connection. Pass `include_plotlyjs="cdn"` for a much smaller page that
        loads it from the internet. Other keyword arguments go to
        `plotly.graph_objects.Figure.write_html`.
        """
        kwargs.setdefault("auto_play", False)
        self.figure.write_html(
            filename + ".html", include_plotlyjs=include_plotlyjs, **kwargs
        )

    def show(self):
        """Show the figure in the browser or notebook."""
        self.figure.show()

    def _changed(self):
        self._figure = None

    def _build(self, times):
        animated = self.dynamic and len(times) > 1
        ranges = self._ranges(times) if animated else None
        figure = go.Figure()
        moving = []  # element, color, and the indices of its traces
        for i, element in enumerate(self._elements):
            color = qualitative.Plotly[i % len(qualitative.Plotly)]
            traces = self._traces(element, times[0], color, ranges)
            if element.dynamic:
                first = len(figure.data)
                moving.append((element, color, range(first, first + len(traces))))
            figure.add_traces(traces)

        labels = self._axis_labels("<sup>{0}</sup>".format)
        axes = {
            f"{name}axis": {"title": {"text": label}}
            for name, label in zip(self._axis_names, labels)
        }
        if animated:
            for axis, limits in zip(axes.values(), ranges):
                axis["range"] = limits
        figure.update_layout(**(axes if self.dimension == 2 else {"scene": axes}))
        if self.title:
            figure.update_layout(title={"text": self.title})
        if animated:
            figure.frames = [
                go.Frame(
                    name=str(i),
                    data=[
                        trace
                        for element, color, _ in moving
                        for trace in self._traces(element, time, color, ranges)
                    ],
                    traces=[index for *_, indices in moving for index in indices],
                )
                for i, time in enumerate(times)
            ]
            self._add_controls(figure, times)
        return figure

    def _add_controls(self, figure, times):
        def options(duration):
            return {
                "mode": "immediate",
                "fromcurrent": True,
                "frame": {"duration": duration, "redraw": True},
                "transition": {"duration": 0},
            }

        figure.update_layout(
            updatemenus=[
                {
                    "type": "buttons",
                    "direction": "left",
                    "showactive": False,
                    "x": 0,
                    "y": 0,
                    "xanchor": "left",
                    "yanchor": "top",
                    "pad": {"t": 70},
                    "buttons": [
                        {
                            "label": "Play",
                            "method": "animate",
                            "args": [None, options(1000 / self._fps)],
                        },
                        {
                            "label": "Pause",
                            "method": "animate",
                            "args": [[None], options(0)],
                        },
                    ],
                }
            ],
            sliders=[
                {
                    "x": 0.2,
                    "len": 0.8,
                    "pad": {"t": 50},
                    "steps": [
                        {
                            "label": self._time_label(time),
                            "method": "animate",
                            "args": [[str(i)], options(0)],
                        }
                        for i, time in enumerate(times)
                    ],
                }
            ],
        )

    def _hover(self, label):
        lines = [
            f"{axis}: %{{{name}}}"
            for name, axis in zip(
                self._axis_names, self._axis_labels("<sup>{0}</sup>".format)
            )
        ]
        return "<br>".join(lines) + f"<extra>{label or ''}</extra>"

    def _traces(self, element, time, color, ranges):
        """Return the plotly traces of an element at a time."""
        values = self._values(element, time)
        style = dict(element.style)
        color = _css_color(style.pop("color", color))
        common = {
            "name": element.label or "",
            "showlegend": element.label is not None,
            "hovertemplate": self._hover(element.label),
        }
        if element.kind == "region":
            x, low, high = values
            common.update(mode="lines", line={"color": color})
            common["legendgroup"] = f"region {id(element)}"
            fill = _css_color(element.style["color"], style["alpha"])
            return [
                go.Scatter(x=x, y=low, **{**common, "showlegend": False}),
                go.Scatter(x=x, y=high, fill="tonexty", fillcolor=fill, **common),
            ]
        if element.kind == "surface" and self.dimension == 3:
            if "color" in element.style:
                common["colorscale"] = [[0, color], [1, color]]
            else:
                common["colorscale"] = "Viridis"
            if ranges and element.dynamic:
                # Keep the meaning of the colors the same in every frame
                common["cmin"], common["cmax"] = ranges[2]
            common["showscale"] = False
            return [go.Surface(**dict(zip("xyz", values)), **{**common, **style})]

        if element.kind == "surface":
            values = self._grid_lines(*values)
        if element.kind == "point":
            values = [value.reshape(1) for value in values]
            common.update(mode="markers", marker={"color": color})
        else:
            common.update(mode="lines", line={"color": color})
        for name in ("line", "marker"):
            if isinstance(style.get(name), dict):
                style[name] = {**common.get(name, {}), **style[name]}
        trace_class = go.Scatter if self.dimension == 2 else go.Scatter3d
        return [trace_class(**dict(zip("xyz", values)), **{**common, **style})]
