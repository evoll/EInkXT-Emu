import json
from pathlib import Path
import tempfile
import unittest
import artifacts as m

SHA = "a" * 40
REF = "0.9.9-rc1"


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.output = self.root / "output"
        self.names = m.expected(REF, SHA)
        for name in self.names:
            (self.source / name).write_bytes(name.encode())

    def test_exact_seven(self):
        self.assertEqual(len(self.names), 7)
        m.collect(self.source, self.output, SHA, REF)
        self.assertEqual(len(m.verify(self.output, SHA, REF)["files"]), 7)

    def test_tampering(self):
        m.collect(self.source, self.output, SHA, REF)
        (self.output / next(iter(self.names))).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            m.verify(self.output, SHA, REF)

    def test_wrong_commit(self):
        m.collect(self.source, self.output, SHA, REF)
        with self.assertRaisesRegex(ValueError, "identity"):
            m.verify(self.output, "b" * 40, REF)

    def test_unexpected_asset(self):
        m.collect(self.source, self.output, SHA, REF)
        (self.output / "extra.zip").touch()
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            m.verify(self.output, SHA, REF)

    def test_missing_before_staging(self):
        (self.source / next(iter(self.names))).unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            m.collect(self.source, self.output, SHA, REF)
        self.assertFalse(self.output.exists())

    def test_duplicate(self):
        sub = self.source / "nested"
        sub.mkdir()
        (sub / next(iter(self.names))).write_bytes(b"duplicate")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            m.collect(self.source, self.output, SHA, REF)

    def test_test_ref_and_bad_ref(self):
        self.assertEqual(m.version_for("ci/runner-modernization", SHA), "gaaaaaaaa")
        with self.assertRaises(ValueError):
            m.version_for("main", SHA)


if __name__ == "__main__":
    unittest.main()
