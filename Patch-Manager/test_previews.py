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

    def test_custom_source(self):
        url = "https://example.org/bullet-experiments.json"
        with patch.object(sources, "fetch", return_value=b'{"custom": true}') as remote:
            self.assertEqual(sources.read_document(url), {"custom": True})
            remote.assert_called_once()
