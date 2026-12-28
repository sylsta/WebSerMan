#! python3  # noqa E265

"""
Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.unit.test_catalog
"""

# standard library
import csv
import io
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace

# project
from WebSerMan.core.catalog import build_catalog, matches, normalize_url
from WebSerMan.core.export import to_csv, to_markdown

# ############################################################################
# ########## Classes #############
# ################################


FakeService = namedtuple("FakeService", ("service", "name", "url"))


def fake_profile(label: str, *services: tuple[str, str, str]) -> SimpleNamespace:
    """Scanned profile, limited to what the catalog reads."""
    return SimpleNamespace(
        label=label,
        path=Path(label),
        options={},
        services=[FakeService(service, name, url) for service, name, url in services],
    )


class TestCatalog(unittest.TestCase):
    """Test the merge of the connections and the search."""

    def test_normalize_url(self) -> None:
        """Only the differences without effect on the service are ignored."""
        reference = normalize_url("WMS/WMTS", "https://a.org/wms?map=B")
        for url in (
            "https://A.org/wms?map=B&",
            " https://a.org/wms/?map=B",
            "https://a.org/wms?SERVICE=WMS&map=B&Request=GetCapabilities&version=1.3.0",
        ):
            self.assertEqual(normalize_url("WMS/WMTS", url), reference, url)
        for url in (
            "http://a.org/wms?map=B",
            "https://a.org/wms?map=b",
            "https://a.org/WMS?map=B",
            "https://me@a.org/wms?map=B",
        ):
            self.assertNotEqual(normalize_url("WMS/WMTS", url), reference, url)
        # "version" is only known to be useless for the OGC services
        self.assertNotEqual(
            normalize_url("XYZ", "https://a.org?version=1"),
            normalize_url("XYZ", "https://a.org?version=2"),
        )
        # invalid URL
        self.assertEqual(normalize_url("XYZ", "https://[a.org/"), "https://[a.org/")

    def test_build_catalog(self) -> None:
        """A service saved in several profiles gives one entry."""
        entries = build_catalog(
            [
                fake_profile(
                    "QGIS3/default",
                    ("WMS/WMTS", "Ortho", "https://b.org/wms"),
                    ("WFS/OGC API Features", "Ortho", "https://b.org/wms"),
                ),
                fake_profile(
                    "QGIS4/default",
                    ("WMS/WMTS", "Ortho", "https://b.org/wms"),
                    ("WMS/WMTS", "Photos", "https://B.org/wms?"),
                    ("3D scenes", "City", "file:///data/tileset.json"),
                ),
            ]
        )
        self.assertEqual(
            [(e.server, e.service, e.names, e.profiles) for e in entries],
            [
                ("", "3D scenes", ["City"], ["QGIS4/default"]),
                ("b.org", "WFS/OGC API Features", ["Ortho"], ["QGIS3/default"]),
                (
                    "b.org",
                    "WMS/WMTS",
                    ["Ortho", "Photos"],
                    ["QGIS3/default", "QGIS4/default"],
                ),
            ],
        )
        self.assertEqual(len(entries[2].connections), 3)

    def test_matches(self) -> None:
        """All the words are searched, without case, in what is displayed."""
        (entry,) = build_catalog(
            [fake_profile("QGIS3/default", ("XYZ", "Été", "https://a.org?key=abc"))]
        )
        for search in ("", "été XYZ", "a.org default"):
            self.assertTrue(matches(entry, search, "https://a.org?key=***"), search)
        for search in ("abc", "été wms"):
            self.assertFalse(matches(entry, search, "https://a.org?key=***"), search)


class TestExport(unittest.TestCase):
    """Test the text formats."""

    def test_csv(self) -> None:
        """Values are quoted when needed and formulas are neutralized."""
        content = to_csv(["Name", "URL"], [["a;b", "=1+1"], ['c"d', "é"]], ";")
        self.assertEqual(
            list(csv.reader(io.StringIO(content), delimiter=";")),
            [["Name", "URL"], ["a;b", "'=1+1"], ['c"d', "é"]],
        )

    def test_markdown(self) -> None:
        """Special characters do not break the table."""
        self.assertEqual(
            to_markdown("Title", ["Name", "URL"], [["a|b\nc", "é"]]),
            "# Title\n\n| Name | URL |\n| --- | --- |\n| a\\|b c | é |\n",
        )


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
