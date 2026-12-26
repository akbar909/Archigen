"""Check that texture compression preserves the geometry and IDs in a GLB."""

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blender" / "scripts"))

from compress_glb_textures import (
    BASIS_EXTENSION,
    _encode_texture,
    _image_dimensions,
    compress_glb_textures,
    main,
)


def _write_glb(path, model, binary):
    document = json.dumps(model).encode()
    document += b" " * (-len(document) % 4)
    path.write_bytes(
        struct.pack("<4sIII4s", b"glTF", 2, 28 + len(document) + len(binary), len(document), b"JSON")
        + document + struct.pack("<I4s", len(binary), b"BIN\0") + binary
    )


class GlbTextureCompressionTests(unittest.TestCase):
    def test_reads_png_and_jpeg_dimensions_for_safe_downscaling(self):
        png = bytearray(24)
        png[:8] = b"\x89PNG\r\n\x1a\n"
        struct.pack_into(">II", png, 16, 2048, 1024)
        jpeg = b"\xff\xd8\xff\xc0\x00\x08\x08\x02\x00\x04\x00\x03\x03"

        self.assertEqual((2048, 1024), _image_dimensions(png, "image/png"))
        self.assertEqual((1024, 512), _image_dimensions(jpeg, "image/jpeg"))

    def test_encoder_scales_large_textures_before_ktx_encoding(self):
        jpeg = b"\xff\xd8\xff\xc0\x00\x08\x08\x08\x00\x04\x00\x02\x03" + (b"x" * 200)
        encoded = bytearray(100)
        encoded[:12] = b"\xabKTX 20\xbb\r\n\x1a\n"
        struct.pack_into("<II", encoded, 20, 1024, 512)

        def encode(args, **_kwargs):
            Path(args[-2]).write_bytes(encoded)

        with tempfile.TemporaryDirectory() as directory:
            with patch("compress_glb_textures.subprocess.run", side_effect=encode) as run:
                result = _encode_texture("toktx", Path(directory), jpeg, "image/jpeg", True, 30)

        self.assertEqual(bytes(encoded), result)
        self.assertIn("--scale", run.call_args.args[0])
        self.assertIn("0.5", run.call_args.args[0])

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

    def test_batch_cli_finds_nested_glbs_and_uses_encoder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "one.glb"
            second = root / "nested" / "two.glb"
            second.parent.mkdir()
            first.touch()
            second.touch()

            with patch("compress_glb_textures.compress_glb_textures", return_value=False) as compress:
                result = main(["--recursive", "--encoder", "toktx", str(root)])

        self.assertEqual(0, result)
        self.assertCountEqual(
            [(first, "toktx", 1024), (second, "toktx", 1024)],
            [call.args for call in compress.call_args_list],
        )
