import importlib.util
import pathlib
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "prepare", pathlib.Path(__file__).with_name("prepare-gcrypt-port.py"))
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class GcryptPortTest(unittest.TestCase):
    def test_only_x64_uses_portable_assembly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            source = root / "source"
            source.mkdir()
            (source / "portfile.cmake").write_text(
                "vcpkg_make_configure(\n    OPTIONS\n        --disable-doc\n)\n")
            prepare.prepare(source, root / "overlay")
            result = (root / "overlay/portfile.cmake").read_text()
            self.assertIn('if(VCPKG_TARGET_ARCHITECTURE STREQUAL "x64")', result)
            self.assertIn("list(APPEND eink_gcrypt_options --disable-asm)", result)
            self.assertIn("${eink_gcrypt_options}", result)
            self.assertNotIn("--disable-asm", (source / "portfile.cmake").read_text())

    def test_rejects_unknown_port_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            source = root / "source"
            source.mkdir()
            (source / "portfile.cmake").write_text("unexpected port")
            with self.assertRaises(RuntimeError):
                prepare.prepare(source, root / "overlay")


if __name__ == "__main__":
    unittest.main()
