import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from renderer_patch import patch_renderer


class RendererCompressionTest(unittest.TestCase):
    def test_retries_oversized_deflate_without_moving_zip_entries(self):
        source = "console.log('original');\n" * 20
        updated = source + "console.log('patched');\n" * 20
        compressobj = zlib.compressobj

        def compress(*args, **kwargs):
            # Model a zlib implementation whose default settings don't fit.
            if kwargs.get("memLevel", zlib.DEF_MEM_LEVEL) == zlib.DEF_MEM_LEVEL:
                kwargs["level"] = 0
            return compressobj(*args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary:
            binary = Path(temporary) / "language_server"
            prefix = b"binary prefix"
            suffix = b"binary suffix"
            # Create a fixed-size slot larger than the fallback stream and smaller
            # than the primary stream, regardless of the host's zlib version.
            binary.write_bytes(prefix)
            with zipfile.ZipFile(binary, "a", zipfile.ZIP_DEFLATED, compresslevel=0) as archive:
                archive.writestr("main.js", source)
                archive.writestr("after.txt", "keep this entry")
            with binary.open("ab") as stream:
                stream.write(suffix)
            original = binary.read_bytes()
            with zipfile.ZipFile(binary) as archive:
                next_offset = archive.getinfo("after.txt").header_offset

            with patch("renderer_patch.patch_source", return_value=updated), patch(
                "renderer_patch.zlib.compressobj", side_effect=compress
            ):
                self.assertEqual(patch_renderer(binary), updated)

            result = binary.read_bytes()
            self.assertEqual(len(result), len(original))
            self.assertTrue(result.startswith(prefix))
            self.assertTrue(result.endswith(suffix))
            with zipfile.ZipFile(binary) as archive:
                self.assertEqual(archive.read("main.js"), updated.encode("utf-8"))
                self.assertEqual(archive.getinfo("after.txt").header_offset, next_offset)
                self.assertEqual(archive.read("after.txt"), b"keep this entry")
