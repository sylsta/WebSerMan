#! python3  # noqa E265

"""Search in the projects, its settings, and what the panel displays.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_projects
"""

# standard library
import os
import shutil
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# PyQGIS
from qgis.core import QgsApplication, QgsProject, QgsRasterLayer, QgsSettings
from qgis.PyQt.QtCore import QPoint, Qt
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QFileDialog
from qgis.testing import start_app, unittest

# project
from tests.unit.test_project_reader import project_xml
from WebSerMan.core import project_scanner
from WebSerMan.core.catalog import Connection
from WebSerMan.core.catalog_file import read_catalog
from WebSerMan.core.connections import find_source
from WebSerMan.core.profile_scanner import ScannedProfile, ScanResult, WebService
from WebSerMan.core.project_reader import CanceledError, read_project
from WebSerMan.core.project_scanner import list_recent_projects, scan_projects
from WebSerMan.core.project_settings import (
    FolderResult,
    ProjectFolder,
    ProjectSettings,
    add_project_folder,
    read_folder_results,
    read_project_settings,
    write_project_settings,
)
from WebSerMan.gui.dlg_delete import DeleteDialog
from WebSerMan.gui.dlg_settings import ConfigOptionsPage
from WebSerMan.gui.dock_catalog import (
    COLUMN_NAME,
    COLUMN_PROJECTS,
    PERHAPS_USED,
    SOURCE_PROJECTS,
    UNUSED,
    USED,
    VIEW_SETTINGS,
    CatalogDock,
)
from WebSerMan.toolbelt.preferences import PlgSettingsStructure

# ############################################################################
# ########## Classes #############
# ################################


class ProjectCase(unittest.TestCase):
    """Temporary folder, where the common settings are also written."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application."""
        super().setUpClass()
        start_app()

    def setUp(self) -> None:
        """Create the folders."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root / "Données é"
        self.data.mkdir()
        patcher = patch(
            "WebSerMan.core.archive.default_folder", return_value=self.root / "common"
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        project_scanner._cache.clear()
        self.settings = ProjectSettings(
            enabled=True, folders=(ProjectFolder(str(self.data)),)
        )

    def write_project(self, name: str, *urls: str) -> Path:
        """Write a project with WMS layers."""
        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        layers = [
            ("wms", "raster", f"Layer {i}", f"layers=a&url={url}")
            for i, url in enumerate(urls)
        ]
        path.write_text(project_xml(layers), encoding="utf-8")
        return path

    def write_recent(self, *paths: str) -> ScannedProfile:
        """Create a profile with recent projects, written by Qt as QGIS does."""
        profile = self.root / "profiles" / "default"
        (profile / "QGIS").mkdir(parents=True, exist_ok=True)
        settings = project_scanner.open_settings(profile / "QGIS" / "QGIS3.ini")
        settings.clear()
        for i, path in enumerate(paths, 1):
            settings.beginGroup(f"UI/recentProjects/{i}")
            settings.setValue("title", "Title")
            settings.setValue("path", path)
            settings.endGroup()
        settings.sync()
        return ScannedProfile("QGIS3", profile)


class TestProjectScanner(ProjectCase):
    """Test which projects are read."""

    def names(self, result) -> list[str]:
        """Names of the projects found."""
        return sorted(project.path.name for project in result.projects)

    def test_real_project(self) -> None:
        """The projects written by this version of QGIS can be read."""
        project = QgsProject()
        project.setTitle("Été")
        project.addMapLayer(
            QgsRasterLayer(
                "type=xyz&url=https://a.org/%7Bz%7D/%7Bx%7D/%7By%7D.png?k%3D1&zmax=9",
                "Fond",
                "wms",
            )
        )
        for name in ("a.qgs", "a.qgz"):
            path = self.data / name
            self.assertTrue(project.write(str(path)))
            title, (layer,) = read_project(path)
            self.assertEqual(title, "Été")
            self.assertEqual(
                (layer.service, layer.url, layer.names, layer.options),
                ("XYZ", "https://a.org/{z}/{x}/{y}.png?k=1", ("Fond",), {"zmax": "9"}),
            )

    def test_folders(self) -> None:
        """The subfolders are read, except the ones ignored and the backups of QGIS."""
        for name in (
            "a.qgs",
            "sub/b.QGS",
            "a.qgs~",
            ".git/c.qgs",
            "old/d.qgs",
            "e.txt",
        ):
            self.write_project(name)
        settings = replace(self.settings, ignored=(".*", "OLD"))
        result = scan_projects(settings, [])
        self.assertEqual(self.names(result), ["a.qgs", "b.QGS"])
        self.assertEqual(result.folders, {str(self.data): FolderResult(2)})

        folder = str(self.data)
        for folders, names in (
            ((ProjectFolder(folder, subfolders=False),), ["a.qgs"]),
            ((ProjectFolder(folder, enabled=False),), []),
            # nested folders: each project is only counted once
            ((ProjectFolder(folder), ProjectFolder(f"{folder}/sub")), None),
        ):
            with self.subTest(folders=folders):
                result = scan_projects(replace(settings, folders=folders), [])
                self.assertEqual(self.names(result), names or self.names(result))
                self.assertEqual(
                    len(result.projects), 2 if names is None else len(names)
                )

    def test_recent(self) -> None:
        """The recent projects of the profiles are read, without the databases."""
        path = self.write_project("a, b.qgs")
        profile = self.write_recent(
            str(path),
            str(self.data / "deleted.qgz"),
            "postgresql://a.org?dbname=gis&project=p",
            "geopackage:/data/a.gpkg?projectName=p",
        )
        self.assertEqual(len(list_recent_projects(profile)), 4)
        settings = ProjectSettings(enabled=True)
        result = scan_projects(settings, [profile])
        self.assertEqual(self.names(result), ["a, b.qgs"])
        self.assertEqual(result.in_database, 2)
        self.assertEqual(result.unread, [])
        self.assertEqual(
            scan_projects(replace(settings, recent=False), [profile]).projects, []
        )

    def test_unchanged(self) -> None:
        """A project is only read again if it changed."""
        path = self.write_project("a.qgs", "https://a.org/wms")
        first = scan_projects(self.settings, []).projects
        module = "WebSerMan.core.project_scanner.read_project"
        with patch(module, side_effect=AssertionError):
            self.assertEqual(scan_projects(self.settings, [], first).projects, first)
            # after a restart of QGIS
            project_scanner._cache.clear()
            self.assertEqual(scan_projects(self.settings, [], first).projects, first)
        self.write_project("a.qgs", "https://b.org/other/wms")
        os.utime(path, (1, 1))
        (project,) = scan_projects(self.settings, [], first).projects
        self.assertEqual(project.layers[0].url, "https://b.org/other/wms")

    def test_not_available(self) -> None:
        """A folder that disappeared keeps its projects, a deleted project does not."""
        path = self.write_project("a.qgs", "https://a.org/wms")
        self.write_project("b.qgs")
        first = scan_projects(self.settings, []).projects
        moved = self.data.rename(self.root / "unplugged")
        result = scan_projects(self.settings, [], first)
        self.assertEqual(self.names(result), ["a.qgs", "b.qgs"])
        self.assertFalse(any(project.available for project in result.projects))
        self.assertEqual(result.folders, {str(self.data): FolderResult(2, False)})

        moved.rename(self.data)
        path.unlink()
        result = scan_projects(self.settings, [], result.projects)
        self.assertEqual(self.names(result), ["b.qgs"])
        self.assertTrue(result.projects[0].available)

        # the user removed the folder from the settings
        result = scan_projects(ProjectSettings(True), [], first)
        self.assertEqual(result.projects, [])

    def test_damaged(self) -> None:
        """A project that can't be read is reported, and keeps its last known content."""
        path = self.write_project("a.qgs", "https://a.org/wms")
        first = scan_projects(self.settings, []).projects
        path.write_text("<qgis>", encoding="utf-8")
        result = scan_projects(self.settings, [], first)
        self.assertEqual(result.unread, [str(path)])
        self.assertEqual(result.projects, [replace(first[0], available=False)])

    def test_not_downloaded(self) -> None:
        """The files that a cloud service did not download are never opened."""
        path = self.write_project("a.qgs", "https://a.org/wms")
        first = scan_projects(self.settings, []).projects
        (self.data / "b.qgz.nextcloud").write_bytes(b" ")
        path.rename(self.data / "a.qgs.nextcloud")
        result = scan_projects(self.settings, [], first)
        self.assertEqual(len(result.not_downloaded), 2)
        self.assertEqual(result.projects, [replace(first[0], available=False)])

        # Windows and macOS: attribute of the file
        for item in self.data.iterdir():
            item.unlink()
        self.write_project("c.qgs")
        with (
            patch.object(project_scanner, "is_online_only", return_value=True),
            patch.object(project_scanner, "read_project", side_effect=AssertionError),
        ):
            result = scan_projects(self.settings, [])
        self.assertEqual(result.not_downloaded, [str(self.data / "c.qgs")])

    def test_stop(self) -> None:
        """A search that was stopped does not start again from the beginning."""
        for name in ("a.qgs", "b.qgs"):
            self.write_project(name)
        done: list[int] = []
        with self.assertRaises(CanceledError):
            scan_projects(self.settings, [], (), lambda: bool(done), done.append)
        self.assertEqual(done, [1])
        with patch.object(
            project_scanner, "read_project", return_value=("", ())
        ) as reader:
            self.assertEqual(len(scan_projects(self.settings, []).projects), 2)
        self.assertEqual(reader.call_count, 1)


class TestProjectSettings(ProjectCase):
    """Test the settings common to all the profiles, and their form."""

    def test_save(self) -> None:
        """The settings are read back, whatever the characters of the paths."""
        self.assertEqual(read_project_settings(), ProjectSettings())
        settings = ProjectSettings(
            True,
            False,
            (ProjectFolder("/é, 😀/a"), ProjectFolder("C:\\b", False, False)),
            ("old",),
        )
        write_project_settings(settings)
        self.assertEqual(read_project_settings(), settings)
        # chosen again from the panel: enabled again, and not repeated
        add_project_folder("C:\\b")
        self.assertEqual(
            read_project_settings().folders,
            (settings.folders[0], ProjectFolder("C:\\b", True, False)),
        )

    def test_form(self) -> None:
        """The form saves what the user chose, and displays the last results."""
        write_project_settings(self.settings)
        page = ConfigOptionsPage(None)
        self.addCleanup(page.deleteLater)
        self.assertTrue(page.opt_projects.isChecked())
        self.assertEqual(page.projects_form(), self.settings)
        self.assertFalse(page.btn_projects_remove.isEnabled())

        with patch.object(QFileDialog, "getExistingDirectory", return_value="/new"):
            page.btn_projects_add.click()
            # already in the list
            page.btn_projects_add.click()
        page.tree_projects.topLevelItem(0).setCheckState(0, Qt.CheckState.Unchecked)
        page.txt_projects_ignored.setText("a, ,b*")
        page.apply()
        settings = read_project_settings()
        self.assertEqual(
            settings.folders,
            (ProjectFolder(str(self.data), False), ProjectFolder("/new")),
        )
        self.assertEqual(settings.ignored, ("a", "b*"))

        page.btn_projects_remove.click()
        page.opt_projects.setChecked(False)
        self.assertFalse(page.tree_projects.isEnabled())
        page.apply()
        settings = read_project_settings()
        self.assertFalse(settings.enabled)
        self.assertEqual(len(settings.folders), 1)


class TestProjectPanel(ProjectCase):
    """Test the panel, with real project files and fake profiles."""

    def setUp(self) -> None:
        """Scan a profile and two projects."""
        super().setUp()
        QgsSettings().remove(VIEW_SETTINGS)
        self.addCleanup(QgsSettings().remove, VIEW_SETTINGS)
        profile = ScannedProfile(
            "QGIS3",
            Path("/p/default"),
            [
                WebService("OGC CSW 2.0.2", "Catalog", "https://csw.org/csw"),
                WebService("WMS/WMTS", "Alone", "https://alone.org/wms"),
                WebService("WMS/WMTS", "Key", "https://key.org/wms?key=1"),
                WebService("WMS/WMTS", "Used", "https://used.org/wms"),
            ],
        )
        self.file = self.root / "WebSerMan" / "scan.xml"
        self.options = PlgSettingsStructure(allow_deletion=True)
        module = "WebSerMan.gui.dock_catalog"
        for target, value in (
            (f"{module}.scan_profiles", ScanResult([profile])),
            (f"{module}.CatalogDock.file_path", self.file),
            (f"{module}.PlgOptionsManager.get_plg_settings", self.options),
        ):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.plan = self.write_project(
            "it's a plan.qgs",
            "https://used.org/wms",
            "https://key.org/wms?key=secret2",
            "https://new.org/wms",
        )
        self.write_project("other.qgs", "https://used.org/wms")
        write_project_settings(self.settings)
        self.dock = CatalogDock()
        self.addCleanup(self.dock.deleteLater)
        self.scan()

    def scan(self) -> None:
        """Scan, and wait for the projects."""
        self.dock.scan()
        self.wait()

    def wait(self) -> None:
        """Wait for the end of the search."""
        for _ in range(500):
            if self.dock.search is None:
                return
            QTest.qWait(10)
        self.fail("the search is not finished")

    def shown(self) -> dict[str, str]:
        """Text of the column of the projects, by name of service."""
        return {
            item.text(COLUMN_NAME): item.text(COLUMN_PROJECTS)
            for items in self.dock.items.values()
            for item in items
        }

    def entry(self, server: str):
        """Service of a server, with a connection if there are several ones."""
        found = [e for e in self.dock.catalog.entries if e.server == server]
        return max(found, key=lambda item: len(item.connections))

    def select(self, entry) -> None:
        """Select a service of the list."""
        item = self.dock.items[entry.service, entry.url][0]
        self.dock.tree.setCurrentItem(item)

    def test_column(self) -> None:
        """The number of projects is displayed, with the doubts and what is unknown."""
        self.assertFalse(self.dock.tree.isColumnHidden(COLUMN_PROJECTS))
        self.assertEqual(
            self.shown(),
            {
                "Catalog": "-",
                "Alone": "0",
                "Key": "1 ?",
                "Used": "2",
                # named as their layer: they have no connection
                "Layer 1": "1",
                "Layer 2": "1",
            },
        )
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("none"))
        self.dock.tree.header().setSortIndicator(
            COLUMN_PROJECTS, Qt.SortOrder.AscendingOrder
        )
        root = self.dock.tree.invisibleRootItem()
        texts = [root.child(i).text(COLUMN_PROJECTS) for i in range(root.childCount())]
        self.assertEqual(texts, ["-", "0", "1 ?", "1", "1", "2"])

    def test_filters(self) -> None:
        """The filters separate the services used, unused and to check."""
        for combobox, data, servers in (
            (self.dock.cbb_usage, USED, {"key.org", "new.org", "used.org"}),
            (self.dock.cbb_usage, PERHAPS_USED, {"key.org"}),
            # the catalog is not there: nothing is known about it
            (self.dock.cbb_usage, UNUSED, {"alone.org"}),
            (self.dock.cbb_source, SOURCE_PROJECTS, {"key.org", "new.org"}),
        ):
            with self.subTest(data=data):
                self.dock.reset_filters()
                combobox.setCurrentIndex(combobox.findData(data))
                self.assertEqual(
                    {entry.server for entry in self.dock.displayed_entries}, servers
                )
        self.dock.reset_filters()
        self.dock.txt_search.setText("other.qgs")
        self.assertEqual(len(self.dock.displayed_entries), 1)

    def test_detail(self) -> None:
        """The detail lists the projects, hides the keys, and opens them."""
        self.select(self.entry("key.org"))
        text = self.dock.txt_detail.toPlainText()
        self.assertIn("it's a plan.qgs", text)
        self.assertIn("key=***", text)
        self.assertNotIn("secret2", self.dock.txt_detail.toHtml())

        self.select(self.entry("alone.org"))
        self.assertIn("In none of the projects", self.dock.txt_detail.toPlainText())

        opened: list[str] = []
        self.dock.project_requested.connect(opened.append)
        self.select(self.entry("used.org"))
        viewport = self.dock.txt_detail.viewport()
        self.dock.resize(500, 900)
        self.dock.show()
        QTest.qWait(50)
        links = [
            QPoint(x, y)
            for y in range(0, viewport.height(), 5)
            for x in range(0, viewport.width(), 10)
            if self.dock.txt_detail.anchorAt(QPoint(x, y))
        ]
        self.assertTrue(links)
        QTest.mouseDClick(viewport, Qt.MouseButton.LeftButton, pos=links[0])
        self.dock.close()
        self.assertEqual(opened, [str(self.plan)])

    def test_file(self) -> None:
        """The projects are in the file of the scan, with the complete URLs."""
        catalog = read_catalog(self.file)
        self.assertEqual(catalog.projects, self.dock.catalog.projects)
        self.assertEqual(
            [(entry.service, entry.url) for entry in catalog.entries],
            [(entry.service, entry.url) for entry in self.dock.catalog.entries],
        )
        self.assertIn("secret2", self.file.read_text(encoding="utf-8"))
        self.assertEqual(read_folder_results(), {str(self.data): FolderResult(2)})

    def test_only_in_projects(self) -> None:
        """A service of a project can be copied, but not deleted nor archived."""
        entry = self.entry("new.org")
        self.assertEqual(find_source(entry)[1]["url"], "https://new.org/wms")
        self.dock.set_checked([entry], True)
        self.assertFalse(self.dock.btn_delete.isEnabled())
        self.assertTrue(self.dock.btn_add.isEnabled())

        self.plan.unlink()
        self.scan()
        self.assertNotIn("new.org", {e.server for e in self.dock.catalog.entries})
        self.assertEqual(self.dock.archive_tab.entries, [])

    def test_disable(self) -> None:
        """Without the option, nothing about the projects is displayed."""
        write_project_settings(replace(self.settings, enabled=False))
        self.dock.cbb_usage.setCurrentIndex(self.dock.cbb_usage.findData(USED))
        self.dock.on_settings_changed()
        self.wait()
        self.assertTrue(self.dock.tree.isColumnHidden(COLUMN_PROJECTS))
        self.assertTrue(self.dock.cbb_usage.isHidden())
        self.assertEqual(len(self.dock.displayed_entries), 4)
        self.assertNotIn("Projects", self.dock.export_header())

    def test_add_folder(self) -> None:
        """A folder chosen from the panel is scanned at once."""
        other = self.root / "other"
        other.mkdir()
        shutil.move(str(self.data / "other.qgs"), other / "other.qgs")
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(other)):
            self.dock.action_folder.trigger()
        self.wait()
        self.assertEqual(len(self.dock.catalog.projects), 2)
        self.assertEqual(len(read_project_settings().folders), 2)

    def test_stop(self) -> None:
        """A search that is stopped changes nothing."""
        before = self.dock.catalog.projects
        self.dock.scan()
        self.dock.refresh_or_stop()
        self.assertFalse(self.dock.is_busy)
        self.assertEqual(self.dock.catalog.projects, before)
        QgsApplication.taskManager().cancelAll()

    def test_export(self) -> None:
        """The projects have a column in the exported files."""
        self.assertEqual(self.dock.export_header()[-1], "Projects")
        (row,) = self.dock.export_rows([self.entry("used.org")])
        self.assertEqual(row[-1], "it's a plan.qgs, other.qgs")

    def test_deletion(self) -> None:
        """The projects that use the connections checked are listed before a deletion."""
        project = self.dock.catalog.projects[0]
        targets = [
            ("WMS/WMTS", Connection(name, "https://a.org", "QGIS3/default", Path("/p")))
            for name in ("a", "b")
        ]
        dialog = DeleteDialog(
            targets, str, Path("/b"), None, (), {id(targets[0][1]): [project]}
        )
        self.addCleanup(dialog.deleteLater)
        self.assertFalse(dialog.lbl_projects.isHidden())
        self.assertIn(project.path.name, dialog.lbl_projects.text())
        dialog.tree.topLevelItem(0).setCheckState(0, Qt.CheckState.Unchecked)
        self.assertTrue(dialog.lbl_projects.isHidden())


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
