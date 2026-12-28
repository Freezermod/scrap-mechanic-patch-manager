"""Exercise version selection without changing the user's game or configuration."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from patch_manager import run_patch
from patch_sources import release_list, save_json, source_file


class Versions(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.game = Path(root.name)
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=root.name, APPDATA=root.name))
        self.enterContext(patch("patch_manager.ensure_closed"))
        self.source = "https://example.org/demo.json"
        self.archives = {}
        rows = []
        for version in ["1.10.0", "1.2.0", "1.0.0"]:
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as archive:
                archive.writestr("demo.py", f"""
from pathlib import Path
import json, sys
path = Path(sys.argv[2]) / "enabled"
if sys.argv[3] == "enable":
    path.write_text("{version}")
    if (path.parent / "fail-{version}").exists():
        sys.exit("failed")
elif sys.argv[3] == "disable":
    path.unlink(missing_ok=True)
print(json.dumps(dict(enabled=path.exists())))
""")
            url = f"https://example.org/{version}.zip"
            self.archives[url] = data.getvalue()
            rows.append(dict(version=version, archive=url, sha256=hashlib.sha256(data.getvalue()).hexdigest()))
        self.manifest = dict(schema=1, id="demo", paths=["game"], name="Demo", description="Example",
                             entry_point="demo.py", history=rows[:0:-1], **rows[0])
        save_json(source_file(), {"demo": {"source": self.source, "paths": ["game"]}})
        self.enterContext(patch("patch_sources.fetch", side_effect=self.fetch))
        self.enabled = self.game / "enabled"

    def fetch(self, url, limit):
        return json.dumps(self.manifest).encode() if url == self.source else self.archives[url]

    def action(self, name, version=None, **kwargs):
        return run_patch("demo", name, self.game, None, version=version, **kwargs)

    def test_stage_waits_for_update(self):
        self.action("select", "1.0.0")
        self.action("enable")
        manifest = self.game / "demo.json"
        save_json(manifest, self.manifest)
        archive = self.game / "demo-1.10.0.zip"
        archive.write_bytes(self.archives[self.manifest["archive"]])
        with patch("patch_sources.fetch", side_effect=AssertionError("unexpected download")):
            self.action("stage", key=manifest)
            for action in ("status", "check"):
                status = self.action(action)
                self.assertTrue(status["update_available"])
                self.assertEqual(status["available_version"], "1.10.0")
                self.assertEqual(status["version"], "1.0.0")
            self.assertEqual(self.enabled.read_text(), "1.0.0")
            self.action("update")
            self.assertEqual(self.enabled.read_text(), "1.10.0")
            self.assertFalse(self.action("status").get("update_available"))
            self.action("rollback")
            self.assertEqual(self.enabled.read_text(), "1.0.0")

    def test_switch_and_restore(self):
        result = self.action("versions")
        self.assertEqual([x["version"] for x in result["versions"]], ["1.10.0", "1.2.0", "1.0.0"])
        self.assertFalse(self.action("select", "1.0.0")["enabled"])
        self.assertFalse(self.enabled.exists())
        self.action("enable")
        self.action("update")
        self.assertEqual(self.enabled.read_text(), "1.10.0")
        self.action("select", "1.2.0")
        self.assertEqual(self.enabled.read_text(), "1.2.0")
        self.action("select", "1.2.0")
        self.action("rollback")
        self.assertEqual(self.enabled.read_text(), "1.10.0")
        self.action("disable")
        self.assertFalse(self.action("select", "1.0.0")["enabled"])
        self.assertFalse(self.enabled.exists())

    def test_failed_install_recovers(self):
        self.action("update")
        self.action("enable")
        (self.game / "fail-1.0.0").touch()
        with self.assertRaises(ValueError):
            self.action("select", "1.0.0")
        self.assertEqual(self.enabled.read_text(), "1.10.0")
        self.assertEqual(self.action("status")["version"], "1.10.0")

    def test_reject_changed_or_unknown_release(self):
        self.action("update")
        for version, digest in [("1.1.0", None), ("1.2.0", "0"*64)]:
            with self.assertRaises(ValueError):
                self.action("select", version, digest=digest)
        self.archives["https://example.org/1.2.0.zip"] = b"corrupt"
        with self.assertRaises(ValueError):
            self.action("select", "1.2.0")
        self.assertEqual(self.action("status")["version"], "1.10.0")

    def test_manifest_validation(self):
        m = self.manifest.copy()
        row = m.pop("history")[0]
        self.assertEqual(len(release_list(m, self.source)), 1)
        for history in [None, [row, row], [{}], [dict(row, id="wrong")],
                        [dict(row, paths=["user_data"])], [dict(row, archive="file:///example")],
                        [dict(row, version="2.0.0")], [dict(row, sha256="bad")]]:
            with self.subTest(history=history), self.assertRaises(ValueError):
                release_list(dict(m, history=history), self.source)


if __name__ == "__main__":
    unittest.main()
