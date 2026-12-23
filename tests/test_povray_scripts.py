import numpy as np
import pytest

from svt import Mesh, Scene, Sphere

VERTICES = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]).T
FACES = np.array([[0, 1, 2], [0, 2, 3]]).T


def script(item):
    item.generate_script(0)
    return str(item)


@pytest.mark.parametrize(
    "color",
    [
        [0.1, 0.2, 0.3],
        (0.1, 0.2, 0.3),
        np.array([0.1, 0.2, 0.3]),
        lambda t: (0.1, 0.2, 0.3),
        lambda t: np.array([0.1, 0.2, 0.3]),
    ],
    ids=["list", "tuple", "array", "tuple function", "array function"],
)
def test_color_types(color):
    sphere = Sphere("s", [0, 0, 0], 1)
    mesh = Mesh("m", VERTICES, FACES)
    sphere.color = mesh.color = color
    light = Scene.Light([0, 5, 0], color)
    for item in (sphere, mesh, light):
        assert "color rgb<0.1,0.2,0.3>" in script(item)


@pytest.mark.parametrize("convert", [np.array, tuple, list])
def test_face_color_list_types(convert):
    mesh = Mesh("m", VERTICES, FACES)
    mesh.face_color.list = convert([(1, 0), (0, 0), (0, 1), (0, 0.5)])
    mesh.face_color.indices = [0, 1]
    text = script(mesh)
    assert "rgbt <1.0,0.0,0.0,0.0>" in text
    assert "rgbt <0.0,0.0,1.0,0.5>" in text


@pytest.mark.parametrize("texture", ["color", "face_color", "image_map"])
def test_mesh_shadow(texture):
    mesh = Mesh("m", VERTICES, FACES)
    if texture == "face_color":
        mesh.face_color.indices = [0, 0]
    elif texture == "image_map":
        mesh.uv_vectors = VERTICES[:2]
        mesh.image_map.path = "image.png"
    assert "no_shadow" not in script(mesh)

    mesh.shadow = False
    # POV-Ray only accepts object modifiers after the mesh2 data and textures.
    assert script(mesh).split()[-2:] == ["no_shadow", "}"]
