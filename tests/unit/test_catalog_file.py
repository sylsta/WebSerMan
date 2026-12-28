#! python3  # noqa E265

"""XML file of the last scan.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.unit.test_catalog_file
"""

# standard library
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

# project
from WebSerMan.core.catalog import CatalogEntry, Connection
from WebSerMan.core.catalog_file import Catalog, read_catalog, write_catalog

# ############################################################################
# ########## Classes #############
# ################################


class TestCatalogFile(unittest.TestCase):
    """Test the writing and the reading of the file."""

    def setUp(self) -> None:
        """Prepare a catalog with characters to escape."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "WebSerMan" / "scan.xml"
        url = "https://a.org/wms?a=1&key=abc"
        self.catalog = Catalog(
            date=datetime(2026, 12, 28, 15, 5, tzinfo=timezone.utc),
            entries=[
                CatalogEntry(
                    "WMS/WMTS",
                    url,
                    [Connection('É <"&\n', url, "QGIS3/été", Path("/p/été"))],
                )
            ],
            profile_count=3,
            unread=["/home/bob"],
            other_users=True,
        )

    def test_round_trip(self) -> None:
        """What is read is what was written, twice in a row."""
        self.assertIsNone(read_catalog(self.path))
        for _ in range(2):
            write_catalog(self.path, self.catalog)
            self.assertEqual(read_catalog(self.path), self.catalog)
        # no temporary file left
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    @unittest.skipIf(os.name == "nt", "the rights of Windows are not the POSIX ones")
    def test_access(self) -> None:
        """The file contains the secrets: the other users can't read it."""
        for _ in range(2):
            write_catalog(self.path, self.catalog)
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
            self.path.chmod(0o644)

    def test_characters_refused_by_xml(self) -> None:
        """They are replaced: the file must stay readable."""
        self.catalog.unread = ["/a\x01b\udce9"]
        write_catalog(self.path, self.catalog)
        self.assertEqual(read_catalog(self.path).unread, ["/a\ufffdb\ufffd"])

    def test_invalid_files(self) -> None:
        """A damaged or unknown file raises a ValueError."""
        self.path.parent.mkdir()
        for content in (
            "",
            "<catalog",
            "<a/>",
            '<catalog version="99"/>',
            '<catalog version="1"/>',
            '<catalog version="1" date="x"/>',
        ):
            with self.subTest(content):
                self.path.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_catalog(self.path)


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
