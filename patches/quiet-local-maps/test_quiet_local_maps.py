"""Offline installer checks with disposable files."""
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import quiet_local_maps as maps


class QuietMapsTests(unittest.TestCase):
    def setUp(self):
        self.game = Path(self.enterContext(tempfile.TemporaryDirectory()))
        release = self.game / "Release"
        release.mkdir()
        self.module = release / "DLLModules" / maps.MODULE
        self.exe = release / "ScrapMechanic.exe"
        self.exe.write_bytes(b"fixture")
        self.loader = release / "vcruntime140_1.dll"
        self.loader.write_bytes(b"loader")
        runtime = self.game / "runtime"
        runtime.mkdir()
        (runtime / maps.MODULE).write_bytes(b"test module")
        self.enterContext(patch.multiple(
            maps, __file__=str(self.game / "installer.py"),
            REGIONS=((0, 7, sha256(b"fixture").hexdigest()),),
            LOADER_HASH=sha256(b"loader").hexdigest(),
        ))

    def test_reversible(self):
        for action in ("enable", "enable", "status"):
            self.assertTrue(maps.configure(self.game, action)["enabled"])
        self.assertEqual(self.module.read_bytes(), b"test module")
        for action in ("disable", "disable", "status"):
            self.assertFalse(maps.configure(self.game, action)["enabled"])
        self.assertFalse(self.module.exists())
        self.assertEqual(self.exe.read_bytes(), b"fixture")

    def test_refuses_unknown_game_or_loader(self):
        self.loader.unlink()
        with self.assertRaisesRegex(ValueError, "Injector"):
            maps.configure(self.game, "enable")
        self.exe.write_bytes(b"unknown")
        with self.assertRaisesRegex(ValueError, "0.7.3"):
            maps.configure(self.game, "enable")
        self.assertFalse(self.module.exists())

    def test_preserves_foreign_module(self):
        maps.configure(self.game, "enable")
        self.module.write_bytes(b"other")
        for action in ("enable", "disable"):
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                maps.configure(self.game, action)
        self.assertEqual(self.module.read_bytes(), b"other")

    def test_modes_and_upgrade(self):
        setting = self.exe.parent / "QuietLocalMaps.mode"
        with self.assertRaises(ValueError):
            maps.configure(self.game, "mode", "all")
        self.assertEqual(maps.configure(self.game, "enable")["mode"], "tiles")
        (self.game / "runtime" / maps.MODULE).write_bytes(b"upgrade")
        maps.configure(self.game, "mode", "all")
        self.assertEqual(self.module.read_bytes(), b"upgrade")
        self.assertEqual(setting.read_bytes(), b"all")
        for action in ("status", "enable"):
            self.assertEqual(maps.configure(self.game, action)["mode"], "all")
        with self.assertRaises(ValueError):
            maps.configure(self.game, "mode", "bad")
        maps.configure(self.game, "mode", "tiles")
        self.assertEqual(maps.configure(self.game, "status")["mode"], "tiles")
        maps.configure(self.game, "disable")
        self.assertFalse(setting.exists())
