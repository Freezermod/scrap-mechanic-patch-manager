"""Exercise the shared installer without a game or loader installation."""

from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "patches"), *sys.path]):
    import native_installer as installer


class NativeInstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.game = Path(temp.name)
        self.release = self.game / "Release"
        self.release.mkdir()
        self.exe = self.release / "ScrapMechanic.exe"
        self.exe.write_bytes(b"original")
        (self.release / "vcruntime140_1.dll").write_bytes(b"loader")
        self.enterContext(patch.object(installer, "LOADER_HASH", sha256(b"loader").hexdigest()))
        (self.game / "runtime").mkdir()
        self.patches = []
        for name in ("UnlimitedZoom", "LiftRetention"):
            module = name + ".dll"
            (self.game / "runtime" / module).write_bytes(name.encode())
            regions = ((1, 3, sha256(b"rig").hexdigest()),)
            self.patches.append(installer.Patch(self.game, name, name, module, "0.1.0", regions))

    def test_independent_installation(self):
        for item in self.patches:
            for action in ("enable", "enable", "status"):
                self.assertTrue(installer.configure(self.game, action, item)["enabled"])
        first, second = self.patches
        for _ in range(2):
            self.assertFalse(installer.configure(self.game, "disable", first)["enabled"])
        self.assertTrue(installer.configure(self.game, "status", second)["enabled"])
        self.assertEqual(self.exe.read_bytes(), b"original")

    def test_modified_module_preserved(self):
        item = self.patches[0]
        installer.configure(self.game, "enable", item)
        dll = self.release / "DLLModules" / item.module
        dll.write_bytes(b"external")
        for action in ("enable", "disable"):
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                installer.configure(self.game, action, item)
            self.assertEqual(dll.read_bytes(), b"external")

    def test_loader_and_build_guards(self):
        item = self.patches[1]
        (self.release / "vcruntime140_1.dll").unlink()
        with self.assertRaisesRegex(ValueError, "Injector"):
            installer.configure(self.game, "enable", item)
        self.exe.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "unmodified"):
            installer.configure(self.game, "enable", item)
        self.assertFalse((self.release / "DLLModules").exists())
