#! python3  # noqa E265

"""Layers of a service, with a local server.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_layers
"""

# standard library
import json
import threading
import time
from base64 import b64encode
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

# PyQGIS
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtWidgets import QMessageBox, QTreeWidgetItem
from qgis.testing import start_app, unittest

# project
from WebSerMan.core.layer_uris import LayerSource, has_secrets
from WebSerMan.gui.dlg_layers import LayersDialog

# ############################################################################
# ########## Globals #############
# ################################

WMS, WFS, ARCGIS = "WMS/WMTS", "WFS/OGC API Features", "ArcGIS REST"

WMS_CAPABILITIES = """<?xml version="1.0"?>
<WMS_Capabilities version="1.3.0" xmlns="http://www.opengis.net/wms"
  xmlns:xlink="http://www.w3.org/1999/xlink">
 <Service><Name>WMS</Name><Title>Test</Title></Service>
 <Capability>
  <Request><GetCapabilities><Format>text/xml</Format></GetCapabilities>
   <GetMap><Format>image/jpeg</Format><Format>image/png</Format>
   <DCPType><HTTP><Get><OnlineResource xlink:href="{url}/wms?"/></Get></HTTP></DCPType>
   </GetMap></Request>
  <Layer><Title>Region</Title><CRS>EPSG:4326</CRS><CRS>EPSG:2154</CRS>
   <EX_GeographicBoundingBox><westBoundLongitude>0</westBoundLongitude>
    <eastBoundLongitude>5</eastBoundLongitude><southBoundLatitude>42</southBoundLatitude>
    <northBoundLatitude>45</northBoundLatitude></EX_GeographicBoundingBox>
   <Layer><Name>roads</Name><Title>Roads</Title><Abstract>Motorways</Abstract>
    <Style><Name>red</Name><Title>Red</Title></Style></Layer>
   <Layer><Name>towns</Name><Title>Towns</Title><CRS>EPSG:3857</CRS></Layer>
  </Layer>
 </Capability>
</WMS_Capabilities>"""

WMTS_CAPABILITIES = """<?xml version="1.0"?>
<Capabilities xmlns="http://www.opengis.net/wmts/1.0" version="1.0.0"
  xmlns:ows="http://www.opengis.net/ows/1.1" xmlns:xlink="http://www.w3.org/1999/xlink">
 <ows:OperationsMetadata><ows:Operation name="GetTile"><ows:DCP><ows:HTTP>
  <ows:Get xlink:href="{url}/wmts?"><ows:Constraint name="GetEncoding">
   <ows:AllowedValues><ows:Value>KVP</ows:Value></ows:AllowedValues></ows:Constraint>
  </ows:Get></ows:HTTP></ows:DCP></ows:Operation></ows:OperationsMetadata>
 <Contents>
  <Layer><ows:Title>Photos</ows:Title><ows:Identifier>PHOTOS</ows:Identifier>
   <ows:WGS84BoundingBox><ows:LowerCorner>0 42</ows:LowerCorner>
    <ows:UpperCorner>5 45</ows:UpperCorner></ows:WGS84BoundingBox>
   <Style isDefault="true"><ows:Identifier>normal</ows:Identifier></Style>
   <Format>image/jpeg</Format>
   <TileMatrixSetLink><TileMatrixSet>PM</TileMatrixSet></TileMatrixSetLink></Layer>
  <TileMatrixSet><ows:Identifier>PM</ows:Identifier>
   <ows:SupportedCRS>urn:ogc:def:crs:EPSG::3857</ows:SupportedCRS>
   <TileMatrix><ows:Identifier>0</ows:Identifier>
    <ScaleDenominator>559082264.0287178</ScaleDenominator>
    <TopLeftCorner>-20037508.3427892 20037508.3427892</TopLeftCorner>
    <TileWidth>256</TileWidth><TileHeight>256</TileHeight>
    <MatrixWidth>1</MatrixWidth><MatrixHeight>1</MatrixHeight></TileMatrix>
  </TileMatrixSet>
 </Contents></Capabilities>"""

WFS_CAPABILITIES = """<?xml version="1.0"?>
<WFS_Capabilities version="1.0.0" xmlns="http://www.opengis.net/wfs">
 <Service><Name>WFS</Name></Service>
 <Capability><Request><GetFeature><ResultFormat><GML2/></ResultFormat></GetFeature>
 </Request></Capability>
 <FeatureTypeList><Operations><Query/></Operations>
  <FeatureType><Name>towns</Name><Title>Towns</Title><SRS>EPSG:2154</SRS>
   <LatLongBoundingBox minx="0" miny="42" maxx="5" maxy="45"/></FeatureType>
 </FeatureTypeList></WFS_Capabilities>"""

WFS_SCHEMA = """<?xml version="1.0"?>
<schema xmlns="http://www.w3.org/2001/XMLSchema" xmlns:t="http://test"
  xmlns:gml="http://www.opengis.net/gml" targetNamespace="http://test">
 <element name="towns" type="t:townsType" substitutionGroup="gml:_Feature"/>
 <complexType name="townsType"><complexContent>
  <extension base="gml:AbstractFeatureType"><sequence>
   <element name="geom" type="gml:PointPropertyType"/>
   <element name="name" type="string"/></sequence></extension>
 </complexContent></complexType></schema>"""

ARCGIS_LAYER = {
    "id": 1,
    "name": "Roads",
    "type": "Feature Layer",
    "geometryType": "esriGeometryPoint",
    "capabilities": "Map,Query",
    "extent": {
        "xmin": 0,
        "ymin": 42,
        "xmax": 5,
        "ymax": 45,
        "spatialReference": {"wkid": 4326},
    },
    "objectIdField": "id",
    "fields": [{"name": "id", "type": "esriFieldTypeOID", "alias": "id"}],
}

# ############################################################################
# ########## Classes #############
# ################################


class Handler(BaseHTTPRequestHandler):
    """Fake services."""

    def find_reply(self) -> str | dict | None:
        """Content to send, None if the page does not exist."""
        url = self.server.url
        parts = urlsplit(self.path)
        parameters = {k.upper(): v[0] for k, v in parse_qs(parts.query).items()}
        rest = "/arcgis/rest/services"
        extent = {"spatial": {"bbox": [[0, 42, 5, 45]]}}
        lakes = {"id": "lakes", "title": "Lakes", "extent": extent}
        if parts.path == "/wfs":
            request = parameters.get("REQUEST")
            if request == "DescribeFeatureType":
                return WFS_SCHEMA
            if request == "GetFeature":
                return (
                    '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs" '
                    'xmlns:gml="http://www.opengis.net/gml"/>'
                )
            return WFS_CAPABILITIES
        return {
            "/wms": WMS_CAPABILITIES.format(url=url),
            "/wmts": WMTS_CAPABILITIES.format(url=url),
            "/refused": "<ServiceExceptionReport>No such map</ServiceExceptionReport>",
            "/api": {
                "links": [
                    {
                        "rel": "data",
                        "type": "application/json",
                        "href": f"{url}/api/collections",
                    },
                    {
                        "rel": "service-desc",
                        "type": "application/vnd.oai.openapi+json;version=3.0",
                        "href": f"{url}/api/openapi",
                    },
                ]
            },
            "/api/openapi": {"openapi": "3.0.0", "info": {}, "paths": {}},
            "/api/collections": {"collections": [lakes]},
            "/api/collections/lakes": lakes,
            "/api/collections/lakes/items": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "id": "1",
                        "properties": {"name": "Thau"},
                        "geometry": {"type": "Point", "coordinates": [3.6, 43.4]},
                    }
                ],
            },
            rest: {
                "folders": ["Empty"],
                "services": [{"name": "Roads", "type": "MapServer"}],
            },
            f"{rest}/Empty": {"folders": [], "services": []},
            f"{rest}/Roads/MapServer": {
                "capabilities": "Map,Query",
                "mapName": "Layers",
                "supportedImageFormatTypes": "PNG32,JPG",
                "layers": [
                    {"id": 1, "name": "Roads", "parentLayerId": -1},
                    {"id": 2, "name": "Paths", "parentLayerId": -1},
                ],
                "fullExtent": ARCGIS_LAYER["extent"],
                "spatialReference": {"wkid": 4326},
            },
            f"{rest}/Roads/MapServer/1": ARCGIS_LAYER,
            f"{rest}/Roads/MapServer/1/query": {
                "objectIdFieldName": "id",
                "objectIds": [],
                "features": [],
            },
        }.get(parts.path)

    def do_GET(self) -> None:  # noqa: N802
        """Reply to a request."""
        self.server.requests.append((self.path, self.headers))
        reply = self.find_reply()
        content = reply if isinstance(reply, str) else json.dumps(reply)
        kind = "text/xml" if isinstance(reply, str) else "application/json"
        self.send_response(404 if reply is None else 200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content.encode())))
        self.end_headers()
        self.wfile.write(content.encode())

    def log_message(self, *args) -> None:
        """Write nothing into the results of the tests."""


class TestLayers(unittest.TestCase):
    """Test the window with real requests, and open its layers."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application and a web server."""
        super().setUpClass()
        start_app()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.requests = []
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.server.url = cls.url
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        """Stop the web server."""
        cls.server.shutdown()
        cls.server.server_close()
        super().tearDownClass()

    def setUp(self) -> None:
        """Set the CRS of the project."""
        self.server.requests.clear()
        QgsProject.instance().setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
        self.addCleanup(QgsProject.instance().clear)

    def wait(self, dialog: LayersDialog) -> None:
        """Let Qt work until the end of the requests."""
        end = time.monotonic() + 20
        while dialog.pending and time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.005)
        self.assertEqual(dialog.pending, 0)

    def open(self, service: str, path: str, **options: Any) -> LayersDialog:
        """Open the window, and wait for the list."""
        dialog = LayersDialog(
            service, "Test", {"url": self.url + path, **options}, lambda url: url
        )
        self.addCleanup(dialog.deleteLater)
        self.wait(dialog)
        return dialog

    def item(self, dialog: LayersDialog, title: str) -> QTreeWidgetItem:
        """Find a line."""
        flags = Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
        (item,) = dialog.tree.findItems(title, flags)
        return item

    def check(self, dialog: LayersDialog, *titles: str) -> None:
        """Check layers."""
        for title in titles:
            self.item(dialog, title).setCheckState(0, Qt.CheckState.Checked)

    def assert_valid(self, source: LayerSource) -> None:
        """Open a layer with QGIS itself."""
        kind = QgsRasterLayer if source.layer_type == "raster" else QgsVectorLayer
        layer = kind(source.uri, source.name, source.provider)
        self.assertTrue(layer.isValid(), f"{source}: {layer.error().message()}")

    def test_wms(self) -> None:
        """Search, choices and layers of a WMS."""
        dialog = self.open(WMS, "/wms", username="me", password="pwd")
        self.assertFalse(dialog.btn_ok.isEnabled())
        self.assertEqual(
            self.item(dialog, "Region").data(0, Qt.ItemDataRole.CheckStateRole), None
        )
        dialog.txt_search.setText("motor")
        self.assertFalse(self.item(dialog, "Roads").isHidden())
        self.assertTrue(self.item(dialog, "Towns").isHidden())
        dialog.txt_search.setText("nothing")
        self.assertTrue(dialog.lbl_status.text())
        dialog.txt_search.clear()
        self.assertEqual(dialog.lbl_status.text(), "")

        self.check(dialog, "Towns")
        self.assertEqual(dialog.cbb_crs.count(), 4)
        self.assertEqual(dialog.cbb_crs.itemText(0), "Automatic (EPSG:2154)")
        self.check(dialog, "Roads")
        # only the ones of both layers
        self.assertEqual(
            [dialog.cbb_crs.itemData(i) for i in range(dialog.cbb_crs.count())],
            ["", "EPSG:2154", "EPSG:4326"],
        )
        dialog.cbb_format.setCurrentIndex(dialog.cbb_format.findData("image/jpeg"))

        question = "WebSerMan.gui.dlg_layers.QMessageBox.question"
        with patch(question, return_value=QMessageBox.StandardButton.No):
            dialog.accept()
        self.assertEqual(dialog.sources, [])
        with patch(question, return_value=QMessageBox.StandardButton.Yes):
            dialog.accept()
        roads, towns = dialog.sources
        self.assertEqual((roads.name, towns.name), ("Roads", "Towns"))
        parameters = parse_qs(roads.uri, keep_blank_values=True)
        for name, value in (
            ("crs", "EPSG:2154"),
            ("format", "image/jpeg"),
            ("layers", "roads"),
            ("styles", "red"),
            ("url", f"{self.url}/wms"),
            ("password", "pwd"),
        ):
            self.assertEqual(parameters[name], [value])
        self.assertEqual(parse_qs(towns.uri, keep_blank_values=True)["styles"], [""])
        self.assert_valid(roads)
        self.assert_valid(towns)
        expected = "Basic " + b64encode(b"me:pwd").decode()
        self.assertEqual(self.server.requests[0][1]["Authorization"], expected)

    def test_wmts(self) -> None:
        """The CRS of the project is not available."""
        dialog = self.open(WMS, "/wmts")
        self.check(dialog, "Photos")
        dialog.accept()
        (photos,) = dialog.sources
        parameters = parse_qs(photos.uri)
        self.assertEqual(parameters["tileMatrixSet"], ["PM"])
        self.assertEqual(parameters["crs"], ["EPSG:3857"])
        self.assert_valid(photos)

    def test_wfs(self) -> None:
        """Features of the extent, or all of them."""
        dialog = self.open(WFS, "/wfs", **{"http-header": {"referer": "https://a.org"}})
        self.assertEqual(self.server.requests[0][1]["Referer"], "https://a.org")
        self.check(dialog, "Towns")
        self.assertTrue(dialog.chk_extent.isChecked())
        dialog.accept()
        (towns,) = dialog.sources
        self.assertEqual(towns.provider, "WFS")
        for text in (
            "typename='towns'",
            "srsname='EPSG:2154'",
            "restrictToRequestBBOX='1'",
        ):
            self.assertIn(text, towns.uri)
        self.assert_valid(towns)
        dialog.chk_extent.setChecked(False)
        dialog.accept()
        self.assertNotIn("restrictToRequestBBOX", dialog.sources[0].uri)

    def test_ogc_api(self) -> None:
        """OGC API, found after the failure of the WFS request."""
        for version in ("", "auto", "OGC_API_FEATURES"):
            with self.subTest(version):
                dialog = self.open(WFS, "/api", version=version)
                self.check(dialog, "Lakes")
                self.assertFalse(dialog.cbb_crs.isEnabled())
                dialog.accept()
                (lakes,) = dialog.sources
                self.assertEqual(lakes.provider, "OAPIF")
                self.assert_valid(lakes)

    def test_arcgis(self) -> None:
        """Folders requested when they are opened, features or image."""
        dialog = self.open(ARCGIS, "/arcgis/rest/services")
        self.assertEqual(len(self.server.requests), 1)
        empty = self.item(dialog, "Empty")
        for _ in range(2):
            dialog.tree.expandItem(empty)
            self.wait(dialog)
            dialog.tree.collapseItem(empty)
        self.assertEqual(empty.childCount(), 1)
        dialog.tree.expandItem(self.item(dialog, "Roads (MapServer)"))
        self.wait(dialog)
        self.assertEqual(len(self.server.requests), 3)

        self.check(dialog, "Roads", "All the layers, in a single image")
        dialog.accept()
        whole, roads = dialog.sources
        self.assertEqual((whole.provider, whole.name), ("arcgismapserver", "Roads"))
        self.assertEqual(roads.provider, "arcgisfeatureserver")
        self.assert_valid(whole)
        self.assert_valid(roads)
        dialog.cbb_arcgis.setCurrentIndex(1)
        dialog.accept()
        roads = dialog.sources[1]
        self.assertEqual(roads.provider, "arcgismapserver")
        self.assert_valid(roads)

    def test_failures(self) -> None:
        """The window tells why there is no list."""
        dialog = self.open(WMS, "/missing", authcfg="abcdefg")
        self.assertIn("404", dialog.lbl_status.text())
        # authentication of another profile
        self.assertFalse(dialog.lbl_authentication.isHidden())
        dialog = self.open(WMS, "/refused")
        self.assertIn("No such map", dialog.lbl_status.text())
        self.assertTrue(dialog.lbl_authentication.isHidden())
        # the first failure, not the one of the second request
        dialog = self.open(WFS, "/refused")
        self.assertIn("No such map", dialog.lbl_status.text())

    def test_closed_window(self) -> None:
        """Nothing goes on once the window is closed."""
        options = {"url": f"{self.url}/wms"}
        dialog = LayersDialog(WMS, "Test", options, lambda url: url)
        self.addCleanup(dialog.deleteLater)
        dialog.reject()
        self.assertEqual(dialog.loader.running, {})
        QCoreApplication.processEvents()
        self.assertEqual(dialog.tree.topLevelItemCount(), 0)

    def test_has_secrets(self) -> None:
        """What is worth a confirmation."""
        url = "https://test.org/ows"
        for options, expected in (
            ({}, False),
            ({"username": "me"}, False),
            ({"authcfg": "abcdefg"}, False),
            ({"http-header": {"referer": "https://a.org"}}, False),
            ({"password": "pwd"}, True),
            ({"url": f"{url}?apikey=1"}, True),
            ({"http-header": {"X-Api": "1"}}, True),
        ):
            with self.subTest(options):
                self.assertEqual(has_secrets({"url": url} | options), expected)


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
