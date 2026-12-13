"""Check discovery with disposable configuration and an in-memory publisher."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from patch_sources import (
    OFFICIAL, PROJECT, add_source, catalog, catalog_urls, catalogs_file, pause_catalog,
    refresh_catalogs, snapshot, source_file, subscriptions,
)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=home.name, APPDATA=home.name))
        self.index = "https://example.org/packs/index.json"
        self.data = {OFFICIAL: {"schema": 1, "patches": []},
                     self.index: {"schema": 1, "patches": ["one.json", "two.json"]}}
        for name in ("one", "two", "three"):
            self.data[self.url(name)] = dict(schema=1, id=name, name=name, paths=["game"],
                                              description="Example", entry_point="run.py",
                                              version="1.0.0", archive="test.zip", sha256="1" * 64)
        self.fetch = self.enterContext(patch("patch_sources.fetch", side_effect=self.download))

    def url(self, name):
        return f"https://example.org/packs/{name}.json"

    def download(self, url, limit):
        if url not in self.data:
            raise OSError("offline")
        return json.dumps(self.data[url]).encode()

    def test_public_index_and_offline_snapshot_match(self):
        index = json.loads((PROJECT / "catalog.json").read_text())
        self.assertEqual(catalog_urls(index, OFFICIAL), [entry["source"] for entry in snapshot().values()])
        self.assertTrue(snapshot().keys() <= catalog().keys())
        self.fetch.assert_not_called()

    def test_discover_on_refresh_without_package_downloads(self):
        self.assertEqual(add_source(self.index)["added"], ["one", "two"])
        self.assertEqual(catalog()["two"]["source"], self.url("two"))
        self.data[self.index]["patches"].append(self.url("three"))
        self.fetch.reset_mock()
        self.assertEqual(refresh_catalogs(), {"added": ["three"], "errors": {}})
        self.assertEqual(self.fetch.call_count, 3)  # two lists and one new manifest
        self.assertFalse((catalogs_file().parent / "packages").exists())
        self.assertEqual(add_source(self.index)["added"], [])
        self.assertEqual(len(subscriptions()), 2)

    def test_pause_resume_and_keep_installed_entries(self):
        add_source(self.index)
        pause_catalog(self.index)
        self.data[self.index]["patches"] = ["three.json"]
        self.assertEqual(refresh_catalogs()["added"], [])
        self.assertEqual(add_source(self.index)["added"], ["three"])
        self.assertTrue({"one", "two", "three"} <= catalog().keys())

    def test_individual_override_and_bundled_source_win(self):
        override = "https://other.example/one.json"
        self.data[override] = dict(self.data[self.url("one")], name="Custom")
        add_source(override, "one")
        before = source_file().read_bytes()
        self.data[self.url("two")]["id"] = "noclip"
        add_source(self.index)
        self.assertEqual(catalog()["one"]["source"], override)
        self.assertEqual(catalog()["noclip"]["source"], snapshot()["noclip"]["source"])
        self.assertEqual(source_file().read_bytes(), before)
        self.data[override]["paths"] = ["user_data"]
        with self.assertRaises(ValueError):
            add_source(override, "one")

    def test_bad_link_retries_and_offline_refresh_keeps_cache(self):
        self.data[self.index]["patches"].append("missing.json")
        result = add_source(self.index)
        self.assertEqual(result["added"], ["one", "two"])
        self.assertIn(self.url("missing"), result["errors"])
        self.data[self.url("missing")] = self.data[self.url("three")]
        self.assertEqual(refresh_catalogs()["added"], ["three"])
        before = catalog()
        self.data.clear()
        self.assertEqual(set(refresh_catalogs()["errors"]), {OFFICIAL, self.index})
        self.assertEqual(catalog(), before)

    def test_reject_invalid_catalogs(self):
        for doc in ([], {"schema": 2, "patches": []}, {"schema": 1, "patches": "x"},
                    *({"schema": 1, "patches": entries} for entries in
                      ([1], ["http://example.org/a"], ["file:///tmp/foo"], ["one", "one"], [self.index]))):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                catalog_urls(doc, self.index)
        with self.assertRaises(ValueError):
            add_source(self.index, "one")
        self.data[self.url("two")]["id"] = "one"
        with self.assertRaises(ValueError):
            add_source(self.index)
        self.assertNotIn(self.index, subscriptions())

    def test_github_relative_entries(self):
        doc = {"schema": 1, "patches": ["updates/demo.json"]}
        self.assertEqual(catalog_urls(doc, "github://owner/repo/main/list.json"),
                         ["github://owner/repo/main/updates/demo.json"])


if __name__ == "__main__":
    unittest.main()
