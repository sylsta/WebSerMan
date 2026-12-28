#! python3  # noqa E265

"""Search for services in the plugins, on files written by the test.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_plugin_scanner
"""

# standard library
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# PyQGIS
from qgis.testing import start_app, unittest

# project
from WebSerMan.core import plugin_scanner
from WebSerMan.core.plugin_scanner import find_urls, identify, scan_plugins
from WebSerMan.core.profile_scanner import ScannedProfile

# If this file was run, and not only read, the test would stop
PYTHON = '''"""Docstring: https://doc.org/wms"""
raise SystemExit("this code must not run")
# comment: https://comment.org/wms
WMS_URL = "https://a.org/geo/wms?SERVICE=WMS&REQUEST=GetMap&LAYERS=x&map=/a.map"
LAYERS = [{"name": "Plan", "url": "https://b.org/{z}/{x}/{y}.png"}]
LONG = ("https://c.org/arcgis/rest/"
        "services/folder/plan/MapServer/3?f=json")
BUILT = f"https://d.org/{city}/wfs"
ADDED = "https://e.org/wms?key=" + key
URI = "type=xyz&url=https://f.org/%7Bz%7D/%7Bx%7D/%7By%7D.pbf&zmax=14"
SITE = "https://g.org/about.html"
'''
JSON = """{"wfs": {"title": "Forêts", "url": "https:\\/\\/h.org\\/wfs"},
"layers": [{"name": "l1", "url": "https://i.org/wms"},
{"name": "l2", "url": "https://i.org/wms"}]}"""
INI = "[general]\nid = osm\n[tms]\nurl = https://j.org/{z}/{x}/{y}.png?a=1&b=2\n"
QLR = (
    "<qlr><datasource>crs=EPSG:3857&amp;format=image/png&amp;layers=a&amp;"
    "url=https://k.org/wms?map%3Dx</datasource></qlr>"
)

# ############################################################################
# ########## Classes #############
# ################################


class TestPluginScanner(unittest.TestCase):
    """Test the search in throw-away plugins."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application."""
        super().setUpClass()
        start_app()

    def setUp(self) -> None:
        """Write a profile with two plugins, one of them being enabled."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = ScannedProfile("QGIS3", Path(folder.name) / "work")
        settings = self.profile.path / "QGIS" / "QGIS3.ini"
        settings.parent.mkdir(parents=True)
        settings.write_text("[PythonPlugins]\none=true\ntwo=false\n", encoding="utf-8")
        self.plugins = self.profile.path / "python" / "plugins"
        for path, content in {
            "one/metadata.txt": "[general]\nname=First\nversion=1.2\nabout=100%",
            "one/main.py": PYTHON,
            "one/data/layers.json": JSON,
            "one/tests/test_it.py": 'URL = "https://test.org/wms"',
            "two/metadata.txt": "[general]\nname=Second\nversion=3",
            "two/osm.ini": INI,
            "two/layer.qlr": QLR,
            "two/template.py": "{{ x }} = 'https://l.org/wcs'",
            "not_a_plugin/main.py": 'URL = "https://no.org/wms"',
        }.items():
            file = self.plugins / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")

    def test_scan(self) -> None:
        """Every kind of file is read, and nothing is run."""
        result = scan_plugins([self.profile])
        self.assertEqual((result.plugin_count, result.unread), (2, []))
        found = {
            source.url: (source.service, source.name, source.certain)
            for source in result.sources
        }
        wms, wfs, xyz = "WMS/WMTS", "WFS/OGC API Features", "XYZ"
        self.assertEqual(
            found,
            {
                "https://a.org/geo/wms?map=/a.map": (wms, "", True),
                "https://b.org/{z}/{x}/{y}.png": (xyz, "Plan", True),
                "https://c.org/arcgis/rest/services/folder/plan/MapServer": (
                    "ArcGIS REST",
                    "",
                    True,
                ),
                "https://d.org/{}/wfs": (wfs, "", False),
                "https://e.org/wms?key={}": (wms, "", False),
                "https://f.org/{z}/{x}/{y}.pbf": ("Vector tiles", "", True),
                "https://h.org/wfs": (wfs, "Forêts", True),
                # two names: they are the ones of the layers
                "https://i.org/wms": (wms, "", True),
                "https://j.org/{z}/{x}/{y}.png?a=1&b=2": (xyz, "", True),
                "https://k.org/wms?map=x": (wms, "", True),
                "https://l.org/wcs": ("WCS", "", True),
            },
        )
        source = next(
            s for s in result.sources if s.url == "https://b.org/{z}/{x}/{y}.png"
        )
        self.assertEqual((source.plugin_label, source.enabled), ("First 1.2", True))
        self.assertEqual((source.file, source.line), ("one/main.py", 5))
        self.assertFalse(result.sources[-1].enabled)

    def test_cache(self) -> None:
        """A plugin is only read again if one of its files changed."""
        first = scan_plugins([self.profile])
        with patch.object(plugin_scanner, "read_file") as read:
            self.assertEqual(scan_plugins([self.profile]).sources, first.sources)
        read.assert_not_called()
        (self.plugins / "two" / "osm.ini").write_text("", encoding="utf-8")
        self.assertEqual(
            len(scan_plugins([self.profile]).sources), len(first.sources) - 1
        )

    def test_cancel(self) -> None:
        """The search can be stopped, and what was not read is not remembered."""
        self.assertEqual(scan_plugins([self.profile], lambda: True).sources, [])
        self.assertEqual(len(scan_plugins([self.profile]).sources), 11)

    def test_identify(self) -> None:
        """Pages, identifiers and private servers are not mistaken for services."""
        for url in (
            "http://www.opengis.net/wms",
            "https://github.com/me/wms",
            "https://a.org/doc/wms.html",
            "https://a.org/news",
            "https://{host}/wms",
            "https://[a.org/wms",
        ):
            self.assertIsNone(identify(url), url)
        for url, service, certain in (
            ("http://localhost/wms", "WMS/WMTS", False),
            ("https://a.org/geoserver/ows", "WMS/WMTS", False),
            ("https://a.org/geoserver/ows?service=wfs", "WFS/OGC API Features", True),
            ("https://a.org/geonetwork/srv/fre/csw", "OGC CSW 2.0.2", True),
            ("https://{s}.a.org/{z}/{x}/{y}.png", "XYZ", False),
            ("https://a.org/{z}/{x}/{-y}.png", "XYZ", True),
            ("https://a.org/api/stac/v1", "STAC", True),
            ("https://a.org/3d/tileset.json", "3D scenes", True),
            ("https://a.org/FROST-Server/v1.1", "SensorThings", True),
        ):
            found = identify(url)
            self.assertIsNotNone(found, url)
            self.assertEqual((found[0], found[2]), (service, certain), url)
        self.assertEqual(
            identify("https://a.org/wmts?SERVICE=WMTS&REQUEST=GetTile&LAYER=x")[1],
            "https://a.org/wmts?SERVICE=WMTS&REQUEST=GetCapabilities",
        )

    def test_find_urls(self) -> None:
        """The punctuation around a URL is not part of it."""
        for text, expected in (
            ("See (https://a.org/wms), or", "https://a.org/wms"),
            ("load(https://a.org/{z}/{x}/{y});", "https://a.org/{z}/{x}/{y}"),
            ("url=https%3A%2F%2Fa.org%2Fwms&x=1", "https://a.org/wms"),
        ):
            self.assertEqual(list(find_urls(text)), [expected])


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
