import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("stage", Path(__file__).with_name("stage.py"))
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


class StageTests(unittest.TestCase):
    def test_rejects_runner_libraries(self):
        def fake_output(tool, *args):
            if "-D" in args:
                return "binary:\n"
            return "binary:\n\t/opt/homebrew/lib/libglib.dylib (compatibility version 1.0.0)\n"
        with patch.object(stage, "output", fake_output):
            with self.assertRaisesRegex(SystemExit, "non-system library"):
                stage.verify_dependencies(Path("binary"))

    def test_accepts_system_libraries_and_dylib_id(self):
        def fake_output(tool, *args):
            if "-D" in args:
                return "binary:\n@rpath/libheaptrace.dylib\n"
            return ("binary:\n\t@rpath/libheaptrace.dylib (compatibility version 1.0.0)\n"
                    "\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0)\n")
        with patch.object(stage, "output", fake_output):
            stage.verify_dependencies(Path("binary"))

    def test_rejects_universal_or_wrong_thin_slice(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "binary"
            binary.write_bytes(b"fixture")
            for architectures in ("arm64 x86_64", "x86_64"):
                with self.subTest(architectures=architectures):
                    with patch.object(stage, "output", return_value=architectures):
                        with self.assertRaisesRegex(SystemExit, "Expected only arm64"):
                            stage.verify_slice(binary, "arm64")

    def test_signing_clears_attributes_before_signing_and_verifying(self):
        path = Path("binary")
        with patch.object(stage.subprocess, "run") as run:
            stage.sign_binary(path)
        self.assertEqual([call.args[0] for call in run.call_args_list], [
            ["xattr", "-c", str(path)],
            ["codesign", "--force", "--sign", "-", str(path)],
            ["codesign", "--verify", "--strict", str(path)],
        ])
        self.assertTrue(all(call.kwargs["check"] for call in run.call_args_list))

    def test_missing_slice_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(SystemExit, "Missing slice"):
                stage.merge([Path(tmp) / "missing"], Path(tmp) / "output")


if __name__ == "__main__":
    unittest.main()
