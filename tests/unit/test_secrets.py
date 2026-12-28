#! python3  # noqa E265

"""
Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.unit.test_secrets
"""

# standard library
import unittest

# project
from WebSerMan.core.secrets import mask_secrets, remove_secrets

# ############################################################################
# ########## Classes #############
# ################################


class TestMaskSecrets(unittest.TestCase):
    """Test the masking of the passwords and keys, on fake URLs."""

    def test_secrets(self) -> None:
        """Passwords and keys are hidden, and the rest of the URL is kept."""
        uuid = "01234567-89ab-cdef-0123-456789abcdef"
        for url, expected in {
            "https://me:p@ss@a.org/wms": "https://me:***@a.org/wms",
            "https://t0k3n@a.org/wms": "https://***@a.org/wms",
            "https://a.org/wms?map=x&apikey=abc&v=1": "https://a.org/wms?map=x&apikey=***&v=1",
            "https://a.org/{z}/{x}/{y}.png?key=abc": "https://a.org/{z}/{x}/{y}.png?key=***",
            "https://a.org?API_KEY=a=b": "https://a.org?API_KEY=***",
            "https://a.org?X-Amz-Signature=a#b": "https://a.org?X-Amz-Signature=***#b",
            "https://a.org?access_token=a;b&c=d": "https://a.org?access_token=***&c=d",
            "https://p.org/?https://a.org/?token=a": "https://p.org/?https://a.org/?token=***",
            "https://p.org/?u=https%3A%2F%2Fa.org%3Fkey%3Dabc%26v%3D1": (
                "https://p.org/?u=https%3A%2F%2Fa.org%3Fkey%3D***%26v%3D1"
            ),
            "https://p.org/?u=https://a.org/?key=a&v=1": (
                "https://p.org/?u=https://a.org/?key=***&v=1"
            ),
            "https://a.org?password=a%26b%3Fc&v=1": "https://a.org?password=***&v=1",
            "https://a.org/abcdefghij0123456789klmn/wmts": "https://a.org/***/wmts",
            f"https://a.org/ogc/wms/{uuid}": "https://a.org/ogc/wms/***",
        }.items():
            with self.subTest(url=url):
                self.assertEqual(mask_secrets(url), expected)

    def test_removal(self) -> None:
        """Nothing replaces the secrets, and the rest does not change."""
        for url, expected in (
            ("https://bob:pw@a.org/wms", "https://bob@a.org/wms"),
            ("https://token@a.org/wms", "https://a.org/wms"),
            ("https://a.org/wms?map_key=x&b=1", "https://a.org/wms?map_key=&b=1"),
            ("https://a.org/{z}?a=1", "https://a.org/{z}?a=1"),
        ):
            self.assertEqual(remove_secrets(url), expected)

    def test_ordinary_urls(self) -> None:
        """URLs without secret are unchanged."""
        for url in (
            "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetCapabilities",
            "https://a.org/cgi-bin/mapserv?map=/data/ortho-2020.map&author=me",
            "https://a.org/arcgis/rest/services/World_Imagery/MapServer",
            "https://a.org/orthophotos-region-paris-2020/{z}/{x}/{y}.pbf",
            "https://a.org/wms?key=",
            "https://a.org/contact?mail=me@a.org",
            "https://a.org/administrativeboundaries/wfs",
            "file:///home/me/tileset.json",
        ):
            with self.subTest(url=url):
                self.assertEqual(mask_secrets(url), url)


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
