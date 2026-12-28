#! python3  # noqa E265

"""Scan of the QGIS profiles.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_profile_scanner
"""

# standard library
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# PyQGIS
from qgis.core import QgsSettings, QgsSettingsTree
from qgis.PyQt.QtCore import QSettings
from qgis.testing import start_app, unittest

# project
from WebSerMan.core.profile_scanner import (
    ScannedProfile,
    WebService,
    list_data_folders,
    read_services,
    scan_profiles,
)

# ############################################################################
# ########## Classes #############
# ################################


class TestProfileScanner(unittest.TestCase):
    """Test the search for web services, in temporary profiles."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application, with its own temporary profile."""
        super().setUpClass()
        start_app()

    def setUp(self) -> None:
        """Create an empty folder for the profiles."""
        temp_dir = TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name)

    def write_ini(self, relative_path: str, content: str) -> Path:
        """Write a settings file, as raw text, in the temporary folder."""
        path = self.root / relative_path
        path.parent.mkdir(parents=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_service_types(self) -> None:
        """All the types of web services are found, other settings are ignored."""
        path = self.root / "QGIS3.ini"
        settings = QSettings(str(path), QSettings.Format.IniFormat)
        ows = "connections/ows/items"
        for key, value in {
            f"{ows}/wms/connections/items/Géo & co/url": "https://a.org/wms?x=1,2&y=é",
            f"{ows}/wms/connections/items/Géo & co/username": "me",
            f"{ows}/wfs/connections/items/a\\b [c]/url": "https://b.org/wfs",
            f"{ows}/wcs/connections/items/cov/url": "https://c.org/wcs",
            f"{ows}/wcs/connections/items/empty/url": "",
            "connections/sensorthings/items/sta/url": "https://d.org/v1.1",
            "MetaSearch/cat/url": "https://e.org/csw",
            "MetaSearch/rec/url": "https://f.org/records",
            "MetaSearch/rec/catalog-type": "OGC API - Records",
            "MetaSearch/timeout": 10,
            "connections/xyz/items/osm/url": "https://tile.org/{z}/{x}/{y}.png",
            "qgis/connections-xyz/osm/url": "https://tile.org/{z}/{x}/{y}.png",
            "connections/vector-tile/items/vt/url": "https://v.org/{z}/{x}/{y}.pbf",
            "connections/arcgisfeatureserver/items/esri/url": "https://g.org/rest",
            "connections/stac/items/cat/url": "https://s.org/stac",
            "connections/tiled-scene/items/city/url": "https://t.org/tileset.json",
            "connections/tiled-scene/items/city/provider": "cesiumtiles",
            "connections/cloud/items/bucket/path": "data",
        }.items():
            settings.setValue(key, value)
        settings.sync()

        self.assertEqual(
            list(read_services(path)),
            [
                WebService("3D scenes", "city", "https://t.org/tileset.json"),
                WebService("ArcGIS REST", "esri", "https://g.org/rest"),
                WebService("OGC API - Records", "rec", "https://f.org/records"),
                WebService("OGC CSW 2.0.2", "cat", "https://e.org/csw"),
                WebService("STAC", "cat", "https://s.org/stac"),
                WebService("SensorThings", "sta", "https://d.org/v1.1"),
                WebService("Vector tiles", "vt", "https://v.org/{z}/{x}/{y}.pbf"),
                WebService("WCS", "cov", "https://c.org/wcs"),
                WebService("WFS/OGC API Features", "a\\b [c]", "https://b.org/wfs"),
                WebService("WMS/WMTS", "Géo & co", "https://a.org/wms?x=1,2&y=é"),
                WebService("XYZ", "osm", "https://tile.org/{z}/{x}/{y}.png"),
            ],
        )

    def test_raw_files(self) -> None:
        """Files of old QGIS versions, of Qt6 (raw UTF-8) and written by hand."""
        path = self.write_ini(
            "raw/QGIS3.ini",
            "[qgis]\n"
            "connections-wms\\old%20one\\url=https://a.org/wms\n"
            "connections-arcgisfeatureserver\\old\\url=https://g.org/rest\n"
            "connections-vector-tile\\old\\url=https://v.org\n"
            "connections-xyz\\old\\url=https://tile.org\n"
            "[connections]\n"
            "ows\\items\\wms\\connections\\items\\old%20one\\url=https://a.org/wms\n"
            "ows\\items\\wfs\\connections\\items\\utf8\\url=https://b.org/é\n"
            "ows\\items\\wfs\\connections\\items\\z\\url=https://b.org/?l=a,b\n",
        )
        self.assertEqual(
            list(read_services(path)),
            [
                WebService("ArcGIS REST", "old", "https://g.org/rest"),
                WebService("Vector tiles", "old", "https://v.org"),
                WebService("WFS/OGC API Features", "utf8", "https://b.org/é"),
                WebService("WFS/OGC API Features", "z", "https://b.org/?l=a,b"),
                WebService("WMS/WMTS", "old one", "https://a.org/wms"),
                WebService("XYZ", "old", "https://tile.org"),
            ],
        )

    def test_scan_profiles(self) -> None:
        """Both QGIS versions and both settings folders are scanned, and unchanged."""
        content = (
            "[connections]\n"
            "ows\\items\\wms\\connections\\items\\one\\url=https://a.org/wms\n"
        )
        files = [
            self.write_ini("QGIS3/profiles/default/QGIS/QGIS3.ini", content),
            self.write_ini("QGIS4/profiles/mac/qgis.org/QGIS4.ini", content),
            # copied from Windows or Linux to macOS: the service is listed once
            self.write_ini("QGIS4/profiles/mac/QGIS/QGIS4.ini", content),
        ]
        (self.root / "QGIS3/profiles/profiles.ini").touch()
        (self.root / "QGIS4/profiles/empty").mkdir()

        profiles = scan_profiles(
            roots=[(app, self.root / app / "profiles") for app in ("QGIS3", "QGIS4")]
        ).profiles
        self.assertEqual(
            [(p.application, p.name, len(p.services)) for p in profiles],
            [("QGIS3", "default", 1), ("QGIS4", "empty", 0), ("QGIS4", "mac", 1)],
        )
        for file in files:
            self.assertEqual(file.read_text(encoding="utf-8"), content)

    def test_invalid_file(self) -> None:
        """An unreadable file is reported and does not stop the scan."""
        self.write_ini("profiles/bad/QGIS/QGIS3.ini", "not an ini file\n")
        (profile,) = scan_profiles(roots=[("QGIS3", self.root / "profiles")]).profiles
        self.assertEqual(len(profile.unreadable_files), 1)
        self.assertEqual(profile.services, [])

    def test_other_users(self) -> None:
        """The other accounts are listed only on demand."""
        for user in ("alice", "bob", "Public"):
            (self.root / user).mkdir()
        module = "WebSerMan.core.profile_scanner"
        with (
            patch(f"{module}.Path.home", return_value=self.root / "bob"),
            patch(f"{module}.QStandardPaths.standardLocations") as locations,
        ):
            locations.return_value = [str(self.root / "bob/data/QGIS/QGIS3")]
            self.assertEqual(list_data_folders(), [self.root / "bob/data/QGIS"])
            self.assertEqual(
                list_data_folders(other_users=True),
                [self.root / "bob/data/QGIS", self.root / "alice/data/QGIS"],
            )

    def test_label(self) -> None:
        """The user is displayed only for the other accounts."""
        data = Path("data/QGIS/QGIS3/profiles/default")
        for home, path, label in (
            ("/home/bob", Path("/home/bob") / data, "QGIS3/default"),
            ("/home/bob", Path("/home/alice") / data, "QGIS3/default (alice)"),
            ("/home/bob", Path("/srv") / data, "QGIS3/default"),
            ("/root", Path("/srv") / data, "QGIS3/default"),
        ):
            with patch(
                "WebSerMan.core.profile_scanner.Path.home", return_value=Path(home)
            ):
                self.assertEqual(ScannedProfile("QGIS3", path).label, label)

    def test_denied_folder(self) -> None:
        """A folder without read access is reported and does not stop the scan."""
        with patch.object(Path, "iterdir", side_effect=PermissionError):
            result = scan_profiles(roots=[("QGIS3", self.root)])
        self.assertEqual(result.denied_paths, [self.root])
        self.assertEqual(result.profiles, [])

    def test_keys_used_by_qgis(self) -> None:
        """Connections saved by the running QGIS version itself are found."""
        connections = QgsSettingsTree.node("connections")
        ows = connections.childNode("ows").childNode("connections")
        for service in ("wms", "wfs", "wcs"):
            ows.childSetting("url").setValue("https://a.org", [service, "test"])
        for service in (
            "sensorthings",
            "xyz",
            "vector-tile",
            "arcgisfeatureserver",
            "stac",
            "tiled-scene",
        ):
            connections.childNode(service).childSetting("url").setValue(
                "https://a.org", "test"
            )
        QgsSettings().sync()

        services = read_services(Path(QgsSettings().fileName()))
        self.assertEqual(
            [service.service for service in services if service.name == "test"],
            [
                "3D scenes",
                "ArcGIS REST",
                "STAC",
                "SensorThings",
                "Vector tiles",
                "WCS",
                "WFS/OGC API Features",
                "WMS/WMTS",
                "XYZ",
            ],
        )


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
