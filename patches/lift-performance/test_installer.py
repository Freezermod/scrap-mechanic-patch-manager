"""Run with python -m unittest discover, optionally with SM_LIFT_LUA=/path/to/Lift.lua."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import lift_performance as lift


class Installer(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.game = Path(scratch.name)
        self.lua = self.game / "Data/Scripts/game/Lift.lua"
        self.lua.parent.mkdir(parents=True)
        self.module = self.game / "Release/DLLModules" / lift.MODULE
        self.module.parent.mkdir(parents=True)
        self.loader = self.game / "Release/vcruntime140_1.dll"
        self.loader.write_bytes(b"loader")
        self.original = (b"\tlocal isCarryable = false\n\tselect()\n"
                         b"\t-- Unselect invalid bodies\n\tunselect()\n" + lift.COLLISION + b"\tact()\n")
        self.lua.write_bytes(self.original)
        for change in (patch.object(lift, "supported", return_value=True),
                       patch.object(lift, "LOADER_HASH", hashlib.sha256(b"loader").hexdigest()),
                       patch.object(lift, "ORIGINAL", hashlib.sha256(self.original).hexdigest())):
            change.start()
            self.addCleanup(change.stop)

    def test_round_trip_and_repair(self):
        for _ in range(2):
            self.assertTrue(lift.configure(self.game, "enable")["enabled"])
        self.assertTrue(lift.configure(self.game, "status")["enabled"])
        self.module.unlink()
        self.assertFalse(lift.configure(self.game, "status")["enabled"])
        self.assertTrue(lift.configure(self.game, "enable")["enabled"])
        self.loader.unlink()
        for _ in range(2):
            self.assertFalse(lift.configure(self.game, "disable")["enabled"])
        self.assertEqual(self.lua.read_bytes(), self.original)
        self.assertFalse(self.module.exists())

    def test_protect_user_files(self):
        self.lua.write_bytes(self.original + b"-- edited")
        with self.assertRaises(ValueError):
            lift.configure(self.game, "enable")
        self.assertFalse(self.module.exists())
        self.lua.write_bytes(self.original)
        lift.configure(self.game, "enable")
        contents = self.lua.read_bytes()
        self.lua.write_bytes(contents + b"-- edited")
        with self.assertRaises(ValueError):
            lift.configure(self.game, "disable")
        self.assertEqual(self.lua.read_bytes(), contents + b"-- edited")
        self.lua.write_bytes(contents)
        self.module.write_bytes(b"custom")
        with self.assertRaises(ValueError):
            lift.configure(self.game, "disable")
        self.assertEqual(self.module.read_bytes(), b"custom")

    def test_unsafe_paths_and_missing_loader(self):
        self.module.symlink_to(self.lua)
        with self.assertRaises(ValueError):
            lift.configure(self.game, "enable")
        self.module.unlink()
        self.loader.unlink()
        with self.assertRaises(ValueError):
            lift.configure(self.game, "enable")
        self.assertEqual(self.lua.read_bytes(), self.original)

    def test_partial_write_fails_cleanly(self):
        real = lift.write

        def disk_error(file, data):
            if file == self.lua:
                raise OSError("write failed")
            real(file, data)

        with patch.object(lift, "write", disk_error), self.assertRaises(OSError):
            lift.configure(self.game, "enable")
        self.assertFalse(self.module.exists())
        self.assertEqual(self.lua.read_bytes(), self.original)


class Client(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("SM_LIFT_LUA") and shutil.which("luajit"),
                         "Requires a local original Lift.lua and LuaJIT")
    def test_client(self):
        data = Path(os.environ["SM_LIFT_LUA"]).read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "Lift.lua"
            script.write_bytes(lift.patched(data))
            self.assertEqual(lift.original(script.read_bytes()), data)
            subprocess.run(["luajit", Path(__file__).with_name("test_preview.lua"), script], check=True)
