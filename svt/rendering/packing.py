"""Compact storage of scene data for the interactive page.

Written as text, every coordinate takes about 20 bytes. Here the larger arrays
are stored as integers, as differences between frames, and compressed.
`unpackData` in viewer/viewer.js reads the result.
"""

import base64
import gzip

import numpy as np

# Smaller arrays stay readable, because packing them saves next to nothing.
_MIN_PACKED_NUMBERS = 32
# Steps between the smallest and largest value. About the precision of the
# 32-bit floats that a graphics card uses.
_FLOAT_STEPS = 2**20 - 1
# Data is compressed in blocks, because browsers limit the length of a string.
_BLOCK_BYTES = 2**26


def _to_array(value):
    """Return a list as a numeric array, or None if it is not worth packing."""
    try:
        array = np.asarray(value)
    except ValueError:  # rows or frames of different lengths
        return None
    if array.dtype.kind not in "iuf" or array.size < _MIN_PACKED_NUMBERS:
        return None
    return array


def _quantize(array):
    """Return integers from zero, with the offset and step to restore them.

    Points and colors get an offset and step per component.
    """
    columns = array.shape[-1] if array.ndim > 1 and array.shape[-1] <= 4 else 1
    table = array.reshape(-1, columns)
    offset = table.min(axis=0)
    if array.dtype.kind in "iu":
        step = np.ones(columns, dtype=int)
        table = table - offset
    else:
        span = table.max(axis=0) - offset
        step = np.where(span > 0, span, 1) / _FLOAT_STEPS
        table = np.rint((table - offset) / step)
    return table.astype(np.int64).reshape(array.shape), offset, step


def _differences(integers):
    """Return first or second differences along the first axis, whichever are
    smaller, and how many times the difference was taken."""
    candidates = []
    current = integers
    for order in (1, 2):
        current = np.concatenate([current[:1], np.diff(current, axis=0)])
        candidates.append((np.log2(np.abs(current) + 1).sum(), order, current))
    _, order, best = min(candidates, key=lambda candidate: candidate[:2])
    return best, order


class _Packer:
    def __init__(self):
        self.blocks = []
        self._pending = bytearray()

    def pack(self, value):
        """Replace the larger arrays in exported data with references."""
        if isinstance(value, dict):
            if set(value) == {"frames"}:
                array = _to_array(value["frames"])
                if array is not None:
                    return self._add(array, animated=True)
            return {key: self.pack(item) for key, item in value.items()}
        if isinstance(value, list):
            array = _to_array(value)
            if array is not None:
                return self._add(array, animated=False)
            return [self.pack(item) for item in value]
        return value

    def _add(self, array, animated):
        integers, offset, step = _quantize(array)
        if integers.max() >= 2**31:  # cannot be an index or a color
            raise ValueError("Integers that span more than 2**31 cannot be stored")
        differences, order = _differences(integers)
        # Zigzag coding keeps small negative numbers small. Grouping the first
        # bytes of all numbers, then the second ones, compresses better.
        unsigned = np.where(differences < 0, -2 * differences - 1, 2 * differences)
        planes = unsigned.astype("<u8").reshape(-1, 1).view(np.uint8).T
        n_planes = max((i + 1 for i in range(8) if planes[i].any()), default=1)
        reference = {
            "packed": [len(self.blocks), len(self._pending), n_planes],
            "shape": list(array.shape),
            "animated": animated,
            "order": order,
            "offset": offset.tolist(),
            "step": step.tolist(),
        }
        self._pending += planes[:n_planes].tobytes()
        if len(self._pending) >= _BLOCK_BYTES:
            self.flush()
        return reference

    def flush(self):
        if self._pending:
            compressed = gzip.compress(bytes(self._pending), 6, mtime=0)
            self.blocks.append(base64.b64encode(compressed).decode("ascii"))
            self._pending = bytearray()


def pack_data(data):
    """Return exported scene data with its larger arrays packed.

    Parameters
    ----------
    data : dict
        Output of `Scene.generate_data`. It is not modified.

    Returns
    -------
    tuple
        The data with references in place of arrays, and the list of base64
        blocks they refer to.
    """
    packer = _Packer()
    packed = {
        key: value if key == "times" else packer.pack(value)
        for key, value in data.items()
    }
    packer.flush()
    return packed, packer.blocks
