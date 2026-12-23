import base64
import gzip
import json
import re

import numpy as np
import pytest
from PIL import Image

from svt import Mesh, Scene, Sphere
from svt.rendering import packing
from svt.rendering.interactive import build_page
from svt.rendering.packing import pack_data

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


def unpack(reference, blocks):
    """Python version of `readArray` in viewer.js."""
    block, start, n_planes = reference["packed"]
    shape = reference["shape"]
    count = int(np.prod(shape))
    planes = np.zeros((8, count), dtype=np.uint8)
    planes[:n_planes] = np.frombuffer(
        gzip.decompress(base64.b64decode(blocks[block])),
        dtype=np.uint8,
        count=n_planes * count,
        offset=start,
    ).reshape(n_planes, count)
    unsigned = planes.T.copy().view("<u8")[:, 0].astype(np.int64)
    integers = np.where(unsigned % 2, -(unsigned + 1) // 2, unsigned // 2)
    integers = integers.reshape(shape)
    for _ in range(reference["order"]):
        integers = np.cumsum(integers, axis=0)
    columns = len(reference["offset"])
    table = integers.reshape(-1, columns) * reference["step"] + reference["offset"]
    return table.reshape(shape)


def make_values(kind):
    rng = np.random.default_rng(0)
    if kind == "smooth":
        times = np.arange(20)[:, None, None] / 20
        return np.sin(times + rng.random((1, 50, 3)) * 5) * [1, 100, 1e-3] + 7
    if kind == "noisy":
        return rng.normal(size=(20, 50, 3)) * 1e6
    if kind == "constant":
        return np.full((20, 50, 3), -2.5)
    return rng.integers(-5, 1_000_000, size=(200, 3))


@pytest.mark.parametrize("kind", ["smooth", "noisy", "constant", "integers"])
def test_packed_arrays_keep_their_values(kind):
    values = make_values(kind)
    stored = {"frames": values.tolist()} if values.ndim == 3 else values.tolist()
    packed, blocks = pack_data({"objects": [{"values": stored}]})
    reference = packed["objects"][0]["values"]
    assert reference["animated"] == (values.ndim == 3)
    error = np.abs(unpack(reference, blocks) - values)
    if kind == "integers":
        assert error.max() == 0
    else:
        span = np.ptp(values, axis=(0, 1))
        assert np.all(error <= 0.51e-6 * span + 1e-12 * np.abs(values))


def test_frames_of_different_sizes_are_packed_separately():
    frames = [[[float(i), 0.5, 1.0] for i in range(n)] for n in (20, 30)]
    packed, blocks = pack_data({"vertices": {"frames": frames}})
    for reference, frame in zip(packed["vertices"]["frames"], frames):
        assert not reference["animated"]
        np.testing.assert_allclose(unpack(reference, blocks), frame, atol=1e-4)


def test_data_is_split_into_blocks(monkeypatch):
    monkeypatch.setattr(packing, "_BLOCK_BYTES", 100)
    values = [np.random.default_rng(i).random((40, 3)) for i in range(3)]
    packed, blocks = pack_data(
        {"objects": [{"position": value.tolist()} for value in values]}
    )
    assert len(blocks) == 3
    for item, value in zip(packed["objects"], values):
        np.testing.assert_allclose(unpack(item["position"], blocks), value, atol=1e-5)


def test_moving_mesh_makes_a_small_page(tmp_path):
    x, y = (axis.ravel() for axis in np.meshgrid(np.arange(30.0), np.arange(30.0)))
    faces = np.array([[i, i + 1, i + 30] for i in range(840)]).T
    scene = Scene()
    scene.append(Mesh("wave", lambda t: np.stack([x, y, np.sin(x + t)]), faces))
    times = [frame / 20 for frame in range(20)]
    page = build_page(scene.generate_data(times), "wave", 2048)
    empty = build_page(Scene().generate_data(times), "wave", 2048)
    text = json.dumps(scene.generate_data(times))
    assert len(page) - len(empty) < len(text) / 10
