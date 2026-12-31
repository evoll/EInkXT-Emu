from pathlib import Path
import stat
import tempfile
import unittest
import zipfile

import artifacts
import codemagic_artifacts as m

SHA = 'a' * 40
REF = 'ci/runner-modernization'


class CodemagicArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        source = root / 'source'
        source.mkdir()
        self.packages = root / 'packages'
        self.archive = root / 'result.zip'
        self.output = root / 'verified'
        for name in artifacts.expected(REF, SHA):
            (source / name).write_bytes(name.encode())
        artifacts.collect(source, self.packages, SHA, REF)

    def write(self, *, extra=None, omit=None):
        with zipfile.ZipFile(self.archive, 'w') as archive:
            for path in self.packages.iterdir():
                if path.name != omit:
                    archive.write(path, 'external-macos-dist/' + path.name)
            if extra:
                archive.writestr(*extra)

    def verify(self, sha=SHA):
        return m.verify_zip(self.archive, self.output, sha, REF)

    def test_exact_package_set(self):
        self.write()
        self.assertEqual(len(self.verify()['files']), 7)
        self.assertTrue(self.output.is_dir())

    def test_wrong_sha(self):
        self.write()
        with self.assertRaises(ValueError):
            self.verify('b' * 40)
        self.assertFalse(self.output.exists())

    def test_extra_and_traversal(self):
        for name in ['extra', '../outside', '/absolute', 'folder\\evil']:
            self.write(extra=(name, b'evil'))
            with self.assertRaises(ValueError):
                self.verify()
            self.assertFalse(self.output.exists())

    def test_duplicate_basename(self):
        name = next(iter(artifacts.expected(REF, SHA)))
        self.write(extra=('other/' + name, b'wrong'))
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.verify()

    def test_symlink(self):
        name = next(iter(artifacts.expected(REF, SHA)))
        link = zipfile.ZipInfo(name)
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.write(extra=(link, b'outside'), omit=name)
        with self.assertRaisesRegex(ValueError, 'special'):
            self.verify()

    def test_missing(self):
        self.write(omit=next(iter(artifacts.expected(REF, SHA))))
        with self.assertRaises(ValueError):
            self.verify()

    def test_corruption(self):
        path = self.packages / next(iter(artifacts.expected(REF, SHA)))
        path.write_bytes(b'x' * path.stat().st_size)
        self.write()
        with self.assertRaisesRegex(ValueError, 'checksum'):
            self.verify()
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
