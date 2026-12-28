#! python3  # noqa E265

"""Export to the XML files of QGIS, imported again by QGIS itself.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_export_xml
"""

# standard library
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

# PyQGIS
from qgis.core import QgsSettings
from qgis.gui import QgsManageConnectionsDialog
from qgis.PyQt.QtCore import QSettings
from qgis.PyQt.QtWidgets import QDialogButtonBox, QListWidget
from qgis.testing import start_app, unittest

# project
from WebSerMan.core.catalog import build_catalog
from WebSerMan.core.connections import read_options
from WebSerMan.core.export_xml import XmlExport, to_qgis_xml
from WebSerMan.core.profile_scanner import WebService, scan_profile

# options of the connections, by folder of the settings
OWS = "connections/ows/items/{0}/connections/items/{1}/"
CONNECTIONS: dict[str, dict[str, str]] = {
    OWS.format("wms", "Géo & <co>"): {
        "url": "https://a.org/wms?x=1&apikey=SECRET",
        "ignore-get-map-uri": "true",
        "dpi-mode": "2",
        "http-header/referer": "https://me.org",
        "http-header/X-Custom": "SECRET",
    },
    OWS.format("wfs", "wfs"): {
        "url": "https://a.org/wfs",
        "username": "me",
        "password": "SECRET",
        "invert-axis-orientation": "true",
        "page-size": "50",
        "http-method": "1",
        "version": "2.0.0",
    },
    OWS.format("wcs", "wcs"): {
        "url": "https://a.org/wcs",
        "username": "me",
        "password": "SECRET",
    },
    "connections/xyz/items/tiles/": {"url": "https://a.org/{z}?a=1,2", "zmax": "19"},
    # same name, other service
    "connections/xyz/items/Tiles/": {"url": "https://b.org/{z}"},
    "connections/vector-tile/items/vt/": {
        "url": "https://a.org/{z}.pbf",
        "styleUrl": "https://a.org/style?key=SECRET",
        "authcfg": "abc1234",
    },
    "connections/arcgisfeatureserver/items/arcgis/": {
        "url": "https://a.org/arcgis/rest/services",
        "username": "me",
        "password": "SECRET",
    },
    "connections/stac/items/stac/": {"url": "https://a.org/stac"},
    "connections/sensorthings/items/sensors/": {"url": "https://a.org/v1.1"},
    "connections/tiled-scene/items/scene/": {
        "url": "https://a.org/tileset.json",
        "provider": "cesiumtiles",
    },
    "MetaSearch/cat/": {
        "url": "https://a.org/records",
        "catalog-type": "OGC API - Records",
        "username": "me",
    },
}

# ############################################################################
# ########## Classes #############
# ################################


class TestExportXml(unittest.TestCase):
    """Test the export of a throw-away profile."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application, with its own temporary profile."""
        super().setUpClass()
        start_app()

    def setUp(self) -> None:
        """Write a profile, and empty the active one."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.profile = self.root / "QGIS3" / "profiles" / "work"
        settings = QSettings(
            str(self.profile / "QGIS" / "QGIS3.ini"), QSettings.Format.IniFormat
        )
        if hasattr(settings, "setIniCodec"):
            settings.setIniCodec("UTF-8")
        for connection, options in CONNECTIONS.items():
            for option, value in options.items():
                settings.setValue(connection + option, value)
        settings.sync()
        self.clear_active()
        self.addCleanup(self.clear_active)

    @staticmethod
    def clear_active() -> None:
        """Remove the connections of the active profile, which is a temporary one."""
        settings = QgsSettings()
        settings.remove("connections")
        settings.sync()

    def export(self, keep_secrets: bool) -> XmlExport:
        """Export all the services of the profile."""
        catalog = build_catalog([scan_profile("QGIS3", self.profile)])
        return to_qgis_xml(catalog, keep_secrets)

    def import_file(self, name: str, content: str) -> int:
        """Import a file in the active profile, as a user does."""
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        dialog_class = QgsManageConnectionsDialog
        kind = {
            "wms.xml": dialog_class.Type.WMS,
            "wfs.xml": dialog_class.Type.WFS,
            "wcs.xml": dialog_class.Type.WCS,
            "xyz.xml": dialog_class.Type.XyzTiles,
            "vector-tile.xml": dialog_class.Type.VectorTile,
            "arcgisfeatureserver.xml": dialog_class.Type.ArcgisFeatureServer,
            "stac.xml": dialog_class.Type.STAC,
            "sensorthings.xml": dialog_class.Type.SensorThings,
            "tiled-scene.xml": dialog_class.Type.TiledScene,
        }[name]
        dialog = dialog_class(None, dialog_class.Mode.Import, kind, str(path))
        self.addCleanup(dialog.deleteLater)
        names = dialog.findChild(QListWidget)
        # the dialog empties its list once the connections are imported
        count = names.count()
        names.selectAll()
        buttons = dialog.findChild(QDialogButtonBox)
        buttons.button(QDialogButtonBox.StandardButton.Ok).click()
        return count

    def options(self, service: str, name: str, url: str) -> dict:
        """Options of a connection of the active profile."""
        settings = QgsSettings()
        settings.sync()
        options = read_options(
            Path(settings.fileName()), WebService(service, name, url)
        )
        self.assertIsNotNone(options, f"{name} not imported")
        return options

    def test_import(self) -> None:
        """QGIS imports every file, with the options."""
        result = self.export(keep_secrets=True)
        self.assertEqual(result.without_authentication, ["vt"])
        # user names that QGIS does not import
        self.assertEqual(sorted(result.without_secrets), ["cat", "wcs"])
        self.assertEqual(len(result.files), 10)
        self.assertNotIn("abc1234", "".join(result.files.values()))
        for name, content in result.files.items():
            if name != "metasearch.xml":
                expected = 2 if name == "xyz.xml" else 1
                self.assertEqual(self.import_file(name, content), expected, name)

        options = self.options(
            "WMS/WMTS", "Géo & <co>", "https://a.org/wms?x=1&apikey=SECRET"
        )
        self.assertEqual(str(options["ignore-get-map-uri"]).lower(), "true")
        self.assertEqual(str(options["ignore-axis-orientation"]).lower(), "false")
        self.assertEqual(int(options["dpi-mode"]), 2)
        self.assertEqual(options["http-header"]["X-Custom"], "SECRET")
        self.assertEqual(options["http-header"]["referer"], "https://me.org")

        options = self.options("WFS/OGC API Features", "wfs", "https://a.org/wfs")
        self.assertEqual(options["password"], "SECRET")
        self.assertEqual(str(options["invert-axis-orientation"]).lower(), "true")
        self.assertEqual(str(options["ignore-axis-orientation"]).lower(), "false")
        self.assertEqual(options["page-size"], "50")
        self.assertEqual(options["http-method"], "Post")
        self.assertEqual(options["version"], "2.0.0")

        xyz = self.options("XYZ", "tiles", "https://a.org/{z}?a=1,2")
        self.assertEqual((int(xyz["zmin"]), int(xyz["zmax"])), (-1, 19))
        self.options("XYZ", "Tiles (2)", "https://b.org/{z}")
        options = self.options("Vector tiles", "vt", "https://a.org/{z}.pbf")
        self.assertEqual(options["styleUrl"], "https://a.org/style?key=SECRET")
        options = self.options("WCS", "wcs", "https://a.org/wcs")
        # if this fails, QGIS is fixed: see XmlFormat.credentials_lost
        self.assertNotIn("password", options)
        self.options("ArcGIS REST", "arcgis", "https://a.org/arcgis/rest/services")
        self.options("STAC", "stac", "https://a.org/stac")
        self.options("SensorThings", "sensors", "https://a.org/v1.1")
        options = self.options("3D scenes", "scene", "https://a.org/tileset.json")
        self.assertEqual(options["provider"], "cesiumtiles")

    def test_secrets(self) -> None:
        """Without secrets, the files contain neither them nor asterisks."""
        result = self.export(keep_secrets=False)
        content = "".join(result.files.values())
        self.assertNotIn("SECRET", content)
        self.assertNotIn("***", content)
        self.assertEqual(
            sorted(result.without_secrets),
            ["Géo & <co>", "arcgis", "cat", "vt", "wcs", "wfs"],
        )
        wms = ET.fromstring(result.files["wms.xml"])[0]
        self.assertEqual(wms.get("url"), "https://a.org/wms?x=1&apikey=")
        self.assertEqual(wms.get("referer"), "https://me.org")
        self.assertEqual(self.import_file("wms.xml", result.files["wms.xml"]), 1)

    def test_catalog(self) -> None:
        """MetaSearch reads the type of the catalog in its own attribute."""
        root = ET.fromstring(self.export(keep_secrets=True).files["metasearch.xml"])
        self.assertEqual(root.tag, "qgsCSWConnections")
        self.assertEqual(root[0].get("catalog-type"), "OGC API - Records")


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
