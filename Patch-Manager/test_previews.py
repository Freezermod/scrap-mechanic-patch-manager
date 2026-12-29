"""The offline version selector must not redirect custom sources."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urljoin
import zipfile

import patch_sources as sources
from patch_manager import run_patch


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.enterContext(patch.object(sources, "PROJECT", root))
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=str(root), APPDATA=str(root)))
        self.preview = root / "previews"
        self.source = urljoin(sources.OFFICIAL, "updates/bullet-experiments.json")
        data = BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("example.py", "example")
        self.digest = sha256(data.getvalue()).hexdigest()
        self.manifest = dict(schema=1, id="bullet-experiments", name="Local", version="0.7.0",
                             entry_point="example.py", description="Preview", paths=["game"],
                             sha256=self.digest, archive="https://example.org/preview.zip")
        sources.save_json(self.preview / "bullet-experiments.json", self.manifest)
        self.archive = self.preview / f"{self.digest}.zip"
        self.archive.write_bytes(data.getvalue())

    def test_select_offline(self):
        with patch.object(sources, "fetch", side_effect=AssertionError("Unexpected download")):
            release, = sources.published_versions("bullet-experiments", dict(source=self.source, paths=["game"]))
            self.assertEqual(release, sources.read_manifest(self.source))
            entry = sources.package_path(sources.cache_package(release))[1]
            self.assertEqual(entry.read_text(), "example")

    def test_performance_versions(self):
        for name in sources.PREVIEW_PATCHES:
            with self.subTest(name=name), patch.object(sources, "fetch", side_effect=AssertionError("Download")):
                path = f"updates/{name}.json"
                sources.save_json(self.preview / f"{name}.json", dict(self.manifest, id=name))
                for url in (urljoin(sources.OFFICIAL, path), f"github://{sources.REPOSITORY}/main/{path}"):
                    manifest = sources.read_manifest(url)
                    self.assertEqual(manifest.id, name)
                    self.assertEqual(sources.cache_package(manifest)["id"], name)

    def test_local_archive_integrity(self):
        self.archive.write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            sources.cache_package(sources.read_manifest(self.source))

    def test_installed_collisions_offline_update_and_rollback(self):
        name = "physics-performance"
        game = self.preview.parent / "game"
        source = urljoin(sources.OFFICIAL, f"updates/{name}.json")
        sources.save_json(sources.source_file(), {name: dict(source=source, paths=["game"])})
        old = dict(self.manifest, id=name, version="0.10.0", sha256="1"*64)
        latest = dict(self.manifest, id=name, version="0.11.0",
                      history=[{key: old[key] for key in ("version", "archive", "sha256")}])
        sources.save_json(self.preview.parent / "updates" / f"{name}.json", old)
        sources.save_json(self.preview / f"{name}.json", latest)
        sources.save_json(sources.install_record(name, game, None), {"current": old})
        with patch.object(sources, "fetch", side_effect=AssertionError("Unexpected download")), \
                patch("patch_manager.ensure_closed"), \
                patch("patch_manager.apply_patch", side_effect=lambda *args: {"enabled": True}):
            versions = run_patch(name, "versions", game, None)["versions"]
            self.assertEqual([v["version"] for v in versions], ["0.11.0", "0.10.0"])
            for action in ("status", "check", "enable"):
                result = run_patch(name, action, game, None)
                self.assertTrue(result["update_available"])
                self.assertEqual(result["available_version"], "0.11.0")
            updated = run_patch(name, "update", game, None)
            self.assertEqual(updated["version"], "0.11.0")
            self.assertFalse(updated.get("update_available"))
            previous = run_patch(name, "rollback", game, None)
            self.assertEqual(previous["version"], "0.10.0")
            self.assertTrue(previous["update_available"])
            self.assertEqual(previous["available_version"], "0.11.0")

    def test_local_release_respects_source_and_install_paths(self):
        key = "bullet-experiments"
        entry = dict(source=self.source, paths=["game"])
        self.assertIsNone(sources.local_release(key, dict(entry, source="https://example.org/demo.json")))
        self.assertIsNone(sources.local_release(key, dict(entry, paths=["user_data"])))
        (self.preview / f"{key}.json").unlink()
        sources.save_json(self.preview.parent / "updates" / f"{key}.json", self.manifest)
        self.assertEqual(sources.local_release(key, entry).version, self.manifest["version"])

    def test_custom_source(self):
        url = "https://example.org/bullet-experiments.json"
        with patch.object(sources, "fetch", return_value=b'{"custom": true}') as remote:
            self.assertEqual(sources.read_document(url), {"custom": True})
            remote.assert_called_once()
