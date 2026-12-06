"""Check that texture compression preserves the geometry and IDs in a GLB."""

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blender" / "scripts"))

from compress_glb_textures import BASIS_EXTENSION, compress_glb_textures


def _write_glb(path, model, binary):
    document = json.dumps(model).encode()
    document += b" " * (-len(document) % 4)
    path.write_bytes(
        struct.pack("<4sIII4s", b"glTF", 2, 28 + len(document) + len(binary), len(document), b"JSON")
        + document + struct.pack("<I4s", len(binary), b"BIN\0") + binary
    )


class GlbTextureCompressionTests(unittest.TestCase):
    def test_replaces_color_texture_and_preserves_geometry_and_mixed_use_image(self):
        geometry = b"geometry"
        color = b"base" * 80
        mixed = b"data" * 64
        binary = color + geometry + mixed
        model = {
            "asset": {"version": "2.0"},
            "buffers": [{"byteLength": len(binary)}],
            "bufferViews": [
                {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
                for offset, data in ((0, color), (len(color), geometry), (len(color + geometry), mixed))
            ],
            "images": [{"bufferView": view, "mimeType": "image/png"} for view in (0, 2)],
            "textures": [{"source": 0}, {"source": 1}],
            "materials": [
                {"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}, "normalTexture": {"index": 1}},
                {"pbrMetallicRoughness": {"baseColorTexture": {"index": 1}}},
            ],
            "meshes": [{"primitives": [{"extensions": {"KHR_draco_mesh_compression": {"bufferView": 1}}}]}],
            "nodes": [{"mesh": 0, "extras": {"archgen_wall_id": "wall-1"}}],
            "extensionsUsed": ["KHR_draco_mesh_compression"],
        }
        compressed = b"KTX2 texture data"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.glb"
            _write_glb(path, model, binary)
            with patch("compress_glb_textures._encode_texture", return_value=compressed) as encode:
                compress_glb_textures(path, "toktx")
            result = path.read_bytes()

        encode.assert_called_once()
        self.assertIs(encode.call_args.args[-2], True)
        json_size, = struct.unpack_from("<I", result, 12)
        updated = json.loads(result[20:20 + json_size])
        self.assertEqual([BASIS_EXTENSION], updated["extensionsRequired"])
        self.assertEqual({"extensions": {BASIS_EXTENSION: {"source": 0}}}, updated["textures"][0])
        self.assertEqual(model["textures"][1], updated["textures"][1])
        self.assertEqual(model["materials"], updated["materials"])
        self.assertEqual(model["meshes"], updated["meshes"])
        self.assertEqual(model["nodes"], updated["nodes"])
        for view, data in zip(updated["bufferViews"], (compressed, geometry, mixed)):
            start = 28 + json_size + view["byteOffset"]
            self.assertEqual(data, result[start:start + view["byteLength"]])
