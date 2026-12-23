import json

import matplotlib.pyplot as plt
import plotly.graph_objects as go
import pytest
from dash import html
from PIL import Image

from svt import Dashboard, Scene, Sphere


def make_scene():
    scene = Scene()
    scene.add_camera("main", location=[0, 0, -5], angle=40, look_at=[0, 0, 0])
    scene.append(Sphere("ball", lambda t: [t, 0, 0], 1))
    return scene


def read_panels(dashboard):
    """Return the panels as the browser receives them."""
    response = dashboard.app.server.test_client().get("/_dash-layout")
    assert response.status_code == 200
    grid = json.loads(response.data)["props"]["children"][1]
    return [panel["props"] for panel in grid["props"]["children"]]


def read_file(dashboard, address):
    return dashboard.app.server.test_client().get(address)


def test_scene_page_is_served():
    dashboard = Dashboard()
    dashboard.add_scene(make_scene(), [0, 1], title="Motion", width=8)
    (panel,) = read_panels(dashboard)
    heading, frame = panel["children"]
    assert heading["props"]["children"] == "Motion"
    assert panel["style"] == {"--svt-width": 8}
    response = read_file(dashboard, frame["props"]["src"])
    assert response.mimetype == "text/html"
    assert b'id="scene-data"' in response.data


def test_plotly_figure_stays_interactive():
    dashboard = Dashboard()
    figure = go.Figure(go.Scatter(x=[0, 1], y=[2, 3]))
    dashboard.add_plot(figure, follow_time=True, time_scale=1000, id="energy")
    dashboard.add_plot(figure.to_dict())
    first, second = [panel["children"][0]["props"] for panel in read_panels(dashboard)]
    assert first["data-time-scale"] == "1000"
    assert first["children"]["props"]["id"] == "energy"
    assert "data-time-scale" not in second
    for plot in (first, second):
        assert plot["children"]["type"] == "Graph"
        assert plot["children"]["props"]["figure"]["data"][0]["type"] == "scatter"


class Holder:
    def __init__(self, figure):
        self.figure = figure


@pytest.mark.parametrize("wrap", [lambda figure: figure, Holder])
def test_matplotlib_figure_becomes_an_image(wrap):
    figure, axes = plt.subplots()
    axes.plot([0, 1])
    dashboard = Dashboard()
    dashboard.add_plot(wrap(figure))
    plt.close(figure)
    (panel,) = read_panels(dashboard)
    response = read_file(dashboard, panel["children"][0]["props"]["src"])
    assert response.data.startswith(b"\x89PNG")


def test_follow_time_needs_a_plotly_figure():
    figure = plt.figure()
    plt.close(figure)
    with pytest.raises(ValueError, match="plotly"):
        Dashboard().add_plot(figure, follow_time=True)


def test_other_objects_are_not_plots():
    with pytest.raises(TypeError, match="plt.gcf"):
        Dashboard().add_plot([1, 2, 3])


def test_image_file(tmp_path):
    path = tmp_path / "frame.png"
    Image.new("RGB", (4, 4)).save(path)
    dashboard = Dashboard()
    dashboard.add_image(str(path))
    (panel,) = read_panels(dashboard)
    response = read_file(dashboard, panel["children"][0]["props"]["src"])
    assert response.data == path.read_bytes()
    with pytest.raises(ValueError, match="not an image"):
        dashboard.add_image("video.mov")


def test_panels_keep_their_order():
    dashboard = Dashboard("Title")
    dashboard.add_text("First")
    dashboard.add_component(html.Button("Second", id="button"))
    first, second = read_panels(dashboard)
    assert first["children"][0]["type"] == "Markdown"
    assert second["children"][0]["props"]["id"] == "button"


@pytest.mark.parametrize("width", [0, 13, 1.5])
def test_width_must_fit_the_grid(width):
    with pytest.raises(ValueError, match="width"):
        Dashboard().add_text("text", width=width)


def test_unknown_file_is_not_found():
    assert read_file(Dashboard(), "/svt-files/0").status_code == 404
