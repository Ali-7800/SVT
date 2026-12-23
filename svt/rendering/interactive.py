"""Builds the standalone HTML page written by `Scene.render_interactive`."""

import base64
import html
import io
import json
import re
from pathlib import Path

from PIL import Image

from svt.rendering.packing import pack_data

_VIEWER_DIRECTORY = Path(__file__).parent / "viewer"


def _embed_image(path, max_size):
    """Return an image file as a data URI, with what the viewer needs to know.

    "width" and "height" are those of the original file, because POV-Ray
    measures bumps in its pixels.
    """
    with Image.open(path) as image:
        width, height = image.size
        alpha = "A" in image.getbands() or "transparency" in image.info
        keep_lossless = alpha or image.format != "JPEG"
        image = image.convert("RGBA" if alpha else "RGB")
    image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)

    buffer = io.BytesIO()
    if keep_lossless:
        image.save(buffer, "PNG")
        mime_type = "image/png"
    else:
        image.save(buffer, "JPEG", quality=90)
        mime_type = "image/jpeg"
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return {
        "uri": f"data:{mime_type};base64,{encoded}",
        "width": width,
        "height": height,
        "alpha": alpha,
    }


def build_page(data, title, max_image_size):
    """Return a standalone HTML page that shows a scene.

    Parameters
    ----------
    data : dict
        Output of `Scene.generate_data`.
    title : str
        Title of the page.
    max_image_size : int
        Longest side in pixels of the embedded images.
    """
    paths = {
        item[name]["path"]
        for item in data["objects"]
        for name in ("image_map", "bump_map")
        if item[name] is not None
    }
    images = {path: _embed_image(path, max_image_size) for path in sorted(paths)}
    packed, blocks = pack_data(data)
    scene_json = json.dumps(
        {**packed, "images": images}, allow_nan=False, separators=(",", ":")
    )

    def read(name):
        return (_VIEWER_DIRECTORY / name).read_text(encoding="utf-8")

    parts = {
        "title": html.escape(title),
        # Keeps text such as an object named "</script>" from ending the element
        "data": scene_json.replace("<", "\\u003c"),
        "blocks": "\n".join(
            f'<script type="text/plain" class="scene-block">{block}</script>'
            for block in blocks
        ),
        "three": read("three.min.js"),
        "viewer": read("viewer.js"),
    }
    return re.sub(
        r"\{\{(title|data|blocks|three|viewer)\}\}",
        lambda match: parts[match.group(1)],
        read("template.html"),
    )
