"""Dashboards that show rendered scenes and plots on one page, using Dash."""

import io
import mimetypes
from pathlib import Path

from dash import Dash, dcc, html
from flask import Response, abort
from matplotlib.figure import Figure as MatplotlibCanvasFigure
from plotly.basedatatypes import BaseFigure as PlotlyFigure

from svt._check import Check
from svt.rendering.interactive import build_page
from svt.rendering.scene import Scene

_ASSETS_DIRECTORY = Path(__file__).parent / "assets"
_COLUMNS = 12


class Dashboard:
    """A page of panels, each showing a scene, a plot, an image or text.

    Panels are placed in the order they are added, from left to right on a grid
    of 12 columns, and continue on the next row when they do not fit.

    Scenes on the same dashboard share one time: playing or scrubbing one moves
    the others to the same time, along with a time marker on every plot added
    with `follow_time=True`.

    Parameters
    ----------
    title : str
        Title of the page, also shown as its heading.

    Attributes
    ----------
    app : dash.Dash
        The Dash app behind the page, for adding callbacks or deploying it.

    Examples
    --------
    >>> dashboard = Dashboard("Pendulum")
    >>> dashboard.add_scene(scene, times, title="Motion")
    >>> dashboard.add_plot(figure, title="Energy", follow_time=True)
    >>> dashboard.run()
    """

    def __init__(self, title: str = "SVT dashboard"):
        self.title = title
        self._panels = []
        self._files = []  # (content, mime type), served by `_serve_file`
        self.app = Dash(
            __name__,
            title=title,
            update_title=None,
            assets_folder=str(_ASSETS_DIRECTORY),
        )
        prefix = self.app.config.routes_pathname_prefix
        self.app.server.add_url_rule(
            f"{prefix}svt-files/<int:index>", "svt_files", self._serve_file
        )
        # A function, so that the page includes panels added later
        self.app.layout = self._layout

    def add_scene(
        self,
        scene: Scene,
        times,
        title: str | None = None,
        width: int = 6,
        height: int = 420,
        max_image_size: int = 2048,
    ):
        """Add an interactive view of a scene.

        The scene is sampled now, so later changes to it are not shown.

        Parameters
        ----------
        scene : Scene
        times : iterable of float
            The times to show, as in `Scene.render_interactive`.
        title : str, optional
            Heading of the panel.
        width : int
            Number of grid columns, from 1 to 12. [default=6]
        height : int
            Height of the view in pixels. [default=420]
        max_image_size : int
            Longest side in pixels of image and bump maps. [default=2048]
        """
        Check.object_class(scene, Scene, "scene")
        self._check_width(width)
        page = build_page(
            scene.generate_data(times),
            title=title or "Scene",
            max_image_size=max_image_size,
        )
        view = html.Iframe(
            src=self._add_file(page.encode("utf-8"), "text/html"),
            title=title or "Interactive scene",
            className="svt-scene",
            style={"height": height},
        )
        self._add_panel(view, title, width)

    def add_plot(
        self,
        figure,
        title: str | None = None,
        width: int = 6,
        height: int = 420,
        follow_time: bool = False,
        time_scale: float = 1.0,
        id: str | None = None,
    ):
        """Add a plot.

        Plotly figures stay interactive. Matplotlib figures are drawn now and
        shown as images.

        Parameters
        ----------
        figure : plotly or matplotlib figure
            A plotly figure (or the dictionary describing one), a matplotlib
            figure, or an object that holds either in its `figure` attribute.
        title : str, optional
            Heading of the panel.
        width : int
            Number of grid columns, from 1 to 12. [default=6]
        height : int
            Height of the plot in pixels. [default=420]
        follow_time : bool
            Mark the current time of the dashboard's scenes on the x axis, which
            must be a time. Needs a plotly figure. [default=False]
        time_scale : float
            Length of one unit of scene time on the x axis, for example 1000 for
            an axis in milliseconds and scene times in seconds. [default=1]
        id : str, optional
            Id of the `dcc.Graph` component, for use in Dash callbacks. Needs a
            plotly figure.
        """
        self._check_width(width)
        if not isinstance(figure, (PlotlyFigure, MatplotlibCanvasFigure, dict)):
            figure = getattr(figure, "figure", figure)

        if isinstance(figure, (PlotlyFigure, dict)):
            options = {} if id is None else {"id": id}
            graph = dcc.Graph(
                figure=figure,
                responsive=True,
                mathjax=True,
                config={"displaylogo": False},
                style={"height": "100%"},
                **options,
            )
            attributes = {"data-time-scale": str(time_scale)} if follow_time else {}
            content = html.Div(
                graph, className="svt-plot", style={"height": height}, **attributes
            )
        elif isinstance(figure, MatplotlibCanvasFigure):
            Check.condition(
                not follow_time and id is None,
                ValueError,
                "follow_time and id need a plotly figure",
            )
            buffer = io.BytesIO()
            figure.savefig(buffer, format="png", dpi=200, bbox_inches="tight")
            content = self._image(buffer.getvalue(), "image/png", title, height)
        else:
            raise TypeError(
                "figure must be a plotly or matplotlib figure, or hold one in its "
                f"`figure` attribute, not {type(figure).__name__}. For plots drawn "
                "with matplotlib.pyplot, pass plt.gcf()."
            )
        self._add_panel(content, title, width)

    def add_image(
        self,
        path: str,
        title: str | None = None,
        width: int = 6,
        height: int | None = None,
    ):
        """Add an image file, such as a frame rendered with POV-Ray.

        Parameters
        ----------
        path : str
            A file that browsers can show, such as PNG or JPEG.
        title : str, optional
            Heading of the panel.
        width : int
            Number of grid columns, from 1 to 12. [default=6]
        height : int, optional
            Height in pixels. [default=as needed to fill the width]
        """
        self._check_width(width)
        mime_type = mimetypes.guess_type(path)[0]
        Check.condition(
            mime_type is not None and mime_type.startswith("image/"),
            ValueError,
            f"{path} is not an image file",
        )
        content = self._image(Path(path).read_bytes(), mime_type, title, height)
        self._add_panel(content, title, width)

    def add_text(self, text: str, title: str | None = None, width: int = _COLUMNS):
        """Add text written in Markdown, which can include LaTeX between $ signs."""
        self._check_width(width)
        self._add_panel(dcc.Markdown(text, mathjax=True), title, width)

    def add_component(self, component, title: str | None = None, width: int = _COLUMNS):
        """Add any Dash component, such as a `dcc.Dropdown` used in a callback."""
        self._check_width(width)
        self._add_panel(component, title, width)

    def run(self, host: str = "127.0.0.1", port: int = 8050, **kwargs):
        """Serve the dashboard until interrupted.

        By default only this computer can open it, at http://127.0.0.1:8050.
        Other arguments, such as `debug=True`, are passed to `dash.Dash.run`.
        """
        self.app.run(host=host, port=port, **kwargs)

    @staticmethod
    def _check_width(width):
        Check.condition(
            isinstance(width, int) and 1 <= width <= _COLUMNS,
            ValueError,
            f"width must be an integer from 1 to {_COLUMNS}, not {width}",
        )

    def _add_panel(self, content, title, width):
        heading = [] if title is None else [html.H2(title)]
        self._panels.append(
            html.Section(
                [*heading, content],
                className="svt-panel",
                style={"--svt-width": width},
            )
        )

    def _add_file(self, content, mime_type):
        """Keep a file for the browser to request, and return its address."""
        self._files.append((content, mime_type))
        return self.app.get_relative_path(f"/svt-files/{len(self._files) - 1}")

    def _serve_file(self, index):
        if index >= len(self._files):
            abort(404)
        content, mime_type = self._files[index]
        # The next dashboard to run may use the same address for something else
        return Response(
            content, mimetype=mime_type, headers={"Cache-Control": "no-store"}
        )

    def _image(self, content, mime_type, title, height):
        return html.Img(
            src=self._add_file(content, mime_type),
            alt=title or "",
            className="svt-image",
            style={} if height is None else {"height": height},
        )

    def _layout(self):
        return html.Main(
            [html.H1(self.title), html.Div(self._panels, className="svt-grid")],
            className="svt-dashboard",
        )
