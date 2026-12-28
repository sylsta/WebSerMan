#! python3  # noqa E265

"""Reading of the QGIS projects, and comparison with the catalog.

The sources of the layers were written by QGIS 3.44 and 4.4, which give the same ones.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.unit.test_project_reader
"""

# standard library
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.sax.saxutils import escape

# project
from WebSerMan.core import project_reader
from WebSerMan.core.catalog import (
    CatalogEntry,
    Connection,
    PluginSource,
    Project,
    ProjectLayer,
    matches,
)
from WebSerMan.core.project_reader import CanceledError, read_project, read_source
from WebSerMan.core.project_usage import attach_projects, is_traceable

# ############################################################################
# ########## Globals #############
# ################################

PROFILE = Path("/p/default")
WMS = "WMS/WMTS"
WFS = "WFS/OGC API Features"
ARCGIS = "ArcGIS REST"

# ############################################################################
# ########## Functions ###########
# ################################


def project_xml(layers, title="", root="qgis") -> str:
    """Write a project as QGIS does, with only what matters here.

    :param layers: provider, type, name and source of the layers
    """
    items = "".join(
        f'<maplayer type="{layer_type}"><extent><xmin>1</xmin></extent>'
        f"<datasource>{escape(source)}</datasource><layername>{escape(name)}</layername>"
        f"<title>ignored</title><provider>{provider}</provider></maplayer>"
        for provider, layer_type, name, source in layers
    )
    return (
        "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n"
        f'<{root} version="3.44"><title>{escape(title)}</title>'
        f"<projectlayers>{items}</projectlayers></{root}>"
    )


def make_project(*layers, path="/data/plan.qgz") -> Project:
    """Create a project already read, from the types and URLs of its layers."""
    date = datetime(2026, 12, 28, tzinfo=timezone.utc)
    items = tuple(ProjectLayer(service, url, ("Layer",)) for service, url in layers)
    return Project(Path(path), "", items, 1, 1, date)


def make_entry(service, url) -> CatalogEntry:
    """Create a service with a connection."""
    connection = Connection("Name", url, "QGIS3/default", PROFILE)
    return CatalogEntry(service, url, [connection])


# ############################################################################
# ########## Classes #############
# ################################


class TestReadSource(unittest.TestCase):
    """Test the sources of the layers."""

    def test_types(self) -> None:
        """The type and the URL of the connection are found for each provider."""
        for provider, source, service, url in (
            (
                "wms",
                "crs=EPSG:3857&dpiMode=7&layers=a&styles&url=https://a.org/wms?map"
                "%3D/x.map%26apikey%3Dabc",
                WMS,
                "https://a.org/wms?map=/x.map&apikey=abc",
            ),
            (
                "wms",
                "layers=a&tileMatrixSet=PM&url=https://a.org/wmts?SERVICE%3DWMTS"
                "%26REQUEST%3DGetCapabilities",
                WMS,
                "https://a.org/wmts?SERVICE=WMTS&REQUEST=GetCapabilities",
            ),
            (
                "wms",
                "type=xyz&url=https://a.org/%7Bz%7D/%7Bx%7D/%7By%7D.png&zmax=19&zmin=0",
                "XYZ",
                "https://a.org/{z}/{x}/{y}.png",
            ),
            ("wcs", "identifier=c&url=https://a.org/wcs", "WCS", "https://a.org/wcs"),
            (
                "WFS",
                " pagingEnabled='default' srsname='EPSG:4326' typename='ns:t' "
                "url='https://a.org/wfs?a=1' version='auto'",
                WFS,
                "https://a.org/wfs?a=1",
            ),
            (
                "WFS",
                "http://a.org/wfs?map=x&SERVICE=WFS&REQUEST=GetFeature&TYPENAME=t",
                WFS,
                "http://a.org/wfs?map=x",
            ),
            (
                "OAPIF",
                " url='https://a.org/api' typename='roads'",
                WFS,
                "https://a.org/api",
            ),
            (
                "arcgismapserver",
                "crs='EPSG:3857' layer='0' url='https://a.org/rest/services/A/MapServer'",
                ARCGIS,
                "https://a.org/rest/services/A/MapServer",
            ),
            (
                "arcgisfeatureserver",
                "crs='EPSG:4326' url='https://a.org/rest/services/B/FeatureServer/0'",
                ARCGIS,
                "https://a.org/rest/services/B/FeatureServer",
            ),
            (
                "sensorthings",
                "entity='Location' geometryType='Point' url='https://a.org/v1.1'",
                "SensorThings",
                "https://a.org/v1.1",
            ),
            (
                "xyzvectortiles",
                "type=xyz&url=https://a.org/%7Bz%7D/%7Bx%7D/%7By%7D.pbf&zmax=14",
                "Vector tiles",
                "https://a.org/{z}/{x}/{y}.pbf",
            ),
            (
                "cesiumtiles",
                "url=https://a.org/tileset.json",
                "3D scenes",
                "https://a.org/tileset.json",
            ),
        ):
            with self.subTest(provider=provider, url=url):
                self.assertEqual(
                    read_source(provider, "raster", source)[:2], (service, url)
                )

    def test_not_a_service(self) -> None:
        """The local layers and the sources that are not valid are ignored."""
        for provider, source in (
            ("ogr", "./a.gpkg|layername=b"),
            ("postgres", "dbname='gis' host=a.org url='https://a.org'"),
            ("gdal", "/vsicurl/https://a.org/a.tif"),
            ("wms", "type=mbtiles&url=./a.mbtiles"),
            ("wms", ""),
            ("wms", "url=https://[a.org/wms"),
        ):
            with self.subTest(source=source):
                self.assertIsNone(read_source(provider, "raster", source))

    def test_options(self) -> None:
        """The options are the ones that a connection would have."""
        *_, options = read_source(
            "wms",
            "raster",
            "username=bob&password=p%26w&authcfg=abc1234&http-header:referer=http://r"
            "&url=http://a.org/wms&layers=b",
        )
        self.assertEqual(
            options,
            {
                "username": "bob",
                "password": "p&w",
                "authcfg": "abc1234",
                "http-header": {"referer": "http://r"},
            },
        )
        *_, options = read_source(
            "", "vector-tile", "type=arcgis&url=https://a.org/VectorTileServer&zmax=14"
        )
        self.assertEqual(options, {"zmax": "14", "service-type": "arcgis"})
        *_, options = read_source(
            "WFS", "vector", r" url='https://a.org/wfs' password='it\'s'"
        )
        self.assertEqual(options, {"password": "it's"})


class TestReadProject(unittest.TestCase):
    """Test the reading of the files."""

    def setUp(self) -> None:
        """Prepare a project with two layers of the same service."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.xml = project_xml(
            [
                ("wms", "raster", "Forêt", "layers=a&url=https://a.org/wms"),
                ("wms", "raster", "Route", "layers=b&url=https://a.org/wms"),
                ("ogr", "vector", "Local", "./a.gpkg"),
            ],
            "Été & hiver",
        )

    def write_qgz(self, content: str, name="plan.qgs") -> Path:
        """Write a compressed project."""
        path = self.folder / "plan.qgz"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("plan.qgd", b"\0")
            archive.writestr(name, content)
        return path

    def test_formats(self) -> None:
        """Both formats give the title and the services, with the names of the layers."""
        qgs = self.folder / "plan.QGS"
        qgs.write_text(self.xml, encoding="utf-8")
        # the pieces may cut a tag or a character
        with patch.object(project_reader, "CHUNK_SIZE", 7):
            for path in (qgs, self.write_qgz(self.xml)):
                with self.subTest(path=path.name):
                    title, layers = read_project(path)
                    self.assertEqual(title, "Été & hiver")
                    self.assertEqual(
                        layers,
                        (ProjectLayer(WMS, "https://a.org/wms", ("Forêt", "Route")),),
                    )

    def test_damaged(self) -> None:
        """A file that is not a complete project raises a single type of error."""
        paths = [
            self.folder / name for name in ("a.qgs", "b.qgz", "c.qgs", "d.qgs", "e.qgz")
        ]
        paths[0].write_text(self.xml[:200], encoding="utf-8")
        paths[1].write_bytes(b"not a zip file")
        paths[2].write_text(project_xml([], root="html"), encoding="utf-8")
        paths[3].write_bytes(b"")
        with zipfile.ZipFile(paths[4], "w") as archive:
            archive.writestr("readme.txt", "")
        for path in paths:
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                read_project(path)

    def test_limits(self) -> None:
        """A huge document is refused, and the user can stop the reading."""
        path = self.write_qgz(self.xml)
        with (
            patch.object(project_reader, "MAX_SIZE", 100),
            self.assertRaises(ValueError),
        ):
            read_project(path)
        with self.assertRaises(CanceledError):
            read_project(path, lambda: True)


class TestUsage(unittest.TestCase):
    """Test the comparison of the projects with the services."""

    def test_certain(self) -> None:
        """The parameters of the requests and the case of the server do not matter."""
        for service, url, layer_url in (
            (WMS, "https://a.org/wms?", "https://A.org/wms?SERVICE=WMS&VERSION=1.3.0"),
            ("XYZ", "https://a.org/%7Bz%7D/{x}/{y}", "https://a.org/{z}/{x}/{y}"),
            # connection to the whole server, or to a service
            (
                ARCGIS,
                "https://a.org/arcgis/rest/services",
                "https://a.org/arcgis/rest/services/Folder/B/FeatureServer",
            ),
            (
                ARCGIS,
                "https://a.org/rest/services/B/FeatureServer/",
                "https://a.org/rest/services/B/FeatureServer",
            ),
        ):
            with self.subTest(url=url):
                project = make_project((service, layer_url))
                entries = attach_projects([make_entry(service, url)], [project])
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0].projects, [project])
                self.assertEqual(entries[0].possible_projects, [])

    def test_possible(self) -> None:
        """Another key or another protocol is a doubt, never an absence."""
        for url, layer_url in (
            ("https://a.org/wms?key=1", "https://a.org/wms?key=2"),
            ("https://a.org/wms?map=x", "https://a.org/wms"),
            ("https://a.org/wms", "http://a.org/wms"),
            ("https://bob:pw@a.org/wms", "https://a.org/wms"),
        ):
            with self.subTest(url=url):
                project = make_project((WMS, layer_url))
                entries = attach_projects([make_entry(WMS, url)], [project])
                # the service of the project is in the catalog too
                self.assertEqual(len(entries), 2)
                known = next(item for item in entries if item.connections)
                self.assertEqual(known.projects, [])
                self.assertEqual(known.possible_projects, [project])
                other = next(item for item in entries if not item.connections)
                self.assertTrue(other.only_in_projects)
                self.assertEqual(other.projects, [project])
                self.assertFalse(other.to_check)

    def test_different(self) -> None:
        """Another type, server, port or path is another service."""
        entry = make_entry(WMS, "https://a.org/wms")
        project = make_project(
            (WFS, "https://a.org/wms"),
            (WMS, "https://b.org/wms"),
            (WMS, "https://a.org:8443/wms"),
            (WMS, "https://a.org/other/wms"),
        )
        attach_projects([entry], [project])
        self.assertEqual(entry.uses, [])

    def test_again(self) -> None:
        """A second call replaces the result of the first one."""
        entry = make_entry(WMS, "https://a.org/wms")
        project = make_project((WMS, "https://a.org/wms"), (WMS, "https://b.org/wms"))
        entries = attach_projects([entry], [project])
        self.assertEqual(len(entries), 2)
        self.assertEqual(attach_projects(entries, []), [entry])
        self.assertEqual(entry.uses, [])

    def test_same_service_in_two_projects(self) -> None:
        """A service that only the projects have is listed once."""
        projects = [
            make_project((ARCGIS, "https://a.org/rest/services/B/MapServer"), path=path)
            for path in ("/data/a.qgz", "/data/b.qgz")
        ]
        entries = attach_projects([], projects)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].projects, projects)
        self.assertEqual(entries[0].names, ["Layer"])
        self.assertTrue(matches(entries[0], "b.qgz", entries[0].url))

    def test_plugin(self) -> None:
        """A doubtful URL of a plugin becomes certain if a project uses it."""
        source = PluginSource(
            WMS,
            "",
            "https://a.org/ows",
            False,
            "P",
            "1",
            True,
            "p/a.py",
            1,
            "",
            PROFILE,
        )
        entry = CatalogEntry(WMS, "https://a.org/ows", sources=[source])
        self.assertTrue(entry.to_check)
        attach_projects([entry], [make_project((WMS, "https://a.org/ows"))])
        self.assertFalse(entry.to_check)

    def test_traceable(self) -> None:
        """The catalogs leave no trace in the projects."""
        self.assertTrue(is_traceable(WMS))
        for service in ("STAC", "OGC CSW 2.0.2", "OGC API - Records"):
            self.assertFalse(is_traceable(service))


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
