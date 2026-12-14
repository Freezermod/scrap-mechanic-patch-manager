"""Offline tests for checking, verifying and replacing a portable manager."""

import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

import manager_update as updater


@unittest.skipUnless(os.name == "posix", "AppImage installation requires Linux")
class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(updater, "VERSION", "1.4.0"))
        self.data = b"next manager"
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.url = f"https://github.com/{updater.REPOSITORY}/releases/download/manager-v1.5.0/{updater.FILENAME}"
        self.asset = dict(name=updater.FILENAME, browser_download_url=self.url,
                          size=len(self.data), digest=f"sha256:{self.sha}")
        self.release = dict(tag_name="manager-v1.5.0", assets=[self.asset])
        self.enterContext(patch.object(updater, "fetch", side_effect=lambda *_: json.dumps(self.release)))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.image = root / "My Manager.AppImage"
        self.image.write_bytes(b"old")
        self.image.chmod(0o750)

    def test_only_newer_stable_manager(self):
        self.assertEqual(updater.latest(), dict(version="1.5.0", url=self.url, size=len(self.data), sha256=self.sha))
        for tag in ("manager-v1.3.0", "manager-v1.4.0"):
            self.release["tag_name"] = tag
            self.assertIsNone(updater.latest())
        for tag in ("manager-v1.5", "manager-v1.5.0-rc1", "patch-v1.5.0"):
            self.release["tag_name"] = tag
            with self.assertRaises(ValueError):
                updater.latest()
        for flag in ("draft", "prerelease"):
            with patch.dict(self.release, tag_name="manager-v1.5.0", **{flag: True}), self.assertRaises(ValueError):
                updater.latest()

    def test_unexpected_release_asset(self):
        for changes in (dict(name="other"), dict(browser_download_url="https://example.org/x"),
                        dict(size=updater.MAX_SIZE + 1), dict(size=0), dict(digest="sha256:abc")):
            with patch.dict(self.asset, **changes), self.assertRaises(ValueError):
                updater.latest()

    def response(self, data, url=None):
        response = io.BytesIO(data)
        response.geturl = lambda: url or self.url
        return patch.object(updater, "urlopen", return_value=response)

    def test_bad_download_never_runs(self):
        for data, url in ((self.data, "http://example.org"), (b"0" * len(self.data), None),
                          (self.data[:-1], None), (self.data + b"!", None)):
            with self.response(data, url), patch.object(updater.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    self.install()
                run.assert_not_called()
                self.assertEqual(self.image.read_bytes(), b"old")
                self.assertEqual(list(self.image.parent.iterdir()), [self.image])

    def install(self):
        return updater.install(self.image, updater.identity(self.image), "1.5.0", self.sha)

    def test_changed_release_or_running_file(self):
        before = updater.identity(self.image)
        self.image.write_bytes(b"other")
        with patch.object(updater, "download") as download:
            with self.assertRaisesRegex(ValueError, "AppImage changed"):
                updater.install(self.image, before, "1.5.0", self.sha)
            self.asset["digest"] = "sha256:" + "0" * 64
            with self.assertRaisesRegex(ValueError, "release changed"):
                self.install()
            download.assert_not_called()

    def version_check(self, version="1.5.0"):
        return patch.object(updater.subprocess, "run", return_value=updater.subprocess.CompletedProcess(
            [], 0, stdout=version + "\n"))

    def test_failed_version_check(self):
        with self.response(self.data), self.version_check("1.4.0"), self.assertRaisesRegex(ValueError, "version check"):
            self.install()
        self.assertEqual(self.image.read_bytes(), b"old")

    def test_preserves_backup_permissions_and_path(self):
        occupied = self.image.with_name(self.image.name + ".previous-1.4.0")
        occupied.write_bytes(b"keep")
        with self.response(self.data), self.version_check(), patch.object(updater, "restart") as restart:
            result = self.install()
        restart.assert_called_once_with(self.image)
        self.assertEqual(self.image.read_bytes(), self.data)
        self.assertEqual(stat.S_IMODE(self.image.stat().st_mode), 0o750)
        self.assertEqual(occupied.read_bytes(), b"keep")
        self.assertEqual(Path(result["backup"]).read_bytes(), b"old")

    def test_startup_failure_restores_original_inode(self):
        before = updater.identity(self.image)
        for failure in (OSError("launch failed"), ValueError("window did not start")):
            with self.response(self.data), self.version_check(), patch.object(updater, "restart", side_effect=failure):
                with self.assertRaises(type(failure)):
                    self.install()
                self.assertEqual(updater.identity(self.image), before)
                self.assertEqual(list(self.image.parent.iterdir()), [self.image])
