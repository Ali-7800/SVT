import json
import re

import numpy as np
import pytest
from PIL import Image

from svt import Mesh, Scene, Sphere

TIMES = [0, 0.5, 1.0]


def make_scene(name="ball"):
    scene = Scene()
    scene.add_camera("main", location=[0, 0, -5], angle=40, look_at=[0, 0, 0])
    scene.add_light(location=[0, 5, -5], color=[1, 1, 1])
    scene.append(Sphere(name, lambda t: [t, 0, 0], 1))
    return scene


def render(scene, tmp_path, **kwargs):
    scene.render_interactive(str(tmp_path / "page"), TIMES, **kwargs)
    page = (tmp_path / "page.html").read_text(encoding="utf-8")
    embedded = re.search(r'id="scene-data">(.*?)</script>', page, re.DOTALL)
    return page, json.loads(embedded.group(1))


def test_page_contains_scene_and_viewer(tmp_path):
    scene = make_scene()
    page, data = render(scene, tmp_path)
    assert data == {**scene.generate_data(TIMES), "images": {}}
    assert "<title>page</title>" in page
    assert "{{" not in page.split("<script")[0]


def test_page_loads_nothing_from_outside(tmp_path):
    page, _ = render(make_scene(), tmp_path)
    assert re.findall(r"<(?:script|link|img)[^>]*\s(?:src|href)=", page) == []


def test_text_cannot_break_out_of_the_page(tmp_path):
    name = "</script><script>alert(1)</script>"
    page, data = render(make_scene(name), tmp_path, title="a </title> & {{data}}")
    assert data["objects"][0]["name"] == name
    assert name not in page
    assert "<title>a &lt;/title&gt; &amp; {{data}}</title>" in page
    assert page.count("</script>") == 3


@pytest.mark.parametrize(
    "filename, mode, mime_type, alpha",
    [
        ("map.jpg", "RGB", "image/jpeg", False),
        ("map.png", "RGB", "image/png", False),
        ("map.png", "RGBA", "image/png", True),
        ("map.tga", "RGB", "image/png", False),  # browsers cannot read tga
    ],
)
def test_images_are_embedded(tmp_path, filename, mode, mime_type, alpha):
    path = str(tmp_path / filename)
    Image.new(mode, (40, 20)).save(path)
    scene = make_scene()
    scene.objects[0].image_map.path = path
    scene.objects[0].bump_map.path = path
    _, data = render(scene, tmp_path, max_image_size=10)

    assert list(data["images"]) == [path]
    image = data["images"][path]
    assert image["uri"].startswith(f"data:{mime_type};base64,")
    assert (image["width"], image["height"], image["alpha"]) == (40, 20, alpha)


def test_large_images_are_scaled_down(tmp_path):
    path = str(tmp_path / "noise.png")
    pixels = np.random.default_rng(0).integers(0, 256, (64, 64, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(path)
    scene = make_scene()
    scene.objects[0].image_map.path = path
    _, small = render(scene, tmp_path, max_image_size=16)
    _, full = render(scene, tmp_path)
    assert len(small["images"][path]["uri"]) < len(full["images"][path]["uri"]) / 8


def test_missing_image_is_reported(tmp_path):
    scene = make_scene()
    scene.objects[0].image_map.path = str(tmp_path / "missing.png")
    with pytest.raises(FileNotFoundError, match="missing.png"):
        render(scene, tmp_path)
    assert not (tmp_path / "page.html").exists()


def test_loaded_scene_can_be_rendered(tmp_path):
    scene = make_scene()
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]]).T
    scene.append(Mesh("mesh", vertices, np.array([[0, 1, 2]]).T))
    scene.export(str(tmp_path / "scene"))
    _, data = render(Scene.load(str(tmp_path / "scene.gz")), tmp_path)
    assert [item["type"] for item in data["objects"]] == ["sphere", "mesh"]
