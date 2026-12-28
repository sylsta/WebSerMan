#! python3  # noqa E265

"""Catalog panel, filled with a fake scan.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_dock_catalog
"""

# standard library
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# PyQGIS
from qgis.core import QgsApplication, QgsSettings
from qgis.PyQt.QtCore import QPoint, Qt
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QMessageBox
from qgis.testing import start_app, unittest

from WebSerMan.core.archive import Archive, ArchiveError

# project
from WebSerMan.core.availability import (
    AUTHENTICATION,
    AVAILABLE,
    TIMEOUT,
    Availability,
)
from WebSerMan.core.catalog import Connection, PluginSource
from WebSerMan.core.catalog_file import read_catalog
from WebSerMan.core.connections import (
    AddResult,
    BackupError,
    DeleteResult,
    RestoreResult,
)
from WebSerMan.core.layer_uris import LayerSource
from WebSerMan.core.plugin_scanner import PluginScan
from WebSerMan.core.profile_scanner import ScannedProfile, ScanResult, WebService
from WebSerMan.gui.dlg_delete import DeleteDialog
from WebSerMan.gui.dock_catalog import (
    COLUMN_COUNT,
    COLUMN_NAME,
    COLUMN_PROFILES,
    COLUMN_STATE,
    COLUMN_TYPE,
    COLUMN_WIDTHS,
    VIEW_SETTINGS,
    CatalogDock,
)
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
        """Open a panel and scan two profiles."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "WebSerMan" / "scan.xml"
        # look of the panel saved by another test
        QgsSettings().remove(VIEW_SETTINGS)
        self.addCleanup(QgsSettings().remove, VIEW_SETTINGS)
        self.prepare()
        self.dock = CatalogDock()
        self.dock.btn_first_scan_only.click()

    def prepare(self) -> None:
        """Replace the scan by a fake one: two profiles, that share a service."""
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
            (f"{module}.CatalogDock.file_path", self.file),
            (
                "WebSerMan.core.archive.default_folder",
                self.file.parent.parent / "common",
            ),
            (f"{module}.PlgOptionsManager.get_plg_settings", self.settings),
        ):
            patcher = patch(target, return_value=value)
            mock = patcher.start()
            self.addCleanup(patcher.stop)
            if value is result:
                self.scan_profiles = mock

    def export(self) -> list[list[str]]:
        """Values exported by the button."""
        return self.dock.export_rows(self.dock.entries_to_export())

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
                "QGIS4/default (2)": ["<b>Tiles</b>", "Ortho"],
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
        self.assertIn("0 of 2 services", self.dock.lbl_count.text())

        # the active filters are counted, even when they are folded
        self.assertTrue(self.dock.filters_box.isHidden())
        self.assertEqual(self.dock.btn_filters.text(), "Filters (2)")
        self.assertIn("Type: XYZ", self.dock.btn_filters.toolTip())
        self.dock.btn_reset.click()
        self.assertEqual(len(self.dock.displayed_entries), 2)
        self.assertEqual(self.dock.btn_filters.text(), "Filters")
        self.assertTrue(self.dock.btn_reset.isHidden())
        # the search alone can be cleared too
        self.dock.txt_search.setText("nothing")
        self.assertFalse(self.dock.btn_reset.isHidden())

    def test_state_filter(self) -> None:
        """The services in error are displayed alone, and stay during a new test."""
        combobox = self.dock.cbb_state
        self.assertFalse(combobox.isEnabled())
        ortho = ("WMS/WMTS", "https://a.org/wms?key=abc")
        self.dock.on_tested(ortho, Availability(TIMEOUT))
        self.dock.on_test_finished()
        self.assertTrue(combobox.isEnabled())
        combobox.setCurrentIndex(combobox.findData("not_tested"))
        self.assertEqual(self.groups(), {"b.org (1)": ["<b>Tiles</b>"]})
        combobox.setCurrentIndex(combobox.findData("error"))
        self.assertEqual(self.groups(), {"a.org (1)": ["Ortho"]})

        with patch.object(self.dock.tester, "start"):
            self.dock.test_displayed()
        self.dock.update_tree()
        self.assertEqual(self.groups(), {"a.org (1)": ["Ortho"]})
        self.dock.on_tested(ortho, Availability(AVAILABLE, 200))
        self.assertEqual(self.groups(), {"a.org (1)": ["Ortho"]})
        # it replies now
        self.dock.on_test_finished()
        self.assertEqual(self.groups(), {})

    def test_view_is_restored(self) -> None:
        """The columns, sorting and grouping are kept, but not the filters."""
        header = self.dock.tree.header()
        header.resizeSection(COLUMN_STATE, 133)
        header.setSortIndicator(COLUMN_TYPE, Qt.SortOrder.DescendingOrder)
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("none"))
        self.dock.btn_filters.click()
        self.dock.cbb_type.setCurrentIndex(1)

        dock = CatalogDock()
        dock.load_if_needed()
        header = dock.tree.header()
        self.assertEqual(header.sectionSize(COLUMN_STATE), 133)
        self.assertEqual(header.sortIndicatorSection(), COLUMN_TYPE)
        self.assertEqual(header.sortIndicatorOrder(), Qt.SortOrder.DescendingOrder)
        self.assertEqual(dock.cbb_group.currentData(), "none")
        self.assertFalse(dock.filters_box.isHidden())
        self.assertEqual(len(dock.displayed_entries), 2)

    def test_damaged_view(self) -> None:
        """Values that are not valid are replaced by the default ones."""
        for key in ("width_1", "sort_column", "sort_descending", "group"):
            QgsSettings().setValue(f"{VIEW_SETTINGS}/{key}", "damaged")
        QgsSettings().setValue(f"{VIEW_SETTINGS}/width_2", -5)
        dock = CatalogDock()
        header = dock.tree.header()
        self.assertEqual(header.sectionSize(COLUMN_TYPE), COLUMN_WIDTHS[COLUMN_TYPE])
        self.assertGreater(header.sectionSize(COLUMN_STATE), 0)
        self.assertEqual(header.sortIndicatorSection(), COLUMN_NAME)
        self.assertEqual(dock.cbb_group.currentData(), "server")

    def test_name_column(self) -> None:
        """The services take the space available, with a minimum width."""
        self.dock.show()
        self.addCleanup(self.dock.close)
        header, viewport = self.dock.tree.header(), self.dock.tree.viewport()
        self.dock.resize(800, 600)
        QgsApplication.processEvents()
        self.assertEqual(header.length(), viewport.width())
        header.resizeSection(COLUMN_PROFILES, 200)
        self.assertEqual(header.length(), viewport.width())
        header.resizeSection(COLUMN_PROFILES, 2000)
        self.assertEqual(header.sectionSize(COLUMN_NAME), COLUMN_WIDTHS[COLUMN_NAME])

    def test_active_profile(self) -> None:
        """The active profile can be chosen without knowing its name."""
        combobox = self.dock.cbb_profile
        texts = [combobox.itemText(i) for i in range(combobox.count())]
        self.assertEqual(
            texts, ["All profiles", "Active profile", "QGIS3/default", "QGIS4/default"]
        )
        # no service in this one
        combobox.setCurrentIndex(1)
        self.assertEqual(self.groups(), {})

        profile = ScannedProfile(
            "QGIS4",
            Path(QgsApplication.qgisSettingsDirPath()),
            [WebService("XYZ", "Mine", "https://c.org/{z}")],
        )
        self.scan_profiles.return_value.profiles.append(profile)
        self.dock.scan()
        # kept by the scan, like the other filters
        self.assertEqual(combobox.currentText(), "Active profile")
        self.assertEqual(self.groups(), {"c.org (1)": ["Mine"]})
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("profile"))
        self.assertEqual(self.groups(), {f"{profile.label} (1)": ["Mine"]})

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
        self.assertNotIn("abc", str(self.export()))
        self.dock.txt_search.setText("abc")
        self.assertEqual(self.dock.displayed_entries, [])

        self.dock.txt_search.clear()
        self.select("Ortho")
        self.settings.mask_secrets = False
        self.dock.on_settings_changed()
        self.assertIn("key=abc", str(self.export()))
        # the selection is kept
        self.assertIn("key=abc", self.dock.txt_detail.toPlainText())

    def test_states(self) -> None:
        """The states are displayed as they come, and kept after a new scan."""
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("profile"))
        self.dock.txt_search.setText("ortho")
        self.select("Ortho")

        def states() -> list[str]:
            items = [item for items in self.dock.items.values() for item in items]
            return [item.text(COLUMN_STATE) for item in items]

        with patch.object(self.dock.tester, "start") as start:
            self.dock.action_test.trigger()
        key = ("WMS/WMTS", "https://a.org/wms?key=abc")
        # only the services displayed, with their complete URL
        start.assert_called_once_with([key])
        self.assertEqual(states(), ["Testing...", "Testing..."])

        self.dock.on_tested(key, Availability(AUTHENTICATION, 401))
        self.dock.on_test_finished()
        self.assertEqual(states(), ["Access denied (401)"] * 2)
        self.assertIn("Access denied (401)", self.dock.txt_detail.toPlainText())
        self.dock.scan()
        self.assertEqual(states(), ["Access denied (401)"] * 2)
        self.assertEqual(self.export()[0][-1], "Access denied (401)")

    def click_header(self, column: int) -> None:
        """Click on the title of a column, as the user does."""
        header = self.dock.tree.header()
        position = QPoint(header.sectionViewportPosition(column) + 20, 5)
        QTest.mouseClick(
            header.viewport(), Qt.MouseButton.LeftButton, pos=position, delay=1
        )

    def test_sort(self) -> None:
        """A click sorts the services in their group, another one reverses them."""
        self.dock.resize(600, 600)
        self.dock.show()
        self.addCleanup(self.dock.close)
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("profile"))
        first, second = "QGIS3/default (1)", "QGIS4/default (2)"
        self.assertEqual(self.groups()[second], ["<b>Tiles</b>", "Ortho"])
        self.dock.tree.topLevelItem(1).setExpanded(False)
        self.select("Ortho")
        self.dock.tree.topLevelItem(1).setExpanded(False)

        self.click_header(COLUMN_TYPE)
        self.assertEqual(self.groups()[second], ["Ortho", "<b>Tiles</b>"])
        self.click_header(COLUMN_TYPE)
        self.assertEqual(self.groups()[second], ["<b>Tiles</b>", "Ortho"])
        # the groups, the selection and the closed groups do not change
        self.assertEqual(list(self.groups()), [first, second])
        self.assertEqual(self.dock.current_entry().names, ["Ortho"])
        self.assertFalse(self.dock.tree.topLevelItem(1).isExpanded())

        # sorted by state once the test is finished
        self.click_header(COLUMN_STATE)
        self.dock.on_tested(
            ("XYZ", "https://b.org/{z}"), Availability(AUTHENTICATION, 401)
        )
        self.dock.on_test_finished()
        self.assertEqual(self.groups()[second], ["Ortho", "<b>Tiles</b>"])
        # and kept by a new scan
        self.dock.scan()
        self.assertEqual(self.groups()[second], ["Ortho", "<b>Tiles</b>"])

    def test_no_group(self) -> None:
        """Without groups, all the services are sorted together, each one once."""
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("none"))
        self.assertEqual(self.groups(), {"<b>Tiles</b>": [], "Ortho": []})
        self.dock.tree.setCurrentItem(self.dock.tree.topLevelItem(1))
        header = self.dock.tree.header()
        header.setSortIndicator(COLUMN_NAME, Qt.SortOrder.DescendingOrder)
        self.assertEqual(list(self.groups()), ["Ortho", "<b>Tiles</b>"])
        self.assertEqual(self.dock.current_entry().names, ["Ortho"])
        # the boxes and the selection are kept when the groups come back
        self.check("Ortho")
        self.dock.cbb_group.setCurrentIndex(0)
        self.assertEqual([e.names for e in self.dock.checked_entries()], [["Ortho"]])
        self.assertEqual(self.dock.current_entry().names, ["Ortho"])
        self.assertEqual(list(self.groups()), ["a.org (1)", "b.org (1)"])

    def test_count(self) -> None:
        """The connections of all the profiles are counted, and sorted as numbers."""
        many = [WebService("XYZ", "Ten", "https://c.org/{z}")] * 10
        few = [WebService("XYZ", "Nine", "https://c.org/9/{z}")] * 9
        profile = ScannedProfile("QGIS3", Path("/p/default"), [*many, *few])
        self.scan_profiles.return_value.profiles.append(profile)
        self.dock.scan()
        # whatever the filter
        self.dock.cbb_profile.setCurrentIndex(
            self.dock.cbb_profile.findData("QGIS4/default")
        )
        (item,) = self.dock.items["WMS/WMTS", "https://a.org/wms?key=abc"]
        self.assertEqual(item.text(COLUMN_COUNT), "2")

        self.dock.cbb_profile.setCurrentIndex(0)
        header = self.dock.tree.header()
        header.setSortIndicator(COLUMN_COUNT, Qt.SortOrder.AscendingOrder)
        self.assertEqual(self.groups()["c.org (2)"], ["Nine", "Ten"])
        header.setSortIndicator(COLUMN_COUNT, Qt.SortOrder.DescendingOrder)
        self.assertEqual(self.groups()["c.org (2)"], ["Ten", "Nine"])

    def test_check(self) -> None:
        """The checked services stay checked, whatever is displayed."""
        key = ("WMS/WMTS", "https://a.org/wms?key=abc")

        def boxes() -> list[Qt.CheckState]:
            return [item.checkState(COLUMN_NAME) for item in self.dock.items[key]]

        self.assertEqual(boxes(), [Qt.CheckState.Unchecked])
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("profile"))
        self.dock.items[key][0].setCheckState(COLUMN_NAME, Qt.CheckState.Checked)
        # both lines of the shared service
        self.assertEqual(boxes(), [Qt.CheckState.Checked] * 2)
        self.assertEqual(self.dock.checked, {key})
        self.dock.txt_search.setText("tiles")
        self.assertEqual(self.dock.checked, {key})
        self.dock.txt_search.clear()
        self.dock.scan()
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("server"))
        self.assertEqual(boxes(), [Qt.CheckState.Checked])

        self.dock.items[key][0].setCheckState(COLUMN_NAME, Qt.CheckState.Unchecked)
        self.assertEqual(self.dock.checked, set())

        # a service that does not exist any more is forgotten
        self.dock.items[key][0].setCheckState(COLUMN_NAME, Qt.CheckState.Checked)
        self.scan_profiles.return_value = ScanResult(profiles=[], denied_paths=[])
        self.dock.scan()
        self.assertEqual(self.dock.checked, set())

    def check(self, *names: str) -> None:
        """Check services of the list."""
        for items in self.dock.items.values():
            if items[0].text(COLUMN_NAME) in names:
                items[0].setCheckState(COLUMN_NAME, Qt.CheckState.Checked)

    def test_checked_actions(self) -> None:
        """The export follows the boxes, which can be unchecked all at once."""
        buttons = (self.dock.btn_add, self.dock.btn_delete, self.dock.btn_uncheck)
        self.assertEqual([b.isEnabled() for b in buttons], [False] * 3)
        self.assertEqual(len(self.export()), 2)
        self.check("Ortho")
        self.assertEqual([b.isEnabled() for b in buttons], [True] * 3)
        self.assertEqual(self.dock.lbl_checked.text(), "Checked: 1")
        # even if it is hidden by the search
        self.dock.txt_search.setText("tiles")
        self.assertEqual([row[0] for row in self.export()], ["Ortho"])
        self.dock.btn_uncheck.click()
        self.assertEqual([row[0] for row in self.export()], ["<b>Tiles</b>"])
        self.assertEqual([b.isEnabled() for b in buttons], [False] * 3)

    def test_group_boxes(self) -> None:
        """The box of a group follows its services, and the other way round."""
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("profile"))

        def boxes() -> list[Qt.CheckState]:
            tree = self.dock.tree
            return [tree.topLevelItem(i).checkState(0) for i in range(2)]

        none, some, every = (
            Qt.CheckState.Unchecked,
            Qt.CheckState.PartiallyChecked,
            Qt.CheckState.Checked,
        )
        self.assertEqual(boxes(), [none, none])
        # the shared service is alone in the first group
        self.dock.tree.topLevelItem(0).setCheckState(0, every)
        self.assertEqual(boxes(), [every, some])
        self.assertEqual(len(self.dock.checked), 1)
        self.dock.tree.topLevelItem(1).setCheckState(0, every)
        self.assertEqual(boxes(), [every, every])
        self.assertEqual(len(self.dock.checked), 2)
        self.dock.tree.topLevelItem(0).setCheckState(0, none)
        self.assertEqual(boxes(), [none, some])

    def test_hidden_checked(self) -> None:
        """Only the services displayed are checked, the hidden ones are counted."""
        self.dock.txt_search.setText("ortho")
        self.dock.btn_check.click()
        self.assertEqual(self.dock.lbl_checked.text(), "Checked: 1")
        self.dock.txt_search.setText("tiles")
        self.assertEqual(self.dock.lbl_checked.text(), "Checked: 1 (1 hidden)")
        self.dock.btn_check.click()
        self.assertEqual(self.dock.lbl_checked.text(), "Checked: 2 (1 hidden)")

        # reported before a deletion
        self.settings.allow_deletion = True

        def cancel(dialog: DeleteDialog) -> int:
            items = map(dialog.tree.topLevelItem, range(3))
            self.italics = {item.text(0): item.font(0).italic() for item in items}
            self.assertFalse(dialog.lbl_hidden.isHidden())
            return 0

        with patch.object(DeleteDialog, "exec", cancel):
            self.dock.delete_entries(self.dock.checked_entries())
        self.assertEqual(self.italics, {"Ortho": True, "<b>Tiles</b>": False})
        self.dock.btn_uncheck.click()
        self.assertEqual(self.dock.checked, set())

    def test_service_menu(self) -> None:
        """The menu acts on the line clicked, not on the checked ones."""
        ortho, tiles = self.dock.catalog.entries
        self.check("Ortho")

        def actions(entry) -> dict:
            menu = self.dock.service_menu(entry)
            self.addCleanup(menu.deleteLater)
            return {item.text(): item for item in menu.actions() if item.text()}

        self.assertEqual(
            list(actions(ortho)),
            [
                "Copy URL",
                "Test",
                "Add layers to the project...",
                "Add to my profile",
                "Export",
            ],
        )
        # a layer has to be chosen in a WMS, not in an XYZ
        self.settings.allow_deletion = True
        menu = actions(tiles)
        self.assertIn("Add to the project", menu)
        self.assertIn("Delete...", menu)

        menu["Copy URL"].trigger()
        self.assertEqual(QgsApplication.clipboard().text(), tiles.url)
        with patch.object(self.dock.tester, "start") as start:
            menu["Test"].trigger()
        start.assert_called_once_with([(tiles.service, tiles.url)])
        self.dock.on_test_finished()
        module = "WebSerMan.gui.dock_catalog"
        with patch(f"{module}.add_connections", return_value=AddResult()) as add:
            menu["Add to my profile"].trigger()
        add.assert_called_once_with([tiles])

        layers: list[LayerSource] = []
        self.dock.layers_requested.connect(layers.extend)
        options = {"url": "https://test.org/{x}?key=1"}
        with (
            patch(f"{module}.layer_uri", return_value=("name", "uri")),
            patch(f"{module}.find_source", return_value=("name", options)),
            patch(
                "WebSerMan.gui.dlg_layers.QMessageBox.question",
                side_effect=[
                    QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                ],
            ),
        ):
            # the project would contain a key: the user refuses, then accepts
            menu["Add to the project"].trigger()
            self.assertEqual(layers, [])
            menu["Add to the project"].trigger()
        self.assertEqual(layers, [LayerSource("raster", "wms", "uri", "name")])
        with patch.object(self.dock, "export_csv") as export_csv:
            menu["Export"].menu().actions()[0].trigger()
        export_csv.assert_called_once_with([tiles])

    def test_group_menu(self) -> None:
        """The menu of a group checks and tests its services."""
        menu = self.dock.group_menu(self.dock.catalog.entries[:1])
        self.addCleanup(menu.deleteLater)
        actions = {item.text(): item for item in menu.actions()}
        actions["Check all"].trigger()
        self.assertEqual([e.names for e in self.dock.checked_entries()], [["Ortho"]])
        actions["Uncheck all"].trigger()
        self.assertEqual(self.dock.checked, set())
        with patch.object(self.dock.tester, "start") as start:
            actions["Test the group"].trigger()
        self.assertEqual(len(start.call_args.args[0]), 1)

    def test_export_xml(self) -> None:
        """One file per type, without the secrets unless they are displayed."""
        entries = self.dock.catalog.entries
        dialog = "WebSerMan.gui.dock_catalog.QFileDialog.getExistingDirectory"
        question = "WebSerMan.gui.dock_catalog.QMessageBox.question"
        button = QMessageBox.StandardButton
        with TemporaryDirectory() as folder, patch(dialog, return_value=folder):
            self.dock.export_xml(entries)
            wms = Path(folder) / "wms.xml"
            self.assertTrue((Path(folder) / "xyz.xml").exists())
            self.assertNotIn("***", wms.read_text(encoding="utf-8"))
            # nothing is replaced without confirmation
            wms.write_text("old", encoding="utf-8")
            with patch(question, return_value=button.No):
                self.dock.export_xml(entries)
            self.assertEqual(wms.read_text(encoding="utf-8"), "old")
            with patch(question, return_value=button.Yes):
                self.dock.export_xml(entries)
            self.assertIn("qgsWMSConnections", wms.read_text(encoding="utf-8"))

    def scan_with_plugins(self, then_test: bool = False) -> None:
        """Scan with the plugins, and wait for the end of the search."""

        def source(url: str, plugin: str, certain: bool = True) -> PluginSource:
            return PluginSource(
                service="WMS/WMTS",
                name="",
                url=url,
                certain=certain,
                plugin=plugin,
                version="1.0",
                enabled=False,
                file=f"{plugin}/main.py",
                line=3,
                profile="QGIS3/default",
                profile_path=Path("/tmp/default"),
            )

        shared = next(e.url for e in self.dock.catalog.entries if "Ortho" in e.names)
        result = PluginScan(
            [
                source(shared, "atlas"),
                source("https://plugin.org/wms?key=abc", "atlas"),
                source("https://plugin.org/{}/wms", "other", False),
            ]
        )
        self.settings.scan_plugins = True
        with patch("WebSerMan.core.plugin_task.scan_plugins", return_value=result):
            self.dock.scan(then_test)
            self.assertTrue(self.dock.is_busy)
            self.assertIn("searching in the plugins...", self.dock.lbl_count.text())
            for _ in range(500):
                if self.dock.search is None:
                    break
                QTest.qWait(10)
        self.assertIsNone(self.dock.search)

    def test_plugins(self) -> None:
        """The services of the plugins are added, and never deleted."""
        self.assertTrue(self.dock.cbb_source.isHidden())
        self.assertEqual(self.dock.cbb_group.findData("plugin"), -1)
        self.settings.allow_deletion = True
        with patch.object(self.dock.tester, "start") as start:
            self.scan_with_plugins(then_test=True)
        tested = [url for _, url in start.call_args.args[0]]
        self.assertIn("https://plugin.org/wms?key=abc", tested)
        self.assertNotIn("https://plugin.org/{}/wms", tested)
        self.dock.on_test_finished()

        def displayed(source) -> list[str]:
            combobox = self.dock.cbb_source
            combobox.setCurrentIndex(combobox.findData(source))
            return [entry.names[0] for entry in self.dock.displayed_entries]

        self.assertFalse(self.dock.cbb_source.isHidden())
        self.assertEqual(len(displayed("connections")), 2)
        self.assertEqual(sorted(displayed("plugins")), ["Ortho", "plugin.org"])
        self.assertEqual(displayed("to_check"), ["plugin.org"])
        self.assertEqual(len(displayed(None)), 3)
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("plugin"))
        self.assertEqual(sorted(self.groups()), ["Connections (1)", "atlas (2)"])
        # restored in the next session
        dock = CatalogDock()
        dock.load_if_needed()
        self.assertEqual(dock.cbb_group.currentData(), "plugin")

        ortho = next(e for e in self.dock.catalog.entries if "Ortho" in e.names)
        plugin = next(e for e in self.dock.catalog.entries if "plugin.org/wms" in e.url)
        self.assertEqual(ortho.count, len(ortho.connections) + 1)
        texts = [action.text() for action in self.dock.service_menu(plugin).actions()]
        self.assertNotIn("Delete...", texts)
        self.dock.set_checked([plugin], True)
        self.assertFalse(self.dock.btn_delete.isEnabled())
        self.dock.set_checked([ortho], True)
        self.assertTrue(self.dock.btn_delete.isEnabled())
        with (
            patch.object(DeleteDialog, "exec", return_value=0),
            patch(
                "WebSerMan.gui.dock_catalog.DeleteDialog", wraps=DeleteDialog
            ) as dialog,
        ):
            self.dock.delete_entries([ortho, plugin])
        self.assertEqual(
            [connection for _, connection in dialog.call_args.args[0]],
            ortho.connections,
        )

        # saved with the scan
        saved = read_catalog(self.dock.file_path())
        self.assertTrue(saved.plugins)
        self.assertEqual(saved.entries, self.dock.catalog.entries)

        # removed as soon as the option is disabled
        self.settings.scan_plugins = False
        self.dock.on_settings_changed()
        self.assertEqual(len(self.dock.catalog.entries), 2)
        self.assertTrue(self.dock.cbb_source.isHidden())
        self.assertEqual(self.dock.cbb_group.currentData(), "server")

    def test_plugin_key(self) -> None:
        """The key of a plugin is only used if the user agrees."""
        self.scan_with_plugins()
        plugin = next(e for e in self.dock.catalog.entries if "plugin.org/wms" in e.url)
        module = "WebSerMan.gui.dock_catalog"
        button = QMessageBox.StandardButton
        with patch(f"{module}.add_connections", return_value=AddResult()) as add:
            with patch(f"{module}.QMessageBox.question", return_value=button.No):
                self.dock.add_to_profile([plugin])
            add.assert_not_called()
            self.settings.scan_plugins = False
            with patch(f"{module}.QMessageBox.question", return_value=button.Yes):
                self.dock.add_to_profile([plugin])
            add.assert_called_once_with([plugin])

    def test_stop_search(self) -> None:
        """The search can be stopped: the connections stay displayed."""
        self.settings.scan_plugins = True
        with patch.object(QgsApplication.taskManager(), "addTask"):
            self.dock.scan(then_test=True)
        self.assertEqual(self.dock.btn_refresh.text(), "Stop")
        self.dock.btn_refresh.click()
        self.assertFalse(self.dock.is_busy)
        self.assertEqual(self.dock.btn_refresh.text(), "Refresh")
        self.assertEqual(len(self.dock.displayed_entries), 2)

    def test_help(self) -> None:
        """The button opens the online help."""
        with patch("WebSerMan.gui.online_help.QDesktopServices.openUrl") as opened:
            self.dock.btn_help.click()
        opened.assert_called_once()

    def test_add_to_profile(self) -> None:
        """The checked services are added, then the profiles are scanned again."""
        self.check("Ortho")
        changes: list[bool] = []
        self.dock.connections_changed.connect(lambda: changes.append(True))
        self.scan_profiles.reset_mock()
        result = AddResult(added=["Ortho"], without_authentication=["Ortho"])
        with (
            patch("WebSerMan.gui.dock_catalog.add_connections") as add,
            patch.object(self.dock, "log") as log,
        ):
            add.return_value = result
            self.dock.btn_add.click()
        self.assertEqual([e.names for e in add.call_args.args[0]], [["Ortho"]])
        self.assertIn("without their authentication", log.call_args.kwargs["message"])
        self.assertEqual(changes, [True])
        self.scan_profiles.assert_called_once()

    def test_delete(self) -> None:
        """Nothing is deleted without the setting, the confirmation and the backup."""
        module = "WebSerMan.gui.dock_catalog"
        self.check("Ortho")
        with patch(f"{module}.delete_connections") as delete:
            # read-only by default
            self.assertTrue(self.dock.btn_delete.isHidden())
            self.dock.delete_entries(self.dock.checked_entries())
            self.settings.allow_deletion = True
            self.dock.on_settings_changed()
            self.assertFalse(self.dock.btn_delete.isHidden())

            with patch.object(DeleteDialog, "exec", return_value=0):
                self.dock.btn_delete.click()
            delete.assert_not_called()

            delete.return_value = DeleteResult(deleted=2)
            with patch.object(DeleteDialog, "exec", return_value=1):
                self.dock.btn_delete.click()
                profiles = [c.profile for _, c in delete.call_args.args[0]]
                self.assertEqual(profiles, ["QGIS3/default", "QGIS4/default"])

                delete.side_effect = BackupError("disk full")
                with patch.object(self.dock, "log") as log:
                    self.dock.btn_delete.click()
            self.assertIn("disk full", log.call_args.kwargs["message"])

    def test_delete_dialog(self) -> None:
        """Connections can be unchecked, the ones of the other users are excluded."""
        home = Path.home()
        other = home.parent / "bob" / "default"
        targets = [
            ("XYZ", Connection("a", "https://a.org?key=abc", "QGIS3/x", home / "x")),
            ("XYZ", Connection("b", "https://a.org", "QGIS3/default (bob)", other)),
        ]
        with patch(
            "WebSerMan.gui.dlg_delete.profile_user",
            side_effect=lambda path: "bob" if path == other else "",
        ):
            dialog = DeleteDialog(targets, self.dock.displayed_url, Path("/b"))
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.targets(), targets[:1])
        self.assertEqual(dialog.btn_delete.text(), "Delete (1)")
        self.assertFalse(dialog.btn_delete.isDefault())
        self.assertNotIn("abc", dialog.tree.topLevelItem(0).text(3))
        dialog.tree.topLevelItem(0).setCheckState(0, Qt.CheckState.Unchecked)
        self.assertEqual(dialog.targets(), [])
        self.assertFalse(dialog.btn_delete.isEnabled())

    def test_refresh(self) -> None:
        """One button reads the profiles, then tests what is displayed, or stops."""
        ortho, tiles = self.dock.items
        self.dock.txt_search.setText("ortho")
        self.scan_profiles.reset_mock()
        with patch.object(self.dock.tester, "start") as start:
            self.dock.btn_refresh.click()
            self.scan_profiles.assert_called_once()
            start.assert_called_once_with([ortho])
            self.assertEqual(self.dock.btn_refresh.text(), "Stop")
            self.assertFalse(self.dock.action_test.isEnabled())
        self.dock.on_test_finished()
        self.assertEqual(self.dock.btn_refresh.text(), "Refresh")
        self.assertTrue(self.dock.action_test.isEnabled())

        # each part alone: the test then prefers the checked services
        self.scan_profiles.reset_mock()
        with patch.object(self.dock.tester, "start") as start:
            self.dock.action_scan.trigger()
            self.scan_profiles.assert_called_once()
            start.assert_not_called()
            self.dock.txt_search.clear()
            self.check("<b>Tiles</b>")
            self.assertEqual(self.dock.action_test.text(), "Test only (checked: 1)")
            self.dock.action_test.trigger()
            start.assert_called_once_with([tiles])
        self.scan_profiles.assert_called_once()

        # the button stops a test in progress, without reading the profiles
        tester = type(self.dock.tester)
        with (
            patch.object(tester, "is_running", True),
            patch.object(self.dock.tester, "stop") as stop,
        ):
            self.dock.btn_refresh.click()
        stop.assert_called_once()
        self.scan_profiles.assert_called_once()

    def test_first_scan_with_test(self) -> None:
        """The first scan can be followed by a test."""
        self.file.unlink()
        dock = CatalogDock()
        self.assertFalse(dock.action_test.isEnabled())
        with patch.object(dock.tester, "start") as start:
            dock.btn_first_scan.click()
        self.assertEqual(len(start.call_args.args[0]), 2)
        self.assertIs(dock.pages.currentWidget(), dock.page_catalog)

    def test_unread_folders(self) -> None:
        """What could not be read is reported."""
        self.assertIn("/home/bob", self.dock.lbl_count.toolTip())

    # -- Archive -------------------------------------------------------------

    def lose(self, *names: str) -> None:
        """Refresh the catalog, without these services in the profiles."""
        result = self.scan_profiles.return_value
        for profile in result.profiles:
            profile.services = [s for s in profile.services if s.name not in names]
        self.dock.scan()

    def archived(self) -> list[str]:
        """Names displayed by the archive."""
        tree = self.dock.archive_tab.tree
        return [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]

    def test_archive(self) -> None:
        """The services that disappear are displayed in their tab."""
        tab = self.dock.archive_tab
        self.assertEqual(self.dock.tabs.tabText(1), "Archive")
        self.assertEqual(self.archived(), [])
        # still in the other profile: hidden
        first = self.scan_profiles.return_value.profiles[0]
        services, first.services = first.services, []
        self.dock.scan()
        self.assertEqual(self.archived(), [])
        self.assertEqual(self.dock.tabs.tabText(1), "Archive")
        tab.opt_present.setChecked(True)
        self.assertEqual(self.archived(), ["Ortho"])
        tab.opt_present.setChecked(False)
        self.lose("Ortho")
        self.assertEqual(self.archived(), ["Ortho"])
        self.assertEqual(self.dock.tabs.tabText(1), "Archive (1)")
        tab.tree.setCurrentItem(tab.tree.topLevelItem(0))
        detail = tab.txt_detail.toPlainText()
        self.assertIn("QGIS4/default: Ortho - Connection deleted", detail)
        self.assertIn("key=***", detail)
        self.assertNotIn("abc", tab.tree.topLevelItem(0).toolTip(0))
        tab.txt_search.setText("abc")
        self.assertEqual(self.archived(), [])
        tab.txt_search.setText("ortho")
        self.assertEqual(self.archived(), ["Ortho"])

        # it comes back
        first.services = services
        self.dock.scan()
        self.assertEqual(self.archived(), [])

    def test_archive_actions(self) -> None:
        """The buttons apply to the checked services, and the menu to its line."""
        tab = self.dock.archive_tab
        self.lose("Ortho", "<b>Tiles</b>")
        self.assertEqual(sorted(self.archived()), ["<b>Tiles</b>", "Ortho"])
        self.assertFalse(tab.btn_erase.isEnabled() or tab.btn_add.isEnabled())
        self.assertTrue(tab.btn_restore.isHidden())
        ortho = next(e for e in tab.entries if e.names == ["Ortho"])
        tab.set_checked([ortho], True)
        with patch(
            "WebSerMan.gui.dock_catalog.add_connections", return_value=AddResult()
        ) as add:
            tab.btn_add.click()
        self.assertEqual([e.names for e in add.call_args.args[0]], [["Ortho"]])

        self.settings.allow_deletion = True
        self.dock.on_settings_changed()
        self.assertFalse(tab.btn_restore.isHidden())
        # the folder of the profile does not exist
        self.assertFalse(tab.btn_restore.isEnabled())

        no, yes = QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes
        with patch.object(QMessageBox, "question", return_value=no):
            tab.btn_erase.click()
        self.assertEqual(len(self.archived()), 2)
        tiles = next(e for e in tab.entries if e != ortho)
        erase = next(
            action
            for action in tab.service_menu(tiles).actions()
            if action.text() == "Erase..."
        )
        with patch.object(QMessageBox, "question", return_value=yes):
            erase.trigger()
        self.assertEqual(self.archived(), ["Ortho"])
        with patch.object(QMessageBox, "question", return_value=yes):
            tab.btn_erase.click()
        self.assertEqual(self.archived(), [])

    def test_restore(self) -> None:
        """A restoration is confirmed, and follows the read/write mode."""
        self.lose("Ortho")
        records = self.dock.archive_tab.entries[0].archived
        yes = QMessageBox.StandardButton.Yes
        name = "WebSerMan.gui.dock_catalog.restore_connections"
        with (
            patch(name, return_value=RestoreResult(["Ortho"])) as restore,
            patch.object(QMessageBox, "question", return_value=yes) as question,
        ):
            self.dock.restore_records(records)
            question.assert_not_called()
            self.settings.allow_deletion = True
            self.dock.restore_records(records)
            question.assert_called_once()
        self.assertEqual(restore.call_args.args[0], records)

    def test_archive_failure(self) -> None:
        """What could not be archived is compared again by the next scan."""
        with patch.object(Archive, "add", side_effect=ArchiveError("full")):
            self.lose("Ortho")
        self.assertEqual(self.archived(), [])
        saved = read_catalog(self.file)
        self.assertEqual({record.name for record in saved.waiting}, {"Ortho"})
        self.dock.scan()
        self.assertEqual(self.archived(), ["Ortho"])
        self.assertEqual(self.dock.catalog.waiting, [])

    def test_plugin_archive(self) -> None:
        """Disabling the search in the plugins archives nothing."""
        self.scan_with_plugins()
        self.settings.scan_plugins = False
        self.dock.on_settings_changed()
        self.assertEqual(self.archived(), [])
        waiting = self.dock.catalog.waiting
        self.assertEqual({record.plugin for record in waiting}, {"atlas"})

    def test_archive_without_scan(self) -> None:
        """A new profile displays the archive of the other ones, without a scan."""
        self.lose("Ortho")
        self.file.unlink()
        self.scan_profiles.reset_mock()
        dock = CatalogDock()
        dock.load_if_needed()
        self.assertEqual(dock.archive_tab.tree.topLevelItemCount(), 1)
        with patch(
            "WebSerMan.gui.dock_catalog.add_connections", return_value=AddResult()
        ):
            dock.add_to_profile(dock.archive_tab.entries)
        self.scan_profiles.assert_not_called()

    # -- First scan ----------------------------------------------------------

    def test_first_opening(self) -> None:
        """Without a saved scan, it is proposed but not started."""
        self.file.unlink()
        self.scan_profiles.reset_mock()
        dock = CatalogDock()
        dock.load_if_needed()
        dock.on_settings_changed()
        self.scan_profiles.assert_not_called()
        self.assertIs(dock.pages.currentWidget(), dock.page_first_scan)
        self.assertFalse(dock.btn_export.isEnabled())
        self.assertFalse(self.file.exists())

        dock.btn_first_scan_only.click()
        self.assertIs(dock.pages.currentWidget(), dock.page_catalog)
        self.assertTrue(self.file.exists())

    def test_reopening(self) -> None:
        """The last scan is displayed again without reading the profiles."""
        self.scan_profiles.reset_mock()
        dock = CatalogDock()
        dock.load_if_needed()
        self.scan_profiles.assert_not_called()
        self.assertEqual(dock.export_rows(dock.entries_to_export()), self.export())
        self.assertEqual(dock.lbl_count.text(), self.dock.lbl_count.text())
        self.assertEqual(dock.lbl_count.toolTip(), self.dock.lbl_count.toolTip())

    def test_damaged_file(self) -> None:
        """A damaged file does not block the panel: a new scan is proposed."""
        self.file.write_text("<catalog", encoding="utf-8")
        dock = CatalogDock()
        dock.load_if_needed()
        self.assertIs(dock.pages.currentWidget(), dock.page_first_scan)

    def test_secrets_in_file(self) -> None:
        """The file keeps the complete URLs, the panel hides them once read back."""
        self.assertIn("key=abc", self.file.read_text(encoding="utf-8"))
        dock = CatalogDock()
        dock.load_if_needed()
        self.assertNotIn("abc", str(dock.export_rows(dock.entries_to_export())))
        self.settings.mask_secrets = False
        dock.on_settings_changed()
        self.assertIn("key=abc", str(dock.export_rows(dock.entries_to_export())))

    def test_settings_without_effect(self) -> None:
        """Other QGIS options applied: no new scan."""
        self.scan_profiles.reset_mock()
        self.dock.on_settings_changed()
        self.scan_profiles.assert_not_called()
        self.settings.scan_other_users = True
        self.dock.on_settings_changed()
        self.scan_profiles.assert_called_once_with(other_users=True)


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
