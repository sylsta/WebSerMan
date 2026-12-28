#! python3  # noqa E265

"""Rules of the availability test.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.unit.test_availability
"""

# standard library
import unittest

# project
from WebSerMan.core import availability as av
from WebSerMan.core.availability import Availability, list_checks, read_reply

# ############################################################################
# ########## Classes #############
# ################################


class TestAvailability(unittest.TestCase):
    """Test the requests and the interpretation of the replies."""

    def test_requests(self) -> None:
        """Each type of service has its own request, and keeps its parameters."""
        for service, url, expected in (
            (
                "WMS/WMTS",
                "https://a.org/ows?map=/x.map&key=a%2Fb",
                ["https://a.org/ows?map=/x.map&key=a%2Fb&SERVICE=WMS"],
            ),
            ("WMS/WMTS", "https://a.org/w?", ["https://a.org/w?SERVICE=WMS"]),
            (
                "WMS/WMTS",
                "https://a.org/t?service=WMTS&request=GetTile",
                ["https://a.org/t?service=WMTS"],
            ),
            ("OGC CSW 2.0.2", "https://a.org/csw", ["https://a.org/csw?SERVICE=CSW"]),
            ("WCS", "https://a.org/wcs", ["https://a.org/wcs?SERVICE=WCS"]),
        ):
            with self.subTest(url):
                urls = [check.url for check in list_checks(service, url)]
                self.assertEqual(
                    urls, [f"{item}&REQUEST=GetCapabilities" for item in expected]
                )

        for service, url, expected in (
            ("WMS/WMTS", "https://a.org/WMTSCapabilities.xml", None),
            ("STAC", "https://a.org/v1", None),
            ("OGC API - Records", "https://a.org/v1", None),
            (
                "XYZ",
                "https://a.org/{z}/{x}/{-y}.png?k=1",
                "https://a.org/1/1/1.png?k=1",
            ),
            ("XYZ", "https://a.org/%7Bz%7D/%7Bx%7D/%7By%7D", "https://a.org/1/1/0"),
            ("Vector tiles", "https://a.org/{q}.pbf", "https://a.org/1.pbf"),
            ("ArcGIS REST", "https://a.org/rest", "https://a.org/rest?f=json"),
            ("ArcGIS REST", "https://a.org/r?f=html&t=1", "https://a.org/r?t=1&f=json"),
        ):
            with self.subTest(url):
                (check,) = list_checks(service, url)
                self.assertEqual(check.url, expected or url)

    def test_ogc_api_features(self) -> None:
        """OGC API - Features is tried after WFS: QGIS has the same connections."""
        checks = list_checks("WFS/OGC API Features", "https://a.org/api")
        self.assertEqual(
            [check.expected for check in checks], [av.CAPABILITIES, av.JSON]
        )
        self.assertEqual(checks[1].url, "https://a.org/api")

    def test_not_testable(self) -> None:
        """Local files and invalid URLs are not requested."""
        for url in (
            "file:///a/tileset.json",
            "/a/b.json",
            "",
            "https://[a",
            "https://",
        ):
            with self.subTest(url):
                self.assertEqual(list_checks("3D scenes", url), [])

    def test_replies(self) -> None:
        """The code is not enough: the content is checked too."""
        for expected, code, content, state in (
            (av.CAPABILITIES, 200, b"<WMS_Capabilities>", av.AVAILABLE),
            (av.CAPABILITIES, 200, b"<ServiceExceptionReport>", av.ERROR),
            (av.CAPABILITIES, 200, b"<html>Welcome", av.UNEXPECTED),
            (av.CAPABILITIES, 404, b"", av.ERROR),
            (av.CAPABILITIES, 401, b"", av.AUTHENTICATION),
            (av.JSON, 403, b"", av.AUTHENTICATION),
            (av.JSON, 200, b'\xef\xbb\xbf {"links": []}', av.AVAILABLE),
            (av.JSON, 200, b"<html>", av.UNEXPECTED),
            (av.TILE, 200, b"\x89PNG", av.AVAILABLE),
            (av.TILE, 204, b"", av.AVAILABLE),
            (av.TILE, 404, b"", av.NO_TILE),
            (av.TILE, 500, b"", av.ERROR),
        ):
            with self.subTest(f"{expected} {code} {content}"):
                self.assertEqual(read_reply(expected, code, content).state, state)

        for code, state in ((499, av.AUTHENTICATION), (500, av.ERROR)):
            content = b'{"error":{"code":%d,"message":"Token Required"}}' % code
            self.assertEqual(
                read_reply(av.JSON, 200, content), Availability(state, code)
            )


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
