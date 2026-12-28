#! python3  # noqa E265

"""Reading of the lists of layers.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.unit.test_service_layers
"""

# standard library
import json
import unittest

# project
from WebSerMan.core import service_layers as sl
from WebSerMan.core.service_layers import (
    Content,
    Folder,
    LayersError,
    Request,
    first_requests,
    read_content,
)

# ############################################################################
# ########## Globals #############
# ################################

WMS_130 = b"""<?xml version="1.0"?>
<WMS_Capabilities version="1.3.0" xmlns="http://www.opengis.net/wms">
 <Capability>
  <Request><GetMap>
   <Format>image/jpeg</Format><Format>image/png</Format>
   <Format>image/svg+xml</Format><Format>application/pdf</Format>
  </GetMap></Request>
  <Layer>
   <Title>Region</Title>
   <CRS>EPSG:4326</CRS>
   <Layer>
    <Name>roads</Name><Title>Roads
      of the region</Title><Abstract>All</Abstract>
    <CRS>EPSG:2154</CRS>
    <Style><Name>red</Name></Style><Style><Name>blue</Name></Style>
    <Layer><Name>motorways</Name><Style><Name>green</Name></Style></Layer>
   </Layer>
   <Layer>
    <Name>rain</Name><Title>Rain</Title>
    <Dimension name="time" units="ISO8601">2020-01-01/2020-02-01/P1D</Dimension>
    <Dimension name="elevation">0,10</Dimension>
   </Layer>
  </Layer>
 </Capability>
</WMS_Capabilities>"""

WMS_111 = b"""<WMT_MS_Capabilities version="1.1.1"><Capability>
 <Layer><Name>all</Name><Title>All</Title><SRS>EPSG:4326 epsg:27572</SRS>
  <Dimension name="time" units="ISO8601"/>
  <Extent name="time">2020, 2021</Extent>
 </Layer></Capability></WMT_MS_Capabilities>"""

WMTS = b"""<Capabilities xmlns="http://www.opengis.net/wmts/1.0"
  xmlns:ows="http://www.opengis.net/ows/1.1">
 <Contents>
  <Layer>
   <ows:Title>Photos</ows:Title><ows:Identifier>PHOTOS</ows:Identifier>
   <Style><ows:Identifier>grey</ows:Identifier></Style>
   <Style isDefault="true"><ows:Identifier>normal</ows:Identifier></Style>
   <Format>image/jpeg</Format>
   <Dimension><ows:Identifier>Time</ows:Identifier><Default>2020</Default>
    <Value>2020</Value><Value>2021</Value></Dimension>
   <Dimension><ows:Identifier>level</ows:Identifier><Default>5</Default>
    <Value>1</Value><Value>5</Value></Dimension>
   <TileMatrixSetLink><TileMatrixSet>PM</TileMatrixSet></TileMatrixSetLink>
   <TileMatrixSetLink><TileMatrixSet>PM_0_19</TileMatrixSet></TileMatrixSetLink>
   <TileMatrixSetLink><TileMatrixSet>LAMB93</TileMatrixSet></TileMatrixSetLink>
  </Layer>
  <Layer>
   <ows:Identifier>VECTOR</ows:Identifier>
   <Format>application/x-protobuf</Format>
   <TileMatrixSetLink><TileMatrixSet>PM</TileMatrixSet></TileMatrixSetLink>
  </Layer>
  <TileMatrixSet><ows:Identifier>PM</ows:Identifier>
   <ows:SupportedCRS>urn:ogc:def:crs:EPSG::3857</ows:SupportedCRS></TileMatrixSet>
  <TileMatrixSet><ows:Identifier>PM_0_19</ows:Identifier>
   <ows:SupportedCRS>EPSG:3857</ows:SupportedCRS></TileMatrixSet>
  <TileMatrixSet><ows:Identifier>LAMB93</ows:Identifier>
   <ows:SupportedCRS>EPSG:2154</ows:SupportedCRS></TileMatrixSet>
 </Contents></Capabilities>"""

WFS = b"""<wfs:WFS_Capabilities version="2.0.0" xmlns:wfs="http://www.opengis.net/wfs/2.0">
 <wfs:FeatureTypeList>
  <wfs:FeatureType xmlns:ad="http://ad"><wfs:Name>ad:commune</wfs:Name>
   <wfs:Title>Communes</wfs:Title>
   <wfs:OtherCRS>urn:ogc:def:crs:EPSG::3857</wfs:OtherCRS>
   <wfs:DefaultCRS>urn:ogc:def:crs:EPSG::2154</wfs:DefaultCRS>
  </wfs:FeatureType>
  <wfs:FeatureType><wfs:Name>old</wfs:Name>
   <wfs:DefaultSRS>http://www.opengis.net/gml/srs/epsg.xml#27572</wfs:DefaultSRS>
  </wfs:FeatureType>
 </wfs:FeatureTypeList></wfs:WFS_Capabilities>"""

# ############################################################################
# ########## Classes #############
# ################################


class TestServiceLayers(unittest.TestCase):
    """Test the requests and the interpretation of the replies."""

    def read(
        self, content: object, kind: str = sl.CAPABILITIES, url: str = ""
    ) -> Content:
        """Read a reply."""
        if not isinstance(content, bytes):
            content = json.dumps(content).encode()
        return read_content(Request(url, kind), content)

    def test_requests(self) -> None:
        """First requests, according to the type of service."""
        url = "https://test.org/ows?map=a"
        wfs = first_requests("WFS/OGC API Features", url)
        self.assertEqual([item.kind for item in wfs], ["capabilities", "landing_page"])
        self.assertIn("SERVICE=WFS", wfs[0].url)
        self.assertEqual(wfs[1].url, url)
        api = first_requests("WFS/OGC API Features", url, "OGC_API_FEATURES")
        self.assertEqual(api, [Request(url, "landing_page")])
        arcgis = first_requests("ArcGIS REST", "https://test.org/rest?f=html&token=1")
        self.assertEqual(arcgis[0].url, "https://test.org/rest?token=1&f=json")
        self.assertIn("SERVICE=WMS", first_requests("WMS/WMTS", url)[0].url)

    def test_crs_code(self) -> None:
        """The forms used by the servers."""
        for text in (
            "EPSG:2154",
            "epsg:2154",
            "urn:ogc:def:crs:EPSG::2154",
            "urn:ogc:def:crs:EPSG:6.9:2154",
            "urn:x-ogc:def:crs:EPSG:2154",
            "http://www.opengis.net/def/crs/EPSG/0/2154",
            "http://www.opengis.net/gml/srs/epsg.xml#2154",
        ):
            with self.subTest(text):
                self.assertEqual(sl.crs_code(text), "EPSG:2154")
        for text in ("CRS:84", "urn:ogc:def:crs:OGC:1.3:CRS84"):
            self.assertEqual(sl.crs_code(text), "OGC:CRS84")
        self.assertEqual(sl.crs_code("IGNF:LAMB93"), "IGNF:LAMB93")

    def test_wms(self) -> None:
        """Groups, inherited CRS and styles, dimensions."""
        roads, motorways, rain = self.read(WMS_130).layers
        self.assertEqual((roads.name, roads.title), ("roads", "Roads of the region"))
        self.assertEqual(roads.formats, ("image/jpeg", "image/png"))
        self.assertEqual(roads.parents, ("Region",))
        self.assertEqual(list(roads.crs), ["EPSG:4326", "EPSG:2154"])
        self.assertEqual(roads.style, "red")
        self.assertEqual(motorways.title, "motorways")
        self.assertEqual(motorways.parents, ("Region", "Roads of the region"))
        self.assertEqual(motorways.style, "red")
        self.assertEqual(list(motorways.crs), ["EPSG:4326", "EPSG:2154"])
        self.assertEqual(
            rain.times, {"timeDimensionExtent": "2020-01-01/2020-02-01/P1D"}
        )

        (layer,) = self.read(WMS_111).layers
        self.assertEqual(layer.times, {"timeDimensionExtent": "2020,2021"})
        # sent back to the server as it wrote it
        self.assertEqual(layer.crs["EPSG:27572"], "epsg:27572")

    def test_wmts(self) -> None:
        """Matrix sets, default style, layers that are not images."""
        (layer,) = self.read(WMTS).layers
        self.assertEqual(
            (layer.kind, layer.name, layer.title), ("wmts", "PHOTOS", "Photos")
        )
        self.assertEqual(layer.matrix_sets, {"EPSG:3857": "PM", "EPSG:2154": "LAMB93"})
        self.assertEqual(layer.style, "normal")
        # the dates are displayed by QGIS itself
        self.assertEqual(layer.dimensions, "level=5")

    def test_wfs(self) -> None:
        """The default CRS comes first, whatever its place."""
        communes, old = self.read(WFS).layers
        self.assertEqual((communes.name, communes.title), ("ad:commune", "Communes"))
        self.assertEqual(list(communes.crs), ["EPSG:2154", "EPSG:3857"])
        self.assertEqual((old.title, list(old.crs)), ("old", ["EPSG:27572"]))

    def test_choices(self) -> None:
        """CRS and format chosen by the plugin."""
        roads = self.read(WMS_130).layers[0]
        self.assertEqual(sl.choose_crs(roads, "", "EPSG:2154"), "EPSG:2154")
        self.assertEqual(sl.choose_crs(roads, "EPSG:4326", "EPSG:2154"), "EPSG:4326")
        self.assertEqual(sl.choose_crs(roads, "", "EPSG:32631"), "EPSG:4326")
        self.assertEqual(sl.choose_format(roads, ""), "image/png")
        self.assertEqual(sl.choose_format(roads, "image/jpeg"), "image/jpeg")
        self.assertEqual(sl.choose_format(roads, "image/gif"), "image/png")
        # the data of a WFS are rather requested in their own CRS
        communes = self.read(WFS).layers[0]
        self.assertEqual(sl.choose_crs(communes, "", "EPSG:32631"), "EPSG:2154")

    def test_ogc_api(self) -> None:
        """Landing page, then pages of the list. The key is kept on the same server."""
        url = "https://test.org/api/?key=1"
        links = [
            {"rel": "data", "type": "text/html", "href": "/api/collections?f=html"},
            {"rel": "data", "type": "application/json", "href": "collections?f=json"},
        ]
        content = self.read({"links": links}, sl.LANDING_PAGE, url)
        request = content.following
        self.assertEqual(
            request, Request("https://test.org/api/collections?key=1", "collections")
        )
        page = {
            "collections": [
                {"id": "lakes", "title": "Lakes", "description": "All of them"},
                {"id": "rivers", "itemType": "feature"},
                {"id": "stations", "itemType": "record"},
                "?",
            ],
            "links": [{"rel": "next", "href": "https://test.org/api/collections?p=2"}],
        }
        content = self.read(page, sl.COLLECTIONS, request.url)
        self.assertEqual(
            [(item.name, item.title) for item in content.layers],
            [("lakes", "Lakes"), ("rivers", "rivers")],
        )
        self.assertEqual(
            content.following.url, "https://test.org/api/collections?p=2&key=1"
        )
        page["links"][0]["href"] = "https://other.org/collections?p=2"
        content = self.read(page, sl.COLLECTIONS, request.url)
        self.assertEqual(content.following.url, "https://other.org/collections?p=2")

    def test_arcgis_folders(self) -> None:
        """Names relative to the root of the services."""
        content = self.read(
            {
                "folders": ["Transport"],
                "services": [
                    {"name": "Transport/Roads", "type": "MapServer"},
                    {"name": "Transport/Town", "type": "SceneServer"},
                ],
            },
            sl.ARCGIS,
            "https://test.org/arcgis/rest/services/Transport?token=1&f=json",
        )
        root = "https://test.org/arcgis/rest/services"
        self.assertEqual(
            content.folders,
            [
                Folder("Transport", f"{root}/Transport?token=1&f=json"),
                Folder(
                    "Roads (MapServer)",
                    f"{root}/Transport/Roads/MapServer?token=1&f=json",
                ),
            ],
        )

    def test_arcgis_layers(self) -> None:
        """Features, images, groups and tables."""
        url = "https://test.org/arcgis/rest/services/Roads/MapServer"
        data = {
            "capabilities": "Map,Query,Data",
            "supportedImageFormatTypes": "PNG32,JPG,PDF",
            "layers": [
                {"id": 0, "name": "Network", "parentLayerId": -1, "subLayerIds": [1]},
                {"id": 1, "name": "Roads", "parentLayerId": 0, "subLayerIds": None},
            ],
            "tables": [{"id": 2, "name": "Works"}],
        }
        whole, roads, works = self.read(data, sl.ARCGIS, f"{url}?token=1&f=json").layers
        self.assertEqual((whole.name, whole.title), ("", "Roads"))
        self.assertEqual((whole.features, whole.image), (False, True))
        self.assertEqual((roads.name, roads.parents), ("1", ("Network",)))
        self.assertEqual(roads.formats, ("PNG32", "JPG"))
        self.assertEqual((roads.features, roads.image), (True, True))
        self.assertEqual((works.features, works.image), (True, False))
        self.assertEqual(roads.url, f"{url}?token=1")

        # connection to a single layer
        layer = {"id": 1, "name": "Roads", "capabilities": "Map,Query", "type": "x"}
        (roads,) = self.read(layer, sl.ARCGIS, f"{url}/1?f=json").layers
        self.assertEqual((roads.name, roads.title, roads.url), ("1", "Roads", url))

        image = url.replace("MapServer", "ImageServer")
        (photo,) = self.read({"name": "Photo"}, sl.ARCGIS, f"{image}?f=json").layers
        self.assertEqual((photo.kind, photo.url), (sl.ARCGIS_IMAGE_SERVICE, image))

    def test_errors(self) -> None:
        """Explanation of the server, or unexpected replies."""
        with self.assertRaisesRegex(LayersError, "^Unknown map$"):
            self.read(
                b"<ServiceExceptionReport><ServiceException> Unknown\n map "
                b"</ServiceException></ServiceExceptionReport>"
            )
        with self.assertRaisesRegex(LayersError, "^Token Required$"):
            self.read({"error": {"code": 499, "message": "Token Required"}}, sl.ARCGIS)
        for kind in (sl.CAPABILITIES, sl.LANDING_PAGE, sl.COLLECTIONS, sl.ARCGIS):
            for content in (
                b"",
                b"<html><br></html>",
                b"<html/>",
                b"[]",
                b"{}",
                b"\xff",
            ):
                with (
                    self.subTest(kind=kind, content=content),
                    self.assertRaisesRegex(LayersError, "^$"),
                ):
                    self.read(content, kind, "https://test.org/rest/services")


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
