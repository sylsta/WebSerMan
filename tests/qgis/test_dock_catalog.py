#! python3  # noqa E265

"""Catalog panel, filled with a fake scan.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_dock_catalog
"""

# standard library
from pathlib import Path
from unittest.mock import patch

# PyQGIS
from qgis.core import QgsApplication
from qgis.testing import start_app, unittest

# project
from WebSerMan.core.profile_scanner import ScannedProfile, ScanResult, WebService
from WebSerMan.gui.dock_catalog import CatalogDock
from WebSerMan.toolbelt.preferences import PlgSettingsStructure

# ############################################################################
# ########## Classes #############
# ################################


class TestCatalogDock(unittest.TestCase):
    """Test what the user sees in the panel."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application: widgets can't be created without it."""
        super().setUpClass()
        start_app()

    def setUp(self) -> None:
        """Open a panel on two profiles, that share a service."""
        shared = WebService("WMS/WMTS", "Ortho", "https://a.org/wms?key=abc")
        result = ScanResult(
            profiles=[
                ScannedProfile("QGIS3", Path("/p/default"), [shared]),
                ScannedProfile(
                    "QGIS4",
                    Path("/p/default"),
                    [shared, WebService("XYZ", "<b>Tiles</b>", "https://b.org/{z}")],
                ),
            ],
            denied_paths=[Path("/home/bob")],
        )
        self.settings = PlgSettingsStructure()
        module = "WebSerMan.gui.dock_catalog"
        for target, value in (
            (f"{module}.scan_profiles", result),
            (f"{module}.PlgOptionsManager.get_plg_settings", self.settings),
        ):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.dock = CatalogDock()
        self.dock.scan_if_needed()

    def groups(self) -> dict[str, list[str]]:
        """Content of the list: names of the services by group."""
        items = map(
            self.dock.tree.topLevelItem, range(self.dock.tree.topLevelItemCount())
        )
        return {
            item.text(0): [item.child(i).text(0) for i in range(item.childCount())]
            for item in items
        }

    def select(self, name: str) -> None:
        """Select a service of the list."""
        for i in range(self.dock.tree.topLevelItemCount()):
            group = self.dock.tree.topLevelItem(i)
            for j in range(group.childCount()):
                if group.child(j).text(0) == name:
                    self.dock.tree.setCurrentItem(group.child(j))

    def test_groups(self) -> None:
        """The shared service is listed once, except by profile."""
        self.assertEqual(
            self.groups(), {"a.org (1)": ["Ortho"], "b.org (1)": ["<b>Tiles</b>"]}
        )
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("type"))
        self.assertEqual(list(self.groups()), ["WMS/WMTS (1)", "XYZ (1)"])
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("profile"))
        self.assertEqual(
            self.groups(),
            {
                "QGIS3/default (1)": ["Ortho"],
                "QGIS4/default (2)": ["Ortho", "<b>Tiles</b>"],
            },
        )

    def test_filters(self) -> None:
        """Search and filters apply together, and are kept after a new scan."""
        self.dock.cbb_profile.setCurrentIndex(
            self.dock.cbb_profile.findData("QGIS4/default")
        )
        self.dock.txt_search.setText("org")
        self.assertEqual(len(self.dock.displayed_entries), 2)
        self.dock.cbb_type.setCurrentIndex(self.dock.cbb_type.findData("XYZ"))
        self.dock.scan()
        self.assertEqual(self.groups(), {"b.org (1)": ["<b>Tiles</b>"]})
        self.dock.txt_search.setText("nothing")
        self.assertEqual(self.groups(), {})

    def test_detail_and_copy(self) -> None:
        """The profiles are listed, the names are not interpreted as HTML."""
        self.assertFalse(self.dock.action_copy.isEnabled())
        self.select("Ortho")
        text = self.dock.txt_detail.toPlainText()
        for expected in ("QGIS3/default: Ortho", "QGIS4/default: Ortho", "key=***"):
            self.assertIn(expected, text)
        self.select("<b>Tiles</b>")
        self.assertIn("<b>Tiles</b>", self.dock.txt_detail.toPlainText())
        self.dock.action_copy.trigger()
        self.assertEqual(QgsApplication.clipboard().text(), "https://b.org/{z}")

    def test_secrets(self) -> None:
        """Secrets are hidden everywhere, until the setting is changed."""
        self.select("Ortho")
        self.dock.action_copy.trigger()
        self.assertEqual(QgsApplication.clipboard().text(), "https://a.org/wms?key=***")
        self.assertNotIn("abc", str(self.dock.export_rows()))
        self.dock.txt_search.setText("abc")
        self.assertEqual(self.dock.displayed_entries, [])

        self.dock.txt_search.clear()
        self.select("Ortho")
        self.settings.mask_secrets = False
        self.dock.on_settings_changed()
        self.assertIn("key=abc", str(self.dock.export_rows()))
        # the selection is kept
        self.assertIn("key=abc", self.dock.txt_detail.toPlainText())

    def test_unread_folders(self) -> None:
        """What could not be read is reported."""
        self.assertIn("/home/bob", self.dock.lbl_count.toolTip())


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
