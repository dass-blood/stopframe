"""The release archive checks."""

import importlib.util
import io
import os
import tarfile
import tempfile
import unittest

from support import ROOT

SCRIPT = os.path.join(ROOT, "tools", "archive.py")


@unittest.skipUnless(os.path.exists(SCRIPT), "not in the sdist")
@unittest.skipUnless(hasattr(tarfile, "data_filter"), "this Python cannot filter archives")
class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("archive", SCRIPT)
        cls.archive = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.archive)

    def test_members_outside_the_archive_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.tar.gz")
            with tarfile.open(path, "w:gz") as t:
                info = tarfile.TarInfo("../stopframe-escaped")
                info.size = 1
                t.addfile(info, io.BytesIO(b"x"))
            with self.assertRaises(tarfile.OutsideDestinationError):
                self.archive.check(path)

    def test_inside(self):
        folder = os.path.realpath(tempfile.gettempdir())
        self.assertTrue(self.archive.inside(os.path.join(folder, "a", "b.py"), folder))
        self.assertFalse(self.archive.inside(folder + "-other", folder))
        self.assertFalse(self.archive.inside("b.py", folder))


if __name__ == "__main__":
    unittest.main()
