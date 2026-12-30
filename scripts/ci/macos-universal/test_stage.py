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

    def test_universal_requires_exactly_two_architectures(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "binary with spaces"
            binary.write_bytes(b"fixture")
            for arches in ("arm64 x86_64", "x86_64 arm64"):
                with self.subTest(arches=arches), patch.object(stage, "output", return_value=arches) as out:
                    stage.verify_universal(binary)
                    out.assert_called_once_with("lipo", "-archs", str(binary))
            for arches in ("", "arm64", "x86_64", "arm64 arm64", "arm64 x86_64 arm64e"):
                with self.subTest(arches=arches), patch.object(stage, "output", return_value=arches):
                    with self.assertRaisesRegex(SystemExit, "Expected exactly arm64 x86_64"):
                        stage.verify_universal(binary)

    def test_merge_uses_supported_lipo_query_and_keeps_signing(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = [Path(tmp) / arch for arch in stage.ARCHES]
            dst = Path(tmp) / "fat binary"
            for path in src:
                path.write_bytes(b"thin fixture")
            def create(command, *, check):
                self.assertEqual(command, ["lipo", "-create", *map(str, src), "-output", str(dst)])
                self.assertTrue(check)
                dst.write_bytes(b"fat fixture")
            with (patch.object(stage.subprocess, "run", side_effect=create),
                  patch.object(stage, "output", return_value="x86_64 arm64") as out,
                  patch.object(stage, "verify_dependencies") as deps,
                  patch.object(stage, "sign_binary") as sign):
                stage.merge(src, dst)
                out.assert_called_once_with("lipo", "-archs", str(dst))
                deps.assert_called_once_with(dst)
                sign.assert_called_once_with(dst)
                self.assertEqual(dst.stat().st_mode & 0o777, 0o755)

    def test_verify_universal_cli_checks_every_binary(self):
        with (patch.object(stage.sys, "argv", ["stage.py", "--verify-universal", "one", "two"]),
              patch.object(stage, "verify_universal") as verify):
            stage.main()
            self.assertEqual([c.args[0] for c in verify.call_args_list], [Path("one"), Path("two")])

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
