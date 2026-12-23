import importlib.util
import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from svt import Cone, Cylinder, Mesh, Plane, Scene, Sphere, SphereSweep

SHOWCASE = Path(__file__).parents[1] / "examples" / "ShowcaseExample" / "showcase.py"
TIMES = [0, 0.5, 1.0]

VERTICES = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]).T
FACES = np.array([[0, 1, 2], [0, 2, 3]]).T


@pytest.fixture
def showcase_scene():
    spec = importlib.util.spec_from_file_location("showcase", SHOWCASE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scene, _ = module.build_showcase_scene()
    return scene


def assert_plain(value):
    """Only built-in JSON types are allowed, not numpy subclasses of them."""
    if type(value) is dict:
        assert all(type(key) is str for key in value)
        value = list(value.values())
    if type(value) is list:
        for item in value:
            assert_plain(item)
    else:
        assert value is None or type(value) in (bool, int, float, str)


def generate_scripts(scene, time):
    items = [*scene.cameras, *scene.lights, *scene.objects]
    for item in items:
        item.generate_script(time)
    return [scene.background.generate_script(time), *map(str, items)]


def test_showcase_exports_to_json(showcase_scene, tmp_path):
    data = showcase_scene.generate_data(TIMES)
    assert_plain(data)

    showcase_scene.export_json(str(tmp_path / "scene"), TIMES)
    assert json.loads((tmp_path / "scene.json").read_text()) == data

    assert data["times"] == TIMES
    assert {item["type"] for item in data["objects"]} == {
        "sphere",
        "cylinder",
        "cone",
        "plane",
        "sphere_sweep",
        "mesh",
    }
    assert [item["name"] for item in data["objects"]] == [
        item.name for item in showcase_scene.objects
    ]


def test_showcase_samples_functions_of_time(showcase_scene):
    data = showcase_scene.generate_data(TIMES)
    objects = {item["name"]: item for item in data["objects"]}

    assert data["background"]["color"]["frames"][1] == pytest.approx([0.1, 0.1, 0.1, 0])
    assert data["cameras"][0]["location"]["frames"][0] == pytest.approx([0, 5, -20])
    assert objects["sphere_plain"]["position"]["frames"] == [
        pytest.approx([-8, 1 + np.sin(t), 0]) for t in TIMES
    ]
    assert objects["sweep"]["transmit"]["frames"] == pytest.approx(
        [0.5 + 0.5 * np.sin(t) for t in TIMES]
    )
    vertices = objects["mesh_facecolors"]["vertices"]["frames"]
    assert vertices[2][2] == pytest.approx([7, 5 + np.sin(1), 4])
    palette = objects["mesh_facecolors"]["face_color"]["list"]["frames"]
    assert palette[2][1] == pytest.approx([0, 0, 1, 0.5 + 0.5 * np.cos(1)])


def test_export_survives_save_and_load(showcase_scene, tmp_path):
    showcase_scene.export(str(tmp_path / "scene"))
    loaded = Scene.load(str(tmp_path / "scene.gz"))
    assert loaded.generate_data(TIMES) == showcase_scene.generate_data(TIMES)


def test_generate_data_leaves_povray_scripts_unchanged(showcase_scene):
    before = generate_scripts(showcase_scene, 0.5)
    showcase_scene.generate_data(TIMES)
    assert generate_scripts(showcase_scene, 0.5) == before


@pytest.mark.parametrize(
    "item, expected",
    [
        (
            Sphere("s", [1, 2, 3], 0.5),
            {"type": "sphere", "position": [1, 2, 3], "radius": 0.5},
        ),
        (
            Cylinder("c", [0, 0, 0], [0, 2, 0], 1),
            {
                "type": "cylinder",
                "start_position": [0, 0, 0],
                "end_position": [0, 2, 0],
                "radius": 1,
            },
        ),
        (
            Cone("c", [0, 0, 0], 2, [0, 3, 0], 1, open=True),
            {
                "type": "cone",
                "base_position": [0, 0, 0],
                "base_radius": 2,
                "cap_position": [0, 3, 0],
                "cap_radius": 1,
                "open": True,
            },
        ),
        (
            Plane("p", [0, 1, 0], -1),
            {"type": "plane", "normal": [0, 1, 0], "distance": -1},
        ),
        (
            SphereSweep("s", np.array([[0, 0, 0], [1, 2, 3]]).T, [0.1, 0.2]),
            {
                "type": "sphere_sweep",
                "position": [[0, 0, 0], [1, 2, 3]],
                "radius": [0.1, 0.2],
                "interpolation_method": "linear_spline",
            },
        ),
        (
            Mesh("m", VERTICES, FACES),
            {
                "type": "mesh",
                "vertices": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
                "faces_indices": [[0, 1, 2], [0, 2, 3]],
                "vertex_normals": None,
                "uv_vectors": None,
                "face_color": None,
            },
        ),
    ],
    ids=lambda value: value["type"] if isinstance(value, dict) else "",
)
def test_object_geometry(item, expected):
    data = item.generate_data(TIMES)
    assert_plain(data)
    assert {key: data[key] for key in expected} == expected


def test_texture_fields():
    sphere = Sphere("s", [0, 0, 0], 1)
    sphere.color = [0.1, 0.2, 0.3]
    sphere.transmit = 0.4
    sphere.shadow = False
    sphere.image_map.path = "image.png"
    sphere.image_map.type = 1
    sphere.finish.metallic = True
    sphere.finish.reflection = lambda t: t
    data = sphere.generate_data(TIMES)

    assert data["color"] == [0.1, 0.2, 0.3]
    assert data["transmit"] == 0.4
    assert data["shadow"] is False
    assert data["image_map"] == {"path": "image.png", "type": 1}
    assert data["bump_map"] is None
    assert data["finish"]["metallic"] is True
    assert data["finish"]["reflection"] == {"frames": TIMES}
    assert data["finish"]["ambient"] == 0.1


def test_mesh_optional_arrays():
    mesh = Mesh("m", VERTICES, FACES)
    mesh.vertex_normals = np.array([[0, 0, 1]] * 4).T
    mesh.uv_vectors = np.array([[0, 0], [1, 0], [1, 1], [0, 1]]).T
    mesh.face_color.list = np.array([[1, 0, 0, 0], [0, 0, 1, 0.5]]).T
    mesh.face_color.indices = [0, 1]
    data = mesh.generate_data(TIMES)

    assert data["vertex_normals"] == [[0, 0, 1]] * 4
    assert data["uv_vectors"] == [[0, 0], [1, 0], [1, 1], [0, 1]]
    assert data["face_color"] == {
        "list": [[1, 0, 0, 0], [0, 0, 1, 0.5]],
        "indices": [0, 1],
    }


def test_mesh_image_map_requires_uv_vectors():
    mesh = Mesh("m", VERTICES, FACES)
    mesh.image_map.path = "image.png"
    with pytest.raises(AttributeError, match="uv_vectors"):
        mesh.generate_data(TIMES)


def test_lights_are_listed_per_camera():
    scene = Scene()
    for name in ("left", "right"):
        scene.add_camera(name, location=[0, 0, -5], angle=40, look_at=[0, 0, 0])
    scene.add_light(location=[0, 5, 0], color=[1, 1, 1])
    scene.add_light(camera_id=1, location=[5, 5, 0], color=[1, 0, 0], shadow=False)
    data = scene.generate_data([0])

    assert data["cameras"] == [
        {
            "name": name,
            "angle": 40,
            "location": [0, 0, -5],
            "look_at": [0, 0, 0],
            "sky": [0, 1, 0],
            "lights": lights,
        }
        for name, lights in (("left", [0]), ("right", [1, 0]))
    ]
    assert data["lights"][1] == {
        "location": [5, 5, 0],
        "color": [1, 0, 0],
        "shadow": False,
    }


def test_functions_receive_times_as_given():
    """Like render_frames, so a function may use integer times as indices."""
    radii = [1, 2, 3]
    sphere = Sphere("s", [0, 0, 0], lambda t: radii[t])
    assert sphere.generate_data(range(3))["radius"] == {"frames": radii}


def test_other_real_number_types():
    sphere = Sphere("s", [np.float32(1), Fraction(1, 2), 0], np.int64(2))
    data = sphere.generate_data([0])
    assert_plain(data)
    assert data["position"] == [1, 0.5, 0]


def test_non_finite_values_are_rejected():
    sphere = Sphere("s", [0, 0, 0], lambda t: 1 if t == 0 else float("nan"))
    with pytest.raises(ValueError, match="Sphere.radius"):
        sphere.generate_data(TIMES)


def test_empty_times_are_rejected():
    with pytest.raises(ValueError, match="times"):
        Scene().generate_data([])
