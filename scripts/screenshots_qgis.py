#! python3  # noqa: E265

"""Take the screenshots of WebSerMan. This script runs inside QGIS.

It is started by screenshots.py ("qgis --code"), never by hand, and does nothing in
another profile than the throw-away one prepared for it.

A picture is a method of the Studio class registered with @shot: it brings the plugin to
the wanted state, then calls one of the save_* methods. A picture that fails is reported,
and does not stop the next ones.
"""

# standard
import json
import os
import time
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from xml.sax.saxutils import escape

# PyQGIS
from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QPoint, QRect, QSettings, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPalette
from qgis.PyQt.QtWidgets import QApplication, QWidget
from qgis.utils import iface, plugins

# project
from WebSerMan.core import archive, archive_record
from WebSerMan.core.archive import Archive, ArchiveSettings
from WebSerMan.core.archive_record import ArchivedService
from WebSerMan.core.availability import Availability
from WebSerMan.core.project_settings import (
    FolderResult,
    ProjectFolder,
    ProjectSettings,
    write_project_settings,
)
from WebSerMan.core.service_layers import WMS, Content, Layer
from WebSerMan.gui.dlg_layers import LayersDialog
from WebSerMan.gui.layer_loader import LayerLoader
from WebSerMan.toolbelt import PlgOptionsManager

# ############################################################################
# ########## Globals ###############
# ##################################

ORDER: dict = json.loads(os.environ.get("WEBSERMAN_SCREENSHOTS", "{}"))
# height of the title drawn above a window: the one of the system is not in the picture
TITLE_HEIGHT: int = 30
# file of the last scan displayed by the confirmation of a deletion
EXAMPLE_FILE: Path = Path(
    "/home/camille/.local/share/QGIS/QGIS3/profiles/default/WebSerMan/scan.xml"
)
# default folder of the archive displayed by the settings
EXAMPLE_ARCHIVE: Path = Path("/home/camille/.local/share/QGIS/WebSerMan")
# folder of the invented projects, as displayed
EXAMPLE_PROJECTS: Path = Path("/home/camille") / "Documents"
# pictures, in the order of the methods
SHOTS: list[tuple[str, Callable]] = []

# ############################################################################
# ########## Functions #############
# ##################################


def shot(name: str) -> Callable:
    """Register a method of Studio as the picture of this name."""

    def register(method: Callable) -> Callable:
        SHOTS.append((name, method))
        return method

    return register


def pump(seconds: float = 0.5) -> None:
    """Let QGIS draw its windows."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def text(french: str, english: str) -> str:
    """Choose an invented name: English for every language but French."""
    return french if ORDER["language"] == "fr" else english


def invented_profiles() -> dict[tuple[str, str], dict[str, str]]:
    """Settings of the invented profiles, by QGIS version and profile name.

    Nothing is requested from these servers: the plugin only lists the URLs.
    """
    wms = "connections/ows/items/wms/connections/items/{}/url"
    wfs = "connections/ows/items/wfs/connections/items/{}/url"
    common = {
        wms.format("Géoplateforme WMS"): "https://data.geopf.fr/wms-r/wms?SERVICE=WMS",
        wms.format("Géoplateforme WMTS"): "https://data.geopf.fr/wmts?SERVICE=WMTS",
        wfs.format("Géoplateforme WFS"): "https://data.geopf.fr/wfs/ows",
        "connections/xyz/items/OpenStreetMap/url": (
            "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        ),
        wms.format(text("Serveur du projet", "Project server")): (
            "https://camille:password@wms.example.org/ows?apikey=0123456789"
        ),
    }
    return {
        ("QGIS3", "default"): common,
        ("QGIS3", text("terrain", "fieldwork")): {
            wms.format(text("Photos aériennes", "Aerial photos")): (
                "https://data.geopf.fr/wms-r/wms"
            ),
            f"connections/vector-tile/items/{text('Plan', 'Basemap')}/url": (
                "https://tiles.example.org/{z}/{x}/{y}.pbf?key=0123456789"
            ),
        },
        ("QGIS4", "default"): {
            **common,
            "connections/stac/items/Earth Search/url": (
                "https://earth-search.aws.element84.com/v1"
            ),
            f"MetaSearch/{text('Catalogue régional', 'Regional catalog')}/url": (
                "https://csw.example.org/csw"
            ),
        },
    }


def write_profiles(folder: Path) -> list[tuple[str, Path]]:
    """Write the invented profiles.

    :param folder: folder created for them
    :type folder: Path

    :return: what the plugin scans instead of the profiles of the user
    :rtype: list[tuple[str, Path]]
    """
    for (application, name), values in invented_profiles().items():
        file = folder / application / "profiles" / name / "QGIS" / f"{application}.ini"
        settings = QSettings(str(file), QSettings.Format.IniFormat)
        if hasattr(settings, "setIniCodec"):
            # Qt5 only, see WebSerMan/core/profile_scanner.py
            settings.setIniCodec("UTF-8")
        for key, value in values.items():
            settings.setValue(key, value)
        settings.sync()
    # plugin that is only read, never loaded
    plugin = folder / "QGIS3" / "profiles" / "default" / "python" / "plugins" / "atlas"
    plugin.mkdir(parents=True)
    title = text("Atlas des forêts", "Forest atlas")
    (plugin / "metadata.txt").write_text(
        f"[general]\nname={title}\nversion=1.4.0\n", encoding="utf-8"
    )
    layers = {
        text("Relief ombré", "Hillshade"): "https://tiles.atlas.test/{z}/{x}/{y}.png",
        text("Forêts anciennes", "Ancient forests"): "https://forest.atlas.test/wfs",
        "Orthos": "https://data.geopf.fr/wms-r/wms",
        text("Communes", "Towns"): "https://{server}.atlas.test/wms",
    }
    (plugin / "layers.json").write_text(
        json.dumps([{"name": name, "url": url} for name, url in layers.items()]),
        encoding="utf-8",
    )
    return [
        (application, folder / application / "profiles")
        for application in ("QGIS3", "QGIS4")
    ]


def write_projects(folder: Path) -> None:
    """Write invented projects, with the layers that QGIS would save in them.

    :param folder: folder created for them
    :type folder: Path
    """
    folder.mkdir(parents=True, exist_ok=True)
    basemap = (
        "wms",
        text("Plan IGN", "IGN map"),
        "contextualWMSLegend=0&layers=PLAN&url=https://data.geopf.fr/wmts?SERVICE%3DWMTS",
    )
    server = (
        "wms",
        text("Parcelles", "Parcels"),
        "layers=parcels&url=https://camille:password@wms.example.org/ows"
        "?apikey%3D9876543210",
    )
    osm = (
        "wms",
        "OpenStreetMap",
        "type=xyz&url=https://tile.openstreetmap.org/%7Bz%7D/%7Bx%7D/%7By%7D.png&zmax=19",
    )
    river = (
        "WFS",
        text("Cours d'eau", "Rivers"),
        "typename='rivers' url='https://rivers.example.org/wfs'",
    )
    for name, title, layers in (
        (
            text("inventaire_2026", "inventory_2026"),
            text("Inventaire 2026", "Inventory 2026"),
            (basemap, server, osm),
        ),
        (text("randonnées", "hikes"), "", (basemap, river)),
        (text("zones_humides", "wetlands"), "", (basemap, osm)),
    ):
        content = "".join(
            f"<maplayer><datasource>{escape(source)}</datasource>"
            f"<layername>{escape(layer)}</layername><provider>{provider}</provider>"
            "</maplayer>"
            for provider, layer, source in layers
        )
        (folder / f"{name}.qgs").write_text(
            f"<qgis><title>{title}</title><projectlayers>{content}</projectlayers></qgis>",
            encoding="utf-8",
        )


def write_archives() -> None:
    """Archive invented services, from this computer and from the one of a colleague."""
    seen = datetime.now(timezone.utc) - timedelta(days=1)

    def record(
        service: str, name: str, url: str, reason: str, profile: str, **plugin: str
    ) -> ArchivedService:
        path = f"/home/camille/{profile}"
        return ArchivedService(
            service, name, url, profile, path, seen, reason=reason, **plugin
        )

    folder = archive.default_folder()
    Archive(ArchiveSettings(folder, "camille")).add(
        [
            record(
                "WMS/WMTS",
                text("Cadastre du projet", "Project cadastre"),
                "https://camille:password@old.example.org/wms?apikey=0123456789",
                archive_record.PROFILE_DELETED,
                text("QGIS3/ancien", "QGIS3/old"),
            ),
            record(
                "XYZ",
                text("Carte ancienne", "Old map"),
                "https://tiles.atlas.test/old/{z}/{x}/{y}.png",
                archive_record.PLUGIN_CHANGED,
                "QGIS3/default",
                plugin=text("Atlas des forêts", "Forest atlas"),
                version="1.3.0",
                file="atlas/layers.json",
            ),
            record(
                "WFS/OGC API Features",
                text("Sentiers", "Trails"),
                "https://trails.example.org/wfs",
                archive_record.DELETED_HERE,
                "QGIS4/default",
            ),
        ]
    )
    with (
        patch.object(archive, "_machine", return_value=b"colleague"),
        patch.object(archive.QSysInfo, "machineHostName", return_value="bureau-alex"),
    ):
        Archive(ArchiveSettings(folder, "Alex")).add(
            [
                record(
                    "WMS/WMTS",
                    text("Zones humides", "Wetlands"),
                    "https://wetlands.example.org/wms",
                    archive_record.CONNECTION_DELETED,
                    "QGIS3/default",
                )
            ]
        )


# ############################################################################
# ########## Classes ###############
# ##################################


class Studio:
    """The windows to show, and the camera."""

    def __init__(self) -> None:
        """Constructor."""
        self.taken: list[str] = []
        self.failed: list[tuple[str, str]] = []
        self.finished = False
        self.current = "start"
        self.main = iface.mainWindow()
        self.plugin = plugins["WebSerMan"]
        self.dock = self.plugin.dock_catalog

    # -- Camera --------------------------------------------------------------

    @staticmethod
    def photograph(widget: QWidget) -> QImage:
        """Take the picture of a widget, hidden parts included.

        The density is the one asked, whatever the one of the screen.
        """
        scale = ORDER["scale"]
        image = QImage(widget.size() * scale, QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(scale)
        image.fill(widget.palette().color(QPalette.ColorRole.Window))
        widget.render(image)
        return image

    def photograph_main(self) -> QImage:
        """Take the picture of QGIS, at the size asked."""
        size = QSize(*ORDER["size"])
        self.main.setFixedSize(size)
        iface.messageBar().clearWidgets()
        pump()
        if self.main.size() != size:
            raise RuntimeError("the screen is too small for QGIS, see --hidden")
        return self.photograph(self.main)

    def save(self, image: QImage) -> None:
        """Write the current picture."""
        name = f"{self.current}.png"
        if not image.save(str(Path(ORDER["out"]) / name)):
            raise OSError(f"{name} can't be written")
        self.taken.append(name)

    def save_panel(self) -> None:
        """Take the panel alone."""
        pump()
        self.save(self.photograph(self.dock))

    def save_window(self, opening: Callable, size: tuple[int, int]) -> None:
        """Take a modal window, then close it without saving anything.

        :param opening: function that opens the window and waits until it is closed: the \
        picture is taken by a timer
        :param size: size of the window
        """
        errors: list[Exception] = []
        done: list[bool] = []

        def look() -> None:
            window = QApplication.activeModalWidget()
            if window is None or done:
                return
            done.append(True)
            try:
                window.resize(*size)
                pump()
                inside = self.photograph(window)
                scale = ORDER["scale"]
                image = QImage(
                    QSize(window.width(), window.height() + TITLE_HEIGHT) * scale,
                    QImage.Format.Format_RGB32,
                )
                image.setDevicePixelRatio(scale)
                palette = window.palette()
                image.fill(palette.color(QPalette.ColorRole.Window).darker(112))
                painter = QPainter(image)
                painter.setPen(palette.color(QPalette.ColorRole.WindowText))
                painter.setFont(window.font())
                painter.drawText(
                    QRect(0, 0, window.width(), TITLE_HEIGHT),
                    Qt.AlignmentFlag.AlignCenter,
                    window.windowTitle(),
                )
                painter.drawImage(QPoint(0, TITLE_HEIGHT), inside)
                painter.end()
                self.save(image)
            except Exception as err:
                errors.append(err)
            finally:
                window.reject()

        timer = QTimer()
        timer.timeout.connect(look)
        timer.start(500)
        try:
            opening()
        finally:
            timer.stop()
        if errors:
            raise errors[0]
        if not done:
            raise RuntimeError("the window did not open")

    # -- States --------------------------------------------------------------

    def open_panel(self, scanned: bool = True) -> None:
        """Display the panel without filter, scanned if asked."""
        if not self.dock.isUserVisible():
            self.plugin.action_catalog.trigger()
        self.main.resizeDocks([self.dock], [480], Qt.Orientation.Horizontal)
        self.dock.tabs.setCurrentIndex(0)
        if scanned:
            self.dock.scan()
            self.dock.reset_filters()
            self.dock.btn_filters.setChecked(False)
            self.dock.cbb_group.setCurrentIndex(0)
        pump()

    def wait(self) -> None:
        """Wait for the end of the search in the plugins and in the projects."""
        for _ in range(20):
            if self.dock.search is None:
                return
            pump()
        raise RuntimeError("the search is not finished")

    @contextmanager
    def projects_read(self) -> Iterator[None]:
        """Display the panel with the services used in the invented projects."""
        folder = Path(ORDER["data"]) / "projects"
        write_projects(folder)
        write_project_settings(
            ProjectSettings(enabled=True, folders=(ProjectFolder(str(folder)),))
        )
        try:
            self.open_panel()
            self.wait()
            # not the folder of the throw-away files
            shown = EXAMPLE_PROJECTS / text("projets", "projects")
            self.dock.set_projects(
                [
                    replace(project, path=shown / project.path.name)
                    for project in self.dock.catalog.projects
                ]
            )
            self.dock.refresh()
            yield
        finally:
            write_project_settings(ProjectSettings())
            self.dock.on_settings_changed()

    def invent_states(self) -> None:
        """Display states of the services, without any request."""
        for service in self.dock.displayed_entries:
            state = Availability("available", 200)
            if service.server == "wms.example.org":
                state = Availability("authentication", 401)
            elif service.server == "csw.example.org":
                state = Availability("error", 404)
            elif service.server == "tiles.example.org":
                state = Availability("timeout")
            self.dock.on_tested((service.service, service.url), state)

    def check(self, name: str) -> None:
        """Check a service of the list."""
        for items in self.dock.items.values():
            if name in items[0].text(0):
                items[0].setCheckState(0, Qt.CheckState.Checked)

    def select(self, name: str) -> None:
        """Select a service of the list."""
        for i in range(self.dock.tree.topLevelItemCount()):
            group = self.dock.tree.topLevelItem(i)
            for j in range(group.childCount()):
                if name in group.child(j).text(0):
                    self.dock.tree.setCurrentItem(group.child(j))
                    return
        raise RuntimeError(f"service not found: {name}")

    # -- Pictures ------------------------------------------------------------

    @shot("first-scan")
    def first_scan(self) -> None:
        """Panel before any scan."""
        self.open_panel(scanned=False)
        self.save_panel()

    @shot("menu")
    def menu(self) -> None:
        """Menu of the plugin, drawn over QGIS."""
        self.dock.setUserVisible(False)
        image = self.photograph_main()
        menu = iface.pluginMenu()
        entry = next(
            action
            for action in menu.actions()
            if action.menu() and self.plugin.action_catalog in action.menu().actions()
        )
        menu_bar = self.main.menuBar()
        title = menu_bar.actionGeometry(menu.menuAction())
        position = menu_bar.mapTo(self.main, title.bottomLeft())
        painter = QPainter(image)
        # not opened: the menus of some systems are not drawn by Qt once opened
        for widget, selected in ((menu, entry), (entry.menu(), None)):
            widget.ensurePolished()
            widget.resize(widget.sizeHint())
            widget.setActiveAction(selected)
            pump(0.2)
            painter.drawImage(position, self.photograph(widget))
            painter.setPen(QColor(0, 0, 0, 90))
            painter.drawRect(QRect(position, widget.size()))
            if selected is not None:
                position += widget.actionGeometry(entry).topRight()
        painter.end()
        menu.hide()
        entry.menu().hide()
        # the top left corner, down to the end of the menus
        scale = ORDER["scale"]
        self.save(image.copy(QRect(QPoint(0, 0), QSize(900, 330) * scale)))

    @shot("catalog")
    def catalog(self) -> None:
        """QGIS with the panel, grouped by server."""
        self.open_panel()
        self.invent_states()
        self.select("Géoplateforme WMS")
        self.save(self.photograph_main())

    @shot("filters")
    def filters(self) -> None:
        """Panel with a search, grouped by profile."""
        self.open_panel()
        self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("profile"))
        self.dock.txt_search.setText("geopf")
        self.dock.btn_filters.setChecked(True)
        self.dock.cbb_type.setCurrentIndex(self.dock.cbb_type.findData("WMS/WMTS"))
        self.select("Géoplateforme WMS")
        self.save_panel()

    @shot("secrets")
    def secrets(self) -> None:
        """Hidden password and key."""
        self.open_panel()
        self.select(text("Serveur du projet", "Project server"))
        self.save_panel()

    @shot("delete")
    def delete(self) -> None:
        """Confirmation of a deletion, which is then cancelled."""
        PlgOptionsManager.set_value_from_key("allow_deletion", True)
        with self.projects_read():
            for name in ("Géoplateforme WMTS", "OpenStreetMap"):
                self.check(name)
            # not the folder of the throw-away profile
            with patch.object(self.dock, "file_path", return_value=EXAMPLE_FILE):
                self.save_window(
                    lambda: self.dock.delete_entries(self.dock.checked_entries()),
                    (760, 440),
                )

    @shot("checked")
    def checked(self) -> None:
        """Panel in read/write mode, with checked services."""
        self.open_panel()
        PlgOptionsManager.set_value_from_key("allow_deletion", True)
        self.dock.on_settings_changed()
        for name in ("Géoplateforme WMTS", "OpenStreetMap"):
            self.check(name)
        self.save_panel()
        self.dock.uncheck_all()
        PlgOptionsManager.set_value_from_key("allow_deletion", False)
        self.dock.on_settings_changed()

    @shot("context-menu")
    def context_menu(self) -> None:
        """Menu of a service, drawn over the panel."""
        self.open_panel()
        self.select("OpenStreetMap")
        item = self.dock.tree.currentItem()
        entry = self.dock.current_entry()
        menu = self.dock.service_menu(entry)
        menu.ensurePolished()
        menu.resize(menu.sizeHint())
        pump(0.2)
        image = self.photograph(self.dock)
        viewport = self.dock.tree.viewport()
        line = self.dock.tree.visualItemRect(item)
        position = viewport.mapTo(self.dock, QPoint(180, line.center().y()))
        painter = QPainter(image)
        painter.drawImage(position, self.photograph(menu))
        painter.setPen(QColor(0, 0, 0, 90))
        painter.drawRect(QRect(position, menu.size()))
        painter.end()
        menu.deleteLater()
        self.save(image)

    @shot("layers")
    def layers(self) -> None:
        """Layers of a service. The list is invented: nothing is sent to the server."""
        self.open_panel()
        self.select("Géoplateforme WMS")
        entry = self.dock.current_entry()

        def start(loader: LayerLoader, _: str) -> None:
            crs = {code: code for code in ("EPSG:2154", "EPSG:3857", "EPSG:4326")}
            groups = {
                text("Photographies", "Pictures"): (
                    ("ORTHO", text("Orthophotographies", "Orthophotos")),
                    ("ORTHO.IRC", text("Infrarouge", "Infrared")),
                ),
                text("Cartes", "Maps"): (
                    ("PLAN", "Plan"),
                    ("ADMIN", text("Limites administratives", "Boundaries")),
                    ("CADASTRE", text("Parcelles cadastrales", "Land parcels")),
                ),
            }
            layers = [
                Layer(WMS, name, title, "", (group,), crs, ("image/png", "image/jpeg"))
                for group, items in groups.items()
                for name, title in items
            ]
            loader.loaded.emit(None, Content(layers))

        def show(dialog: LayersDialog) -> None:
            dialog.tree.expandAll()
            for name in ("ORTHO", "ADMIN"):
                (item,) = dialog.tree.findItems(
                    name, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive, 1
                )
                item.setCheckState(0, Qt.CheckState.Checked)
            exec_window(dialog)

        exec_window = LayersDialog.exec
        with (
            patch.object(LayerLoader, "start", start),
            patch.object(LayersDialog, "exec", show),
        ):
            self.save_window(lambda: self.dock.add_to_project(entry), (640, 480))

    @shot("plugins")
    def plugins(self) -> None:
        """Services of the plugins, grouped by plugin."""
        PlgOptionsManager.set_value_from_key("scan_plugins", True)
        try:
            self.open_panel()
            self.wait()
            self.dock.cbb_group.setCurrentIndex(self.dock.cbb_group.findData("plugin"))
            self.dock.btn_filters.setChecked(True)
            self.dock.cbb_source.setCurrentIndex(
                self.dock.cbb_source.findData("plugins")
            )
            self.select(text("Forêts anciennes", "Ancient forests"))
            self.save_panel()
        finally:
            PlgOptionsManager.set_value_from_key("scan_plugins", False)
            self.dock.on_settings_changed()

    @shot("projects")
    def projects(self) -> None:
        """Services used in the projects."""
        with self.projects_read():
            self.dock.uncheck_all()
            self.select("Géoplateforme WMTS")
            # wide enough for all the columns, and down to the list of the projects
            self.main.resizeDocks([self.dock], [620], Qt.Orientation.Horizontal)
            sizes = self.dock.splitter.sizes()
            self.dock.splitter.setSizes([sum(sizes) // 2] * 2)
            pump()
            detail = self.dock.txt_detail.verticalScrollBar()
            detail.setValue(detail.maximum())
            self.save_panel()
            self.dock.splitter.setSizes(sizes)

    @shot("archive")
    def archive(self) -> None:
        """Tab of the services that disappeared."""
        write_archives()
        self.open_panel()
        PlgOptionsManager.set_value_from_key("allow_deletion", True)
        self.dock.on_settings_changed()
        self.dock.tabs.setCurrentIndex(1)
        tab = self.dock.archive_tab
        name = text("Cadastre du projet", "Project cadastre")
        tab.tree.setCurrentItem(tab.tree.findItems(name, Qt.MatchFlag.MatchExactly)[0])
        self.save_panel()
        PlgOptionsManager.set_value_from_key("allow_deletion", False)
        self.dock.on_settings_changed()

    @shot("settings")
    def settings(self) -> None:
        """Page of the plugin in the QGIS options."""
        folders = [
            str(EXAMPLE_PROJECTS / text("projets", "projects")),
            text("/media/partage/cartes", "/media/share/maps"),
        ]
        module = "WebSerMan.gui.dlg_settings"
        # not the folders of the throw-away profile
        with (
            patch(f"{module}.default_folder", return_value=EXAMPLE_ARCHIVE),
            patch(
                f"{module}.read_project_settings",
                return_value=ProjectSettings(
                    enabled=True, folders=tuple(map(ProjectFolder, folders))
                ),
            ),
            patch(
                f"{module}.read_folder_results",
                return_value={
                    folders[0]: FolderResult(3),
                    folders[1]: FolderResult(12, False),
                },
            ),
        ):
            self.save_window(self.plugin.open_settings, (860, 960))

    # -- Run -----------------------------------------------------------------

    def run(self) -> None:
        """Take every picture asked."""
        iface.newProject(False)
        self.main.showNormal()
        only = [word.lower() for word in ORDER["only"]]
        shots = [
            (name, method)
            for name, method in SHOTS
            if not only or any(word in name for word in only)
        ]
        if not shots:
            names = ", ".join(name for name, _ in SHOTS)
            self.failed.append((" ".join(only), f"unknown, the pictures are: {names}"))
        for name, method in shots:
            self.current = name
            try:
                method(self)
            except Exception as err:
                traceback.print_exc()
                self.failed.append((name, f"{type(err).__name__}: {err}"))

    def write_report(self) -> None:
        """Tell screenshots.py what was taken."""
        Path(ORDER["report"]).write_text(
            json.dumps(
                {
                    "taken": self.taken,
                    "failed": self.failed,
                    "finished": self.finished,
                }
            ),
            encoding="utf-8",
        )


# ############################################################################
# ########## Main ##################
# ##################################


def start() -> None:
    """Take the pictures, then leave QGIS."""
    try:
        studio = Studio()
        data = Path(ORDER["data"])
        # The only functions that list what to scan and where the archive is: the files of
        # the user are neither read nor changed.
        with (
            patch(
                "WebSerMan.core.profile_scanner.list_profile_roots",
                return_value=write_profiles(data),
            ),
            patch.object(archive, "default_folder", return_value=data / "archive"),
        ):
            archive.write_archive_settings(ArchiveSettings(None, "camille"))
            studio.run()
        studio.finished = True
        studio.write_report()
    except Exception:
        traceback.print_exc()
    finally:
        # at once: the profile is thrown away, there is nothing to save
        os._exit(0)


if ORDER and Path(QgsApplication.qgisSettingsDirPath()).resolve() == Path(
    ORDER["profile"]
):
    # once QGIS is displayed
    QTimer.singleShot(4000, start)
else:
    print("screenshots_qgis.py must be started by screenshots.py")
