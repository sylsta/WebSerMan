#! python3  # noqa: E265

"""Panel that displays the catalog of the web services found in the QGIS profiles."""

# standard
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import quote, unquote

# PyQGIS
from qgis.core import Qgis, QgsApplication, QgsSettings
from qgis.gui import QgsDockWidget
from qgis.PyQt import uic
from qgis.PyQt.QtCore import (
    QCollator,
    QDateTime,
    QEvent,
    QLocale,
    QObject,
    QPoint,
    Qt,
    pyqtSignal,
)
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QAction,
    QFileDialog,
    QHeaderView,
    QMenu,
    QMessageBox,
    QTreeWidgetItem,
    QWidget,
)

# project
from WebSerMan.__about__ import __icon_path__, __title__
from WebSerMan.core.archive import Archive, ArchiveError, read_archive_settings
from WebSerMan.core.archive_compare import (
    compare_connections,
    compare_sources,
    known_connections,
    known_sources,
)
from WebSerMan.core.archive_record import (
    DELETED_HERE,
    ArchivedService,
    connection_record,
)
from WebSerMan.core.availability import Availability
from WebSerMan.core.catalog import (
    SERVICE_LABELS,
    CatalogEntry,
    Connection,
    Project,
    build_catalog,
    matches,
)
from WebSerMan.core.catalog_file import Catalog, read_catalog, write_catalog
from WebSerMan.core.connections import (
    BackupError,
    add_connections,
    can_be_layer,
    delete_connections,
    find_source,
    layer_uri,
    restore_connections,
)
from WebSerMan.core.export import to_csv, to_markdown
from WebSerMan.core.export_xml import to_qgis_xml
from WebSerMan.core.layer_uris import LayerSource
from WebSerMan.core.plugin_scanner import PluginScan
from WebSerMan.core.plugin_task import PluginTask
from WebSerMan.core.profile_scanner import ScanResult, scan_profiles
from WebSerMan.core.project_scanner import ProjectScan
from WebSerMan.core.project_settings import (
    ProjectSettings,
    add_project_folder,
    read_project_settings,
    write_folder_results,
)
from WebSerMan.core.project_task import ProjectTask
from WebSerMan.core.project_usage import attach_projects, is_traceable
from WebSerMan.core.secrets import mask_secrets
from WebSerMan.core.service_layers import LISTED_SERVICES
from WebSerMan.gui.dlg_delete import DeleteDialog
from WebSerMan.gui.dlg_layers import LayersDialog, confirm_secrets
from WebSerMan.gui.labels import (
    STATE_AVAILABLE,
    STATE_DENIED,
    STATE_ERROR,
    STATE_NOT_TESTED,
    STATE_WARNING,
    availability_group,
    availability_icon,
    availability_label,
    service_label,
)
from WebSerMan.gui.name_column import NameDelegate, fit_name_column
from WebSerMan.gui.online_help import open_help
from WebSerMan.gui.service_tester import ServiceTester
from WebSerMan.gui.wdg_archive import ArchiveTab
from WebSerMan.toolbelt import PlgLogger, PlgOptionsManager

# columns of the list
COLUMN_NAME, COLUMN_TYPE, COLUMN_STATE, COLUMN_COUNT, COLUMN_PROFILES = range(5)
# displayed before the profiles, if the user enabled the search in the projects
COLUMN_PROJECTS: int = 5

# data of the item of the profile filter that follows the active profile. Not a possible
# label of profile: they contain a "/".
ACTIVE_PROFILE: str = "active"
# data of the items of the source filter, and of the grouping by plugin
SOURCE_CONNECTIONS: str = "connections"
SOURCE_PLUGINS: str = "plugins"
SOURCE_TO_CHECK: str = "to_check"
SOURCE_PROJECTS: str = "projects"
GROUP_PLUGIN: str = "plugin"
# data of the items of the filter by use in the projects
USED: str = "used"
UNUSED: str = "unused"
PERHAPS_USED: str = "perhaps"

# default width of the columns, in pixels. The one of the services is the smallest width:
# this column takes all the space available.
COLUMN_WIDTHS: dict[int, int] = {
    COLUMN_NAME: 145,
    COLUMN_TYPE: 70,
    COLUMN_STATE: 80,
    COLUMN_COUNT: 60,
    COLUMN_PROFILES: 65,
    COLUMN_PROJECTS: 60,
}
# settings that keep the look of the panel from one session to the next
VIEW_SETTINGS: str = f"{__title__}/panel"

# files and folders listed by a tooltip, which has to stay in the screen
MAX_LINES: int = 20

# ############################################################################
# ########## Classes ###############
# ##################################


class ServiceItem(QTreeWidgetItem):
    """Line of a service in the list, sorted as the user reads it."""

    # follows the language of QGIS: "École" is before "Forêt"
    collator = QCollator()
    collator.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def __lt__(self, other: QTreeWidgetItem) -> bool:
        """Compare the texts of the sorted column, then the names if they are equal."""
        sort_column = self.treeWidget().sortColumn()
        if sort_column in (COLUMN_COUNT, COLUMN_PROJECTS):
            # as numbers: 9 is before 10
            counts = [
                item.data(sort_column, Qt.ItemDataRole.UserRole)
                for item in (self, other)
            ]
            if counts[0] != counts[1]:
                return counts[0] < counts[1]
        for column in (sort_column, COLUMN_NAME):
            if order := self.collator.compare(self.text(column), other.text(column)):
                return order < 0
        return False


class CatalogDock(QgsDockWidget):
    """Dockable panel: list of the unique services, search, detail and export.

    It saves the last scan to its own file. The profiles are only read, except when the
    user asks to add or delete the services that they checked.
    """

    # the user asks for the settings of the plugin
    settings_requested = pyqtSignal()
    # layers to add to the project: list of LayerSource
    layers_requested = pyqtSignal(list)
    # path of a project to open
    project_requested = pyqtSignal(str)
    # connections of the active profile were added or deleted
    connections_changed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Constructor. The last scan is read when the panel is opened, not here.

        :param parent: QGIS main window
        :type parent: QWidget | None
        """
        super().__init__(parent)
        self.log = PlgLogger().log
        uic.loadUi(Path(__file__).parent / f"{Path(__file__).stem}.ui", self)

        self.setWindowIcon(QIcon(str(__icon_path__)))

        # last scan, None as long as there is none
        self.catalog: Catalog | None = None
        self.displayed_entries: list[CatalogEntry] = []
        self.mask_secrets: bool = True
        # state of the tested services and time of the test, until QGIS is closed. The key
        # is the type and the complete URL.
        self.states: dict[tuple[str, str], tuple[Availability, QDateTime]] = {}
        # services waiting for the result of their test
        self.pending: set[tuple[str, str]] = set()
        # items of the list by service: several if the list is grouped by profile
        self.items: dict[tuple[str, str], list[QTreeWidgetItem]] = {}

        # search in progress in the plugins, then in the projects
        self.search: PluginTask | ProjectTask | None = None
        self.read_projects: int = 0
        # settings used by the last scan
        self.project_settings = ProjectSettings()

        # services checked in the list, even if they are hidden by a filter
        self.checked: set[tuple[str, str]] = set()

        # -- Actions
        self.refresh_texts = (self.btn_refresh.text(), self.btn_refresh.toolTip())
        self.btn_refresh.setIcon(QgsApplication.getThemeIcon("mActionRefresh.svg"))
        self.btn_refresh.clicked.connect(self.refresh_or_stop)
        refresh_menu = QMenu(self.btn_refresh)
        self.action_scan = refresh_menu.addAction(self.tr("Read the profiles only"))
        self.action_scan.triggered.connect(lambda: self.scan())
        self.action_test = refresh_menu.addAction(self.tr("Test only"))
        self.action_test.setEnabled(False)
        self.action_test.triggered.connect(self.test_only)
        refresh_menu.addSeparator()
        self.action_folder = refresh_menu.addAction(
            self.tr("Add a folder of projects...")
        )
        self.action_folder.triggered.connect(self.choose_project_folder)
        self.btn_refresh.setMenu(refresh_menu)

        self.btn_first_scan.clicked.connect(self.scan_and_test)
        self.btn_first_scan_only.clicked.connect(lambda: self.scan())

        self.tester = ServiceTester(self)
        self.tester.tested.connect(self.on_tested)
        self.tester.finished.connect(self.on_test_finished)

        self.btn_settings.setIcon(QgsApplication.getThemeIcon("mActionOptions.svg"))
        self.btn_settings.clicked.connect(self.settings_requested)
        self.btn_help.setIcon(QgsApplication.getThemeIcon("mActionHelpContents.svg"))
        # without the "checked" argument of the signal
        self.btn_help.clicked.connect(lambda: open_help())

        self.action_copy = QAction(
            QgsApplication.getThemeIcon("mActionEditCopy.svg"),
            self.btn_copy.text(),
            self,
        )
        self.action_copy.setToolTip(self.btn_copy.toolTip())
        self.action_copy.setEnabled(False)
        self.action_copy.triggered.connect(lambda: self.copy_url(self.current_entry()))
        self.btn_copy.setDefaultAction(self.action_copy)
        self.tree.customContextMenuRequested.connect(self.open_context_menu)

        export_menu = QMenu(self.btn_export)
        self.fill_export_menu(export_menu, self.entries_to_export)
        self.btn_export.setMenu(export_menu)
        self.btn_export.setEnabled(False)
        self.btn_export.setIcon(QgsApplication.getThemeIcon("mActionFileSaveAs.svg"))

        # services checked
        self.btn_add.setIcon(QgsApplication.getThemeIcon("symbologyAdd.svg"))
        self.btn_add.clicked.connect(
            lambda: self.add_to_profile(self.checked_entries())
        )
        self.btn_delete.setIcon(
            QgsApplication.getThemeIcon("mActionDeleteSelected.svg")
        )
        self.btn_delete.clicked.connect(
            lambda: self.delete_entries(self.checked_entries())
        )
        self.btn_check.setIcon(QgsApplication.getThemeIcon("mActionSelectAll.svg"))
        self.btn_check.clicked.connect(self.check_displayed)
        self.btn_uncheck.setIcon(QgsApplication.getThemeIcon("mActionDeselectAll.svg"))
        self.btn_uncheck.clicked.connect(self.uncheck_all)

        # -- Filters. The data of an item is what is compared, its text is translated.
        self.cbb_group.addItem(self.tr("Server"), "server")
        self.cbb_group.addItem(self.tr("Type"), "type")
        self.cbb_group.addItem(self.tr("Profile"), "profile")
        self.cbb_group.addItem(self.tr("None"), "none")
        self.cbb_usage.addItem(self.tr("All services"), None)
        self.cbb_usage.addItem(self.tr("Used in projects"), USED)
        self.cbb_usage.addItem(self.tr("Perhaps used: to check"), PERHAPS_USED)
        self.cbb_usage.addItem(self.tr("In none of the projects read"), UNUSED)
        self.cbb_state.addItem(self.tr("All states"), None)
        self.cbb_state.addItem(self.tr("Available"), STATE_AVAILABLE)
        self.cbb_state.addItem(self.tr("Access denied"), STATE_DENIED)
        self.cbb_state.addItem(self.tr("Unexpected replies"), STATE_WARNING)
        self.cbb_state.addItem(self.tr("Errors"), STATE_ERROR)
        self.cbb_state.addItem(self.tr("Not tested"), STATE_NOT_TESTED)
        # The first item of each list disables the filter. The titles are the ones of the
        # lists, displayed when they are folded.
        self.filters = {
            self.cbb_type: self.lbl_type,
            self.cbb_profile: self.lbl_profile,
            self.cbb_source: self.lbl_source,
            self.cbb_usage: self.lbl_usage,
            self.cbb_state: self.lbl_state,
        }
        self.btn_filters.setIcon(QgsApplication.getThemeIcon("mActionFilter2.svg"))
        self.btn_reset.setIcon(QgsApplication.getThemeIcon("mIconClearText.svg"))
        self.btn_reset.clicked.connect(self.reset_filters)

        # -- List
        header = self.tree.header()
        # The user changes the width of the other columns, and the one of the services takes
        # what remains. The "Stretch" mode of Qt is not used: it has no minimum width, so
        # the names would disappear in a narrow panel.
        header.setStretchLastSection(False)
        header.moveSection(COLUMN_PROJECTS, COLUMN_PROFILES)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COLUMN_NAME, QHeaderView.ResizeMode.Fixed)
        self.tree.setItemDelegateForColumn(COLUMN_NAME, NameDelegate(self.tree))
        # the default one wastes the width of the names
        self.tree.setIndentation(12)
        # The sorting of QTreeWidget is not used: it would also move the groups, and the
        # services during a test.
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        self.tree.itemChanged.connect(self.on_item_changed)
        self.tree.currentItemChanged.connect(self.update_detail)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 1)

        # -- Archive. The settings and the help are common to both tabs.
        self.tabs.setCornerWidget(self.corner)
        self.archive_tab = ArchiveTab(self.displayed_url, self.fill_export_menu, self)
        self.archive_tab.add_requested.connect(self.add_to_profile)
        self.archive_tab.restore_requested.connect(self.restore_records)
        self.archive_tab.erased.connect(self.refresh_archive)
        self.archive_tab.count_changed.connect(self.show_archive_count)
        self.tabs.addTab(self.archive_tab, self.tr("Archive"))
        # it may have been changed by another computer
        self.tabs.currentChanged.connect(self.refresh_archive)

        # -- Look of the last session, before the signals that save it
        self.restore_view()
        self.txt_search.textChanged.connect(self.update_tree)
        for combobox in (*self.filters, self.cbb_group):
            combobox.currentIndexChanged.connect(self.update_tree)
        self.cbb_group.currentIndexChanged.connect(self.save_group)
        self.btn_filters.toggled.connect(self.show_filters)
        header.sortIndicatorChanged.connect(self.sort_services)
        header.sortIndicatorChanged.connect(self.save_sort)
        header.sectionResized.connect(self.on_column_resized)
        self.tree.viewport().installEventFilter(self)
        self.txt_detail.viewport().installEventFilter(self)
        self.update_filters()

    # -- Look of the panel ---------------------------------------------------

    def restore_view(self) -> None:
        """Restore the columns, the sorting, the grouping and the folded filters.

        The filters themselves are not restored: they would hide services without the user
        noticing it. A value that is not valid is replaced by the default one.
        """
        settings = QgsSettings()
        settings.beginGroup(VIEW_SETTINGS)
        header = self.tree.header()
        for column, width in COLUMN_WIDTHS.items():
            if column != COLUMN_NAME:
                width = self._number(settings.value(f"width_{column}"), width)
            header.resizeSection(column, max(width, header.minimumSectionSize()))
        column = self._number(settings.value("sort_column"), COLUMN_NAME)
        descending = self._number(settings.value("sort_descending"), 0)
        header.setSortIndicator(
            column if column in COLUMN_WIDTHS else COLUMN_NAME,
            Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder,
        )
        # the grouping by plugin is restored once it is in the list
        index = self.cbb_group.findData(settings.value("group"))
        self.cbb_group.setCurrentIndex(max(index, 0))
        unfolded = bool(self._number(settings.value("filters_unfolded"), 0))
        self.btn_filters.setChecked(unfolded)
        self.filters_box.setVisible(unfolded)
        settings.endGroup()

    @staticmethod
    def _number(value: object, default: int) -> int:
        """Read a number of the settings: Qt returns a text or a number."""
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def save_view(key: str, value: int | str) -> None:
        """Save a part of the look of the panel, in the active profile."""
        QgsSettings().setValue(f"{VIEW_SETTINGS}/{key}", value)

    def save_group(self) -> None:
        """Save the grouping chosen by the user."""
        self.save_view("group", self.cbb_group.currentData())

    def save_sort(self, column: int, order: Qt.SortOrder) -> None:
        """Save the sorting chosen by the user."""
        self.save_view("sort_column", column)
        self.save_view("sort_descending", int(order == Qt.SortOrder.DescendingOrder))

    def show_filters(self, visible: bool) -> None:
        """Unfold or fold the lists of the filters, which stay active."""
        self.filters_box.setVisible(visible)
        self.save_view("filters_unfolded", int(visible))

    def on_column_resized(self, column: int, _: int, width: int) -> None:
        """Save the width of a column, and give the remaining space to the services."""
        if column != COLUMN_NAME:
            self.save_view(f"width_{column}", width)
            self.fit_name_column()

    def fit_name_column(self) -> None:
        """Give all the space that the other columns do not use to the services."""
        fit_name_column(self.tree, COLUMN_WIDTHS[COLUMN_NAME])

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Adapt the columns to the width of the list, and open the projects. Called by Qt."""
        if watched is self.txt_detail.viewport():
            if event.type() == QEvent.Type.MouseButtonDblClick:
                link = self.txt_detail.anchorAt(event.pos())
                if link:
                    self.project_requested.emit(unquote(link))
                    return True
        elif event.type() == QEvent.Type.Resize:
            self.fit_name_column()
        return super().eventFilter(watched, event)

    # -- Data ----------------------------------------------------------------

    @staticmethod
    def file_path() -> Path:
        """File that keeps the last scan, in the folder of the active profile."""
        return Path(QgsApplication.qgisSettingsDirPath()) / __title__ / "scan.xml"

    def scan(self, then_test: bool = False) -> None:
        """Read the QGIS profiles, save the result and refresh the whole panel.

        If the user enabled it, the plugins then the projects are read in the background.
        Meanwhile, the panel displays what the previous search found in them.

        :param then_test: test the services displayed, once everything is read
        :type then_test: bool
        """
        settings = PlgOptionsManager.get_plg_settings()
        self.project_settings = read_project_settings()
        with_projects = self.project_settings.enabled
        self.stop_search()
        sources = [
            source
            for entry in (self.catalog.entries if self.catalog else [])
            for source in entry.sources
            if settings.scan_plugins
        ]

        QgsApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = scan_profiles(other_users=settings.scan_other_users)
            unread = [str(path) for path in result.denied_paths]
            for profile in result.profiles:
                unread.extend(str(path) for path in profile.unreadable_files)
            comparison = compare_connections(known_connections(self.catalog), result)
            waiting = comparison.waiting
            if settings.scan_plugins:
                # the other ones are displayed until the end of the new search
                waiting += [
                    record
                    for record in (self.catalog.waiting if self.catalog else [])
                    if record.file
                ]
            else:
                # the option was disabled: this is not a deletion
                waiting += known_sources(self.catalog)
            previous = self.catalog
            plugins_date = previous.plugins_date if previous else None
            self.catalog = Catalog(
                date=datetime.now().astimezone(),
                entries=build_catalog(result.profiles, sources),
                profile_count=len(result.profiles),
                unread=unread,
                other_users=settings.scan_other_users,
                plugins=settings.scan_plugins,
                plugins_date=plugins_date,
                waiting=waiting,
                with_projects=with_projects,
            )
            if with_projects and previous is not None:
                self.catalog.not_downloaded = previous.not_downloaded
                self.catalog.in_database = previous.in_database
                self.set_projects(previous.projects)
        finally:
            QgsApplication.restoreOverrideCursor()

        self.mask_secrets = settings.mask_secrets
        self.archive(comparison.lost)
        self.save()
        if settings.scan_plugins:
            self.start_search(result, then_test)
        elif with_projects:
            self.start_project_search(result, then_test)
        self.refresh()
        if then_test and self.search is None:
            self.test_displayed()

    def set_projects(self, projects: list[Project]) -> None:
        """Replace the projects of the catalog.

        :param projects: projects read
        :type projects: list[Project]
        """
        self.catalog.projects = projects
        self.catalog.entries = attach_projects(self.catalog.entries, projects)

    def start_search(self, scan: ScanResult, then_test: bool) -> None:
        """Search for services in the plugins, in the background.

        :param scan: profiles that contain the plugins
        :type scan: ScanResult
        :param then_test: test the services displayed at the end
        :type then_test: bool
        """
        self.search = PluginTask(scan.profiles)
        self.search.scanned.connect(
            lambda result: self.on_plugins_scanned(result, then_test, scan)
        )
        self.show_running(True)
        QgsApplication.taskManager().addTask(self.search)

    def stop_search(self) -> None:
        """Stop the search in progress: what is displayed does not change."""
        if self.search is None:
            return
        search, self.search = self.search, None
        search.scanned.disconnect()
        search.cancel()
        self.show_running(self.tester.is_running)

    def on_plugins_scanned(
        self, result: PluginScan | None, then_test: bool, scan: ScanResult
    ) -> None:
        """Add the services of the plugins to the catalog.

        :param result: result of the search, None if it was stopped or if it failed
        :type result: PluginScan | None
        :param then_test: test the services displayed
        :type then_test: bool
        :param scan: profiles that contain the plugins
        :type scan: ScanResult
        """
        search, self.search = self.search, None
        self.show_running(self.tester.is_running)
        if result is None:
            if search.error is not None:
                self.log(
                    message=self.tr("The search in the plugins failed: {}").format(
                        repr(search.error)
                    ),
                    log_level=Qgis.MessageLevel.Warning,
                    push=True,
                )
                if self.catalog.with_projects:
                    self.start_project_search(scan, then_test)
            self.update_count()
            return
        comparison = compare_sources(
            known_sources(self.catalog), scan.profiles, scan.denied_paths, result
        )
        self.catalog.waiting = [
            record for record in self.catalog.waiting if not record.file
        ] + comparison.waiting
        self.catalog.plugins_date = datetime.now().astimezone()
        self.catalog.entries = attach_projects(
            build_catalog(search.profiles, result.sources), self.catalog.projects
        )
        self.archive(comparison.lost)
        self.catalog.unread = [
            *self.catalog.unread,
            *(path for path in result.unread if path not in self.catalog.unread),
        ]
        self.save()
        if self.catalog.with_projects:
            self.start_project_search(scan, then_test)
        self.refresh()
        if then_test and self.search is None:
            self.test_displayed()

    def start_project_search(self, scan: ScanResult, then_test: bool) -> None:
        """Search for services in the projects, in the background.

        :param scan: profiles that contain the recent projects
        :type scan: ScanResult
        :param then_test: test the services displayed at the end
        :type then_test: bool
        """
        self.read_projects = 0
        self.search = ProjectTask(
            self.project_settings, scan.profiles, self.catalog.projects
        )
        self.search.scanned.connect(
            lambda result: self.on_projects_scanned(result, then_test)
        )
        self.search.progressed.connect(self.on_project_progress)
        self.show_running(True)
        QgsApplication.taskManager().addTask(self.search)

    def on_project_progress(self, count: int) -> None:
        """Display the number of projects read so far."""
        self.read_projects = count
        self.update_count()

    def on_projects_scanned(self, result: ProjectScan | None, then_test: bool) -> None:
        """Add the projects to the services that they use.

        Nothing is archived: a service that is only in a deleted project was not saved by
        the user, and a connection is not lost because no project uses it any more.

        :param result: result of the search, None if it was stopped or if it failed
        :type result: ProjectScan | None
        :param then_test: test the services displayed
        :type then_test: bool
        """
        search, self.search = self.search, None
        self.show_running(self.tester.is_running)
        if result is None:
            if search.error is not None:
                self.log(
                    message=self.tr("The search in the projects failed: {}").format(
                        repr(search.error)
                    ),
                    log_level=Qgis.MessageLevel.Warning,
                    push=True,
                )
            self.update_count()
            return
        self.set_projects(result.projects)
        self.catalog.not_downloaded = result.not_downloaded
        self.catalog.in_database = result.in_database
        self.catalog.unread = list(
            dict.fromkeys([*self.catalog.unread, *result.unread])
        )
        try:
            write_folder_results(result.folders)
        except OSError as err:
            # only displayed by the settings
            self.log(message=repr(err), log_level=Qgis.MessageLevel.Warning)
        self.save()
        self.refresh()
        if then_test:
            self.test_displayed()

    def choose_project_folder(self) -> None:
        """Add a folder to the ones where the projects are searched, then scan it."""
        folder = QFileDialog.getExistingDirectory(self, self.tr("Folder of projects"))
        if not folder:
            return
        try:
            add_project_folder(folder)
        except OSError as err:
            text = self.tr("The folder could not be added: {}")
            self._report([text.format(err)], Qgis.MessageLevel.Critical)
            return
        self.scan()

    def archive(self, records: list[ArchivedService]) -> None:
        """Archive the services that disappeared, before the scan is saved.

        :param records: services that disappeared
        :type records: list[ArchivedService]
        """
        if not records:
            return
        try:
            count = Archive(read_archive_settings()).add(records)
        except ArchiveError as err:
            # not lost: the next scan compares them again
            self.catalog.waiting += records
            self.log(
                message=self.tr("The archive could not be written: {}").format(err),
                log_level=Qgis.MessageLevel.Warning,
                push=True,
            )
            return
        if count:
            self._report([self.tr("Services added to the archive: {}.").format(count)])

    def refresh_archive(self) -> None:
        """Display the archive, as it is now."""
        settings = PlgOptionsManager.get_plg_settings()
        self.mask_secrets = settings.mask_secrets
        # a service that is only left in a project may still have to be restored
        entries = [
            entry
            for entry in (self.catalog.entries if self.catalog else [])
            if not entry.only_in_projects
        ]
        self.archive_tab.refresh(entries, settings.allow_deletion)

    def show_archive_count(self, count: int) -> None:
        """Display the number of services of the archive on its tab."""
        text = self.tr("Archive ({})").format(count) if count else self.tr("Archive")
        self.tabs.setTabText(self.tabs.indexOf(self.archive_tab), text)

    def save(self) -> None:
        """Save the scan, with the complete URLs."""
        try:
            write_catalog(self.file_path(), self.catalog)
        except OSError as err:
            # the panel stays usable until QGIS is closed
            self.log(
                message=self.tr("The scan could not be saved: {}").format(err),
                log_level=Qgis.MessageLevel.Warning,
                push=True,
            )

    def load_if_needed(self) -> None:
        """Display the last scan the first time that the panel is opened.

        Nothing is scanned here: without a saved scan, the panel proposes to do it.
        """
        if self.catalog is not None:
            return
        try:
            self.catalog = read_catalog(self.file_path())
        except (OSError, ValueError) as err:
            self.log(
                message=self.tr("The last scan could not be read: {}").format(err),
                log_level=Qgis.MessageLevel.Warning,
                push=True,
            )
        if self.catalog is None:
            # the archive is common to all the profiles: it may not be empty
            self.refresh_archive()
            return
        self.mask_secrets = PlgOptionsManager.get_plg_settings().mask_secrets
        self.project_settings = read_project_settings()
        self.refresh()

    def on_settings_changed(self) -> None:
        """Apply the new settings, if the panel displays a scan."""
        if self.catalog is None:
            self.refresh_archive()
            return
        settings = PlgOptionsManager.get_plg_settings()
        self.mask_secrets = settings.mask_secrets
        project_settings = read_project_settings()
        # the folders do not matter as long as the search is disabled
        projects_changed = (
            project_settings.enabled or self.catalog.with_projects
        ) and project_settings != self.project_settings
        if projects_changed or (self.catalog.other_users, self.catalog.plugins) != (
            settings.scan_other_users,
            settings.scan_plugins,
        ):
            self.scan()
        else:
            self.refresh()

    def refresh(self) -> None:
        """Display the catalog, after a scan or a change of settings."""
        self.pages.setCurrentWidget(self.page_catalog)
        self.btn_export.setEnabled(True)
        self.action_test.setEnabled(not self.is_busy)
        self.btn_delete.setVisible(PlgOptionsManager.get_plg_settings().allow_deletion)

        # keep the choice of the user, if still possible
        entries = self.catalog.entries
        self.checked &= {(entry.service, entry.url) for entry in entries}
        self._fill_filter(
            self.cbb_type,
            self.tr("All types"),
            {entry.service: service_label(entry.service) for entry in entries},
        )
        self._fill_filter(
            self.cbb_profile,
            self.tr("All profiles"),
            {profile: profile for entry in entries for profile in entry.profiles},
            {ACTIVE_PROFILE: self.tr("Active profile")},
        )
        self.show_source_filter(self.catalog.plugins, self.catalog.with_projects)
        self.show_plugin_group(self.catalog.plugins)
        self.lbl_usage.setVisible(self.catalog.with_projects)
        self.cbb_usage.setVisible(self.catalog.with_projects)
        if not self.catalog.with_projects:
            self.cbb_usage.blockSignals(True)
            self.cbb_usage.setCurrentIndex(0)
            self.cbb_usage.blockSignals(False)
        self.tree.setColumnHidden(COLUMN_PROJECTS, not self.catalog.with_projects)
        self.fit_name_column()
        self.update_tree()
        self.refresh_archive()

    def show_source_filter(self, plugins: bool, projects: bool) -> None:
        """Display the source filter, if there are services outside the connections.

        :param plugins: the plugins are searched
        :type plugins: bool
        :param projects: the projects are searched
        :type projects: bool
        """
        current = self.cbb_source.currentData()
        self.cbb_source.blockSignals(True)
        self.cbb_source.clear()
        self.cbb_source.addItem(self.tr("All sources"), None)
        self.cbb_source.addItem(self.tr("Connections"), SOURCE_CONNECTIONS)
        if plugins:
            self.cbb_source.addItem(self.tr("Plugins"), SOURCE_PLUGINS)
            self.cbb_source.addItem(self.tr("Plugins: URLs to check"), SOURCE_TO_CHECK)
        if projects:
            self.cbb_source.addItem(self.tr("Only in projects"), SOURCE_PROJECTS)
        self.cbb_source.setCurrentIndex(max(self.cbb_source.findData(current), 0))
        self.cbb_source.blockSignals(False)
        self.lbl_source.setVisible(plugins or projects)
        self.cbb_source.setVisible(plugins or projects)

    def show_plugin_group(self, visible: bool) -> None:
        """Add the grouping by plugin, or remove it.

        :param visible: False if the user did not enable the search in the plugins
        :type visible: bool
        """
        index = self.cbb_group.findData(GROUP_PLUGIN)
        self.cbb_group.blockSignals(True)
        if visible and index == -1:
            # before "None"
            index = self.cbb_group.count() - 1
            self.cbb_group.insertItem(index, self.tr("Plugin"), GROUP_PLUGIN)
            if QgsSettings().value(f"{VIEW_SETTINGS}/group") == GROUP_PLUGIN:
                self.cbb_group.setCurrentIndex(index)
        elif not visible and index != -1:
            if self.cbb_group.currentIndex() == index:
                self.cbb_group.setCurrentIndex(0)
            self.cbb_group.removeItem(index)
        self.cbb_group.blockSignals(False)

    def reset_filters(self) -> None:
        """Clear the search and disable all the filters."""
        widgets = (self.txt_search, *self.filters)
        for widget in widgets:
            widget.blockSignals(True)
        self.txt_search.clear()
        for combobox in self.filters:
            combobox.setCurrentIndex(0)
        for widget in widgets:
            widget.blockSignals(False)
        self.update_tree()

    def update_filters(self) -> None:
        """Display the number of active filters: they may be folded."""
        active = [combobox for combobox in self.filters if combobox.currentIndex() > 0]
        self.btn_filters.setText(
            self.tr("Filters ({})").format(len(active))
            if active
            else self.tr("Filters")
        )
        lines = [
            self.tr("{}: {}").format(
                self.filters[combobox].text(), combobox.currentText()
            )
            for combobox in active
        ]
        self.btn_filters.setToolTip(
            "<br>".join(map(escape, lines))
            or self.tr("Display or hide the filters: type, profile, state...")
        )
        self.btn_reset.setVisible(bool(active or self.txt_search.text()))
        # useless as long as nothing is tested
        self.cbb_state.setEnabled(
            bool(self.states or self.pending or self.cbb_state.currentIndex() > 0)
        )
        self.cbb_state.setToolTip(
            ""
            if self.cbb_state.isEnabled()
            else self.tr("Available once the services have been tested")
        )

    @staticmethod
    def _fill_filter(
        combobox,
        all_label: str,
        values: dict[str, str],
        first_values: dict[str, str] | None = None,
    ) -> None:
        """Fill the list of a filter, without triggering it.

        :param all_label: text of the first item, which disables the filter
        :param values: data and text of the other items
        :param first_values: data and text of the items displayed before them
        """
        current = combobox.currentData()
        combobox.blockSignals(True)
        combobox.clear()
        combobox.addItem(all_label, None)
        for data, text in (first_values or {}).items():
            combobox.addItem(text, data)
        for data, text in sorted(values.items(), key=lambda item: item[1].casefold()):
            combobox.addItem(text, data)
        combobox.setCurrentIndex(max(combobox.findData(current), 0))
        combobox.blockSignals(False)

    def displayed_url(self, url: str) -> str:
        """Hide the secrets of a URL, unless the user disabled it."""
        return mask_secrets(url) if self.mask_secrets else url

    # -- List ----------------------------------------------------------------

    def update_tree(self) -> None:
        """Fill the list, according to the search, the filters and the grouping."""
        self.update_filters()
        if self.catalog is None:
            return
        service = self.cbb_type.currentData()
        profile = self.cbb_profile.currentData()
        search = self.txt_search.text()
        self.displayed_entries = [
            entry
            for entry in self.catalog.entries
            if (service is None or entry.service == service)
            and (profile is None or self._profiles(entry, profile))
            and self._has_source(entry)
            and self._has_usage(entry)
            and self._has_state(entry)
            and matches(entry, search, self.displayed_url(entry.url))
        ]

        groups: dict[str, list[CatalogEntry]] = {}
        for entry in self.displayed_entries:
            for group in self._groups(entry, profile):
                groups.setdefault(group, []).append(entry)

        selected = self.current_entry()
        selected_item: QTreeWidgetItem | None = None
        self.tree.blockSignals(True)
        self.tree.clear()
        self.items.clear()
        # without groups, the services are directly at the top of the list
        flat = self.cbb_group.currentData() == "none"
        self.tree.setRootIsDecorated(not flat)
        for group in sorted(groups, key=str.casefold):
            if flat:
                group_item = self.tree.invisibleRootItem()
            else:
                group_item = QTreeWidgetItem([f"{group} ({len(groups[group])})"])
                font = group_item.font(0)
                font.setBold(True)
                group_item.setFont(0, font)
                group_item.setToolTip(0, group)
                self.tree.addTopLevelItem(group_item)
                group_item.setFirstColumnSpanned(True)
            for entry in groups[group]:
                key = (entry.service, entry.url)
                item = ServiceItem(
                    [
                        ", ".join(entry.names),
                        service_label(entry.service),
                        "",
                        str(entry.count),
                        ", ".join(entry.profiles),
                    ]
                )
                item.setData(COLUMN_COUNT, Qt.ItemDataRole.UserRole, entry.count)
                self.show_projects(item, entry)
                item.setData(0, Qt.ItemDataRole.UserRole, entry)
                name, url = item.text(COLUMN_NAME), self.displayed_url(entry.url)
                item.setToolTip(COLUMN_NAME, f"{escape(name)}<br>{escape(url)}")
                item.setToolTip(COLUMN_TYPE, item.text(COLUMN_TYPE))
                item.setTextAlignment(COLUMN_COUNT, Qt.AlignmentFlag.AlignCenter)
                self._show_checked(item, key in self.checked)
                self.items.setdefault(key, []).append(item)
                self.update_state(item)
                item.setToolTip(COLUMN_PROFILES, escape("\n".join(entry.profiles)))
                group_item.addChild(item)
                if selected_item is None and self._same_service(entry, selected):
                    selected_item = item
        self.sort_services()
        self._show_group_boxes()
        self.tree.expandAll()
        self.tree.blockSignals(False)

        # with the signals: also updates the detail
        self.tree.setCurrentItem(selected_item)
        self.update_detail()
        self.update_count()
        self.update_checked()

    def sort_services(self) -> None:
        """Sort the services by the column clicked by the user.

        They are sorted in each group: the groups stay in alphabetical order.
        """
        order = self.tree.header().sortIndicatorOrder()
        if self.cbb_group.currentData() == "none":
            parents = [self.tree.invisibleRootItem()]
        else:
            count = self.tree.topLevelItemCount()
            parents = [self.tree.topLevelItem(i) for i in range(count)]
        for parent in parents:
            parent.sortChildren(self.tree.sortColumn(), order)

    @staticmethod
    def _show_checked(item: QTreeWidgetItem, checked: bool) -> None:
        """Check or uncheck the box of a service."""
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        item.setCheckState(COLUMN_NAME, state)

    def on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        """Remember the services checked by the user.

        :param item: line that has just changed
        :type item: QTreeWidgetItem
        :param column: column that has just changed
        :type column: int
        """
        # the signal is also emitted when the state of a service is displayed
        if column != COLUMN_NAME:
            return
        entry = item.data(COLUMN_NAME, Qt.ItemDataRole.UserRole)
        checked = item.checkState(COLUMN_NAME) == Qt.CheckState.Checked
        self.set_checked(
            self.group_entries(item) if entry is None else [entry], checked
        )

    def set_checked(self, entries: list[CatalogEntry], checked: bool) -> None:
        """Check or uncheck services, and display it.

        :param entries: services, displayed or not
        :type entries: list[CatalogEntry]
        :param checked: False to uncheck them
        :type checked: bool
        """
        keys = {(entry.service, entry.url) for entry in entries}
        if checked:
            self.checked |= keys
        else:
            self.checked -= keys
        self.tree.blockSignals(True)
        for key in keys:
            # the same service may be repeated in other groups
            for item in self.items.get(key, []):
                self._show_checked(item, checked)
        self._show_group_boxes()
        self.tree.blockSignals(False)
        self.update_checked()

    @staticmethod
    def group_entries(group_item: QTreeWidgetItem) -> list[CatalogEntry]:
        """Services displayed in a group."""
        children = map(group_item.child, range(group_item.childCount()))
        return [child.data(COLUMN_NAME, Qt.ItemDataRole.UserRole) for child in children]

    def _show_group_boxes(self) -> None:
        """Check the box of the groups, partially if only some services are checked."""
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            entries = self.group_entries(item)
            # without groups, the services themselves are at the top
            if not entries:
                continue
            count = sum((entry.service, entry.url) in self.checked for entry in entries)
            if count == 0:
                state = Qt.CheckState.Unchecked
            elif count == len(entries):
                state = Qt.CheckState.Checked
            else:
                state = Qt.CheckState.PartiallyChecked
            item.setCheckState(COLUMN_NAME, state)

    def check_displayed(self) -> None:
        """Check all the services displayed in the list."""
        self.set_checked(self.displayed_entries, True)

    def uncheck_all(self) -> None:
        """Uncheck all the services, even the ones hidden by the filters."""
        self.set_checked(self.checked_entries(), False)

    def hidden_checked(self) -> list[CatalogEntry]:
        """Get the services that are checked, but hidden by the filters."""
        displayed = {(entry.service, entry.url) for entry in self.displayed_entries}
        return [
            entry
            for entry in self.checked_entries()
            if (entry.service, entry.url) not in displayed
        ]

    def update_checked(self) -> None:
        """Display the number of services checked, and what can be done with them."""
        text = self.tr("Checked: {}").format(len(self.checked))
        if hidden := len(self.hidden_checked()):
            text = self.tr("Checked: {} ({} hidden)").format(len(self.checked), hidden)
        self.lbl_checked.setText(text)
        for button in (self.btn_add, self.btn_uncheck):
            button.setEnabled(bool(self.checked))
        # nothing is ever changed in the plugins
        self.btn_delete.setEnabled(
            any(entry.connections for entry in self.checked_entries())
        )
        self.action_test.setText(
            self.tr("Test only (checked: {})").format(len(self.checked))
            if self.checked
            else self.tr("Test only")
        )

    def checked_entries(self) -> list[CatalogEntry]:
        """Get the services checked, even the ones hidden by the filters."""
        return [
            entry
            for entry in self.catalog.entries
            if (entry.service, entry.url) in self.checked
        ]

    @staticmethod
    def _profiles(entry: CatalogEntry, profile: str | None) -> list[str]:
        """Labels of the profiles that contain a service, among the ones displayed.

        :param entry: service
        :type entry: CatalogEntry
        :param profile: data of the profile filter
        :type profile: str | None
        """
        if profile is None:
            return entry.profiles
        if profile != ACTIVE_PROFILE:
            return [profile] if profile in entry.profiles else []
        # Compared by folder: if QGIS uses a custom folder of profiles, another profile
        # may have the same label as the active one.
        active = Path(QgsApplication.qgisSettingsDirPath()).resolve()
        labels = [
            origin.profile
            for origin in [*entry.connections, *entry.sources]
            if origin.profile_path.resolve() == active
        ]
        return labels[:1]

    def _has_source(self, entry: CatalogEntry) -> bool:
        """Tell if the source filter displays a service.

        The doubtful URLs of the plugins are only displayed on demand.
        """
        source = self.cbb_source.currentData()
        if source == SOURCE_TO_CHECK:
            return entry.to_check
        if source == SOURCE_CONNECTIONS:
            return bool(entry.connections)
        if source == SOURCE_PROJECTS:
            return entry.only_in_projects
        if source == SOURCE_PLUGINS and not entry.sources:
            return False
        return not entry.to_check

    def _has_usage(self, entry: CatalogEntry) -> bool:
        """Tell if the filter by use in the projects displays a service."""
        usage = self.cbb_usage.currentData()
        if usage == USED:
            return bool(entry.projects)
        if usage == PERHAPS_USED:
            return bool(entry.possible_projects) and not entry.projects
        if usage == UNUSED:
            # nothing can be said about the catalogs
            return not entry.uses and is_traceable(entry.service)
        return True

    def _has_state(self, entry: CatalogEntry) -> bool:
        """Tell if the state filter displays a service.

        The services being tested stay in the list until the end of the test.
        """
        state, key = self.cbb_state.currentData(), (entry.service, entry.url)
        if state is None or key in self.pending:
            return True
        return availability_group(self.states.get(key, (None,))[0]) == state

    def _groups(self, entry: CatalogEntry, profile: str | None) -> list[str]:
        """Titles of the groups that contain a service.

        A service is repeated in the groups of all its profiles, except the ones excluded
        by the filter.
        """
        grouping = self.cbb_group.currentData()
        if grouping == "none":
            return [""]
        if grouping == "type":
            return [service_label(entry.service)]
        if grouping == "profile":
            return self._profiles(entry, profile) or [self.tr("Only in projects")]
        if grouping == GROUP_PLUGIN:
            if entry.only_in_projects:
                return [self.tr("Only in projects")]
            return entry.plugins or [self.tr("Connections")]
        return [entry.server or self.tr("Local files")]

    def _same_service(self, entry: CatalogEntry, other: CatalogEntry | None) -> bool:
        """Compare two services, possibly from two different scans."""
        return (
            other is not None
            and entry.service == other.service
            and entry.url == other.url
        )

    def current_entry(self) -> CatalogEntry | None:
        """Get the selected service, None if there is none or if it is a group."""
        item = self.tree.currentItem()
        return None if item is None else item.data(0, Qt.ItemDataRole.UserRole)

    def update_count(self) -> None:
        """Display the number of services and the date, with the rest in the tooltip."""
        entries, unread = self.catalog.entries, self.catalog.unread
        # local time, written as usual in the country of the user
        date = QLocale().toString(
            QDateTime.fromSecsSinceEpoch(int(self.catalog.date.timestamp())),
            QLocale.FormatType.ShortFormat,
        )
        displayed = len(self.displayed_entries)
        texts = [
            (
                self.tr("{} services").format(len(entries))
                if displayed == len(entries)
                else self.tr("{} of {} services").format(displayed, len(entries))
            ),
            self.tr("scan: {}").format(date),
        ]
        if isinstance(self.search, ProjectTask):
            texts[1] = self.tr("reading the projects... ({})").format(
                self.read_projects
            )
        elif self.search is not None:
            texts[1] = self.tr("searching in the plugins...")
        if unread:
            texts.append(self.tr("unread: {}").format(len(unread)))
        self.lbl_count.setText(" - ".join(texts))

        lines = [
            self.tr("{} unique services - {} connections - {} profiles").format(
                len(entries),
                sum(len(entry.connections) for entry in entries),
                self.catalog.profile_count,
            )
        ]
        if plugins := {name for entry in entries for name in entry.plugins}:
            lines.append(
                self.tr("Plugins with services: {} - URLs to check: {}").format(
                    len(plugins), sum(entry.to_check for entry in entries)
                )
            )
        if self.catalog.with_projects:
            lines += self._project_lines()
        lines.append(self.tr("Last scan: {}").format(date))
        if unread:
            lines.append(
                self.tr("Files or folders that could not be read: {}").format(
                    len(unread)
                )
            )
            lines += unread[:MAX_LINES] + (["..."] if len(unread) > MAX_LINES else [])
        self.lbl_count.setToolTip("<br>".join(map(escape, lines)))

    def _project_lines(self) -> list[str]:
        """Describe which projects were read, and which ones could not be."""
        projects = self.catalog.projects
        lines = [self.tr("Projects read: {}").format(len(projects))]
        if count := sum(not project.available for project in projects):
            lines.append(
                self.tr("Projects not available, last known content: {}").format(count)
            )
        if count := len(self.catalog.not_downloaded):
            lines.append(
                self.tr("Projects or folders not downloaded, ignored: {}").format(count)
            )
        if count := self.catalog.in_database:
            lines.append(
                self.tr("Recent projects saved in a database, ignored: {}").format(
                    count
                )
            )
        return lines

    # -- Context menu --------------------------------------------------------

    def open_context_menu(self, position: QPoint) -> None:
        """Open the menu of the line clicked.

        :param position: position of the mouse in the list
        :type position: QPoint
        """
        item = self.tree.itemAt(position)
        if item is None:
            return
        entry = item.data(COLUMN_NAME, Qt.ItemDataRole.UserRole)
        menu = (
            self.group_menu(self.group_entries(item))
            if entry is None
            else self.service_menu(entry)
        )
        menu.exec(self.tree.viewport().mapToGlobal(position))
        menu.deleteLater()

    def service_menu(self, entry: CatalogEntry) -> QMenu:
        """Create the menu of a service. It ignores the boxes.

        :param entry: service clicked
        :type entry: CatalogEntry
        """
        icon = QgsApplication.getThemeIcon
        menu = QMenu(self)
        menu.addAction(
            icon("mActionEditCopy.svg"), self.btn_copy.text()
        ).triggered.connect(lambda: self.copy_url(entry))
        test = menu.addAction(icon("mActionPlay.svg"), self.tr("Test"))
        test.setEnabled(not self.is_busy)
        test.triggered.connect(lambda: self.start_test([entry]))
        menu.addSeparator()
        if can_be_layer(entry):
            menu.addAction(
                icon("mActionAddLayer.svg"), self.tr("Add to the project")
            ).triggered.connect(lambda: self.add_to_project(entry))
        elif entry.service in LISTED_SERVICES:
            menu.addAction(
                icon("mActionAddLayer.svg"), self.tr("Add layers to the project...")
            ).triggered.connect(lambda: self.add_to_project(entry))
        menu.addAction(self.btn_add.icon(), self.btn_add.text()).triggered.connect(
            lambda: self.add_to_profile([entry])
        )
        export_menu = menu.addMenu(self.btn_export.icon(), self.btn_export.text())
        self.fill_export_menu(export_menu, lambda: [entry])
        if entry.connections and PlgOptionsManager.get_plg_settings().allow_deletion:
            menu.addSeparator()
            menu.addAction(
                self.btn_delete.icon(), self.btn_delete.text()
            ).triggered.connect(lambda: self.delete_entries([entry]))
        return menu

    def group_menu(self, entries: list[CatalogEntry]) -> QMenu:
        """Create the menu of a group.

        :param entries: services displayed in the group
        :type entries: list[CatalogEntry]
        """
        menu = QMenu(self)
        menu.addAction(self.btn_check.icon(), self.tr("Check all")).triggered.connect(
            lambda: self.set_checked(entries, True)
        )
        menu.addAction(
            self.btn_uncheck.icon(), self.tr("Uncheck all")
        ).triggered.connect(lambda: self.set_checked(entries, False))
        menu.addSeparator()
        test = menu.addAction(
            QgsApplication.getThemeIcon("mActionPlay.svg"), self.tr("Test the group")
        )
        test.setEnabled(not self.is_busy)
        test.triggered.connect(lambda: self.start_test(entries))
        return menu

    # -- Availability --------------------------------------------------------

    @property
    def is_busy(self) -> bool:
        """Tell if a test or a search in the plugins or projects is in progress."""
        return self.tester.is_running or self.search is not None

    def refresh_or_stop(self) -> None:
        """Refresh the catalog, or stop the search or the test in progress."""
        if not self.is_busy:
            self.scan_and_test()
            return
        self.stop_search()
        if self.tester.is_running:
            self.tester.stop()
        self.update_count()

    def scan_and_test(self) -> None:
        """Read the profiles, then test the services displayed in the list."""
        self.scan(then_test=True)

    def test_displayed(self) -> None:
        """Test the services displayed, except the URLs that may not be services."""
        self.start_test([item for item in self.displayed_entries if not item.to_check])

    def test_only(self) -> None:
        """Test the services checked, or displayed if none is checked."""
        self.start_test(self.checked_entries() or self.displayed_entries)

    def start_test(self, entries: list[CatalogEntry]) -> None:
        """Test services, without waiting for the results.

        :param entries: services to test
        :type entries: list[CatalogEntry]
        """
        keys = [(entry.service, entry.url) for entry in entries]
        if not keys:
            return
        for key in keys:
            self.states.pop(key, None)
        self.pending = set(keys)
        self.show_running(True)
        self.update_states()
        self.tester.start(keys)

    def show_running(self, running: bool) -> None:
        """Turn the "Refresh" button into a "Stop" button, or the other way round.

        :param running: a test or a search is in progress
        :type running: bool
        """
        self.action_test.setEnabled(not running and self.catalog is not None)
        text, tooltip = self.refresh_texts
        icon = "mActionRefresh.svg"
        if running:
            text, icon = self.tr("Stop"), "mActionStop.svg"
            tooltip = self.tr("Stop the search or the test")
        self.btn_refresh.setText(text)
        self.btn_refresh.setToolTip(tooltip)
        self.btn_refresh.setIcon(QgsApplication.getThemeIcon(icon))

    def on_tested(self, key: tuple[str, str], state: Availability) -> None:
        """Display the state of a service.

        :param key: type and complete URL of the service
        :type key: tuple[str, str]
        :param state: result of the test
        :type state: Availability
        """
        self.states[key] = (state, QDateTime.currentDateTime())
        self.pending.discard(key)
        for item in self.items.get(key, []):
            self.update_state(item)
        entry = self.current_entry()
        if entry is not None and (entry.service, entry.url) == key:
            self.update_detail()

    def on_test_finished(self) -> None:
        """Get ready for another test."""
        # not empty if the test was stopped
        self.pending.clear()
        self.update_states()
        if self.cbb_state.currentIndex() > 0:
            # some services may not have the state asked any more
            self.update_tree()
        self.update_filters()
        if self.tree.sortColumn() == COLUMN_STATE:
            self.sort_services()
        self.show_running(self.search is not None)

    def state_text(self, key: tuple[str, str]) -> str:
        """Describe the state of a service, empty if it was not tested."""
        return availability_label(self.states[key][0]) if key in self.states else ""

    def update_states(self) -> None:
        """Display the state of all the services of the list."""
        for items in self.items.values():
            for item in items:
                self.update_state(item)
        self.update_detail()

    def show_projects(self, item: QTreeWidgetItem, entry: CatalogEntry) -> None:
        """Display the number of projects that use a service of the list."""
        count, possible = len(entry.projects), len(entry.possible_projects)
        text, lines = str(count), [project.path.name for project in entry.projects]
        # sorted between the services that are not used and the ones that are
        order = float(count)
        if not is_traceable(entry.service):
            text, order = "-", -1.0
            lines = [self.tr("The projects do not tell which catalogs were used.")]
        elif possible and not count:
            text, order = self.tr("{} ?").format(possible), 0.5
            lines = [
                self.tr("Perhaps used by {} project(s): the URL is different.").format(
                    possible
                )
            ]
        elif not count:
            lines = [self.tr("In none of the projects read")]
        if len(lines) > MAX_LINES:
            lines = [*lines[:MAX_LINES], "..."]
        item.setText(COLUMN_PROJECTS, text)
        item.setData(COLUMN_PROJECTS, Qt.ItemDataRole.UserRole, order)
        item.setTextAlignment(COLUMN_PROJECTS, Qt.AlignmentFlag.AlignCenter)
        item.setToolTip(COLUMN_PROJECTS, "<br>".join(map(escape, lines)))

    def update_state(self, item: QTreeWidgetItem) -> None:
        """Display the state of a service of the list."""
        entry = item.data(COLUMN_NAME, Qt.ItemDataRole.UserRole)
        key = (entry.service, entry.url)
        text, icon = self.state_text(key), QIcon()
        if key in self.pending:
            text = self.tr("Testing...")
        elif key in self.states and (name := availability_icon(self.states[key][0])):
            icon = QgsApplication.getThemeIcon(name)
        item.setText(COLUMN_STATE, text)
        item.setToolTip(COLUMN_STATE, text)
        item.setIcon(COLUMN_STATE, icon)

    # -- Detail --------------------------------------------------------------

    def update_detail(self) -> None:
        """Display the selected service."""
        entry = self.current_entry()
        self.action_copy.setEnabled(entry is not None)
        if entry is None:
            self.txt_detail.clear()
            return

        # everything comes from the files of the profiles: it must not be interpreted as HTML
        url = self.displayed_url(entry.url)
        # pylupdate does not find the texts to translate inside the f-strings
        # The punctuation is translated too: French has a space before the colon.
        type_text = self.tr("Type: {}").format(service_label(entry.service))
        server_text = self.tr("Server: {}").format(entry.server or "-")
        url_text = self.tr("URL: {}").format(url)
        found_title = self.tr("Found in:")
        lines = [
            f"<b>{escape(', '.join(entry.names))}</b>",
            escape(type_text),
            escape(server_text),
            escape(url_text),
        ]
        if tested := self.states.get((entry.service, entry.url)):
            state, date = tested
            time = QLocale().toString(date.time(), QLocale.FormatType.ShortFormat)
            tested_text = self.tr("State: {} (tested at {})").format(
                availability_label(state), time
            )
            lines.append(escape(tested_text))
        items = []
        for connection in entry.connections:
            text = self.tr("{}: {}").format(connection.profile, connection.name)
            connection_url = self.displayed_url(connection.url)
            if connection_url != url:
                text += f" - {connection_url}"
            items.append(f"<li>{escape(text)}</li>")
        for source in entry.sources:
            place = f"{source.file}:{source.line}" if source.line else source.file
            text = self.tr("{}: plugin {}").format(source.profile, source.plugin_label)
            if not source.enabled:
                text += " " + self.tr("(disabled)")
            items.append(f"<li>{escape(f'{text} - {place}')}</li>")
        if entry.to_check:
            lines.append(
                escape(
                    self.tr("To check: this URL may be incomplete or not a service.")
                )
            )
        html = f"<p>{'<br>'.join(lines)}</p>"
        if items:
            html += f"<p>{escape(found_title)}</p><ul>{''.join(items)}</ul>"
        self.txt_detail.setHtml(html + self._projects_html(entry))

    def _projects_html(self, entry: CatalogEntry) -> str:
        """List the projects that use a service, for the detail."""
        if not self.catalog.with_projects:
            return ""
        if not is_traceable(entry.service):
            text = self.tr("The projects do not tell which catalogs were used.")
            return f"<p>{escape(text)}</p>"
        parts = []
        for title, certain in (
            (self.tr("Used in the projects (double-click to open):"), True),
            (self.tr("Perhaps used in these projects, with another URL:"), False),
        ):
            projects = entry.projects if certain else entry.possible_projects
            if projects:
                items = [
                    self._project_html(entry, project, certain) for project in projects
                ]
                parts.append(f"<p>{escape(title)}</p><ul>{''.join(items)}</ul>")
        if not parts:
            parts = [f"<p>{escape(self.tr('In none of the projects read.'))}</p>"]
        return "".join(parts)

    def _project_html(
        self, entry: CatalogEntry, project: Project, certain: bool
    ) -> str:
        """Describe a project that uses a service."""
        layers = [
            use.layer
            for use in entry.uses
            if use.project is project and use.certain == certain
        ]
        texts = [str(project.path.parent)]
        if names := [name for layer in layers for name in layer.names if name]:
            texts.append(self.tr("layers: {}").format(self._names(names)))
        if not certain:
            texts += [self.displayed_url(layer.url) for layer in layers]
        if not project.available:
            date = QLocale().toString(
                QDateTime.fromSecsSinceEpoch(int(project.date.timestamp())),
                QLocale.FormatType.ShortFormat,
            )
            texts.append(self.tr("not available, read on {}").format(date))
        label = project.path.name
        if project.title:
            label = self.tr("{} ({})").format(label, project.title)
        # encoded: a path may contain a quote, or look like a relative URL
        link = f'<a href="{quote(str(project.path), safe="")}">{escape(label)}</a>'
        return f"<li>{link} - {escape(' - '.join(texts))}</li>"

    def copy_url(self, entry: CatalogEntry | None) -> None:
        """Copy the URL of a service, as displayed.

        :param entry: service, None if a group is selected
        :type entry: CatalogEntry | None
        """
        if entry is not None:
            QgsApplication.clipboard().setText(self.displayed_url(entry.url))

    # -- Changes in the profiles ---------------------------------------------

    def add_to_project(self, entry: CatalogEntry) -> None:
        """Add the layer of a service to the project, or the ones chosen in its list.

        :param entry: service that is a layer, or whose layers can be listed
        :type entry: CatalogEntry
        """
        if not self.confirm_plugin_keys([entry]):
            return
        # the profiles may have changed since the last scan
        source = find_source(entry)
        if source is None:
            text = self.tr("Not found any more in the profiles: {}.")
            self._report([text.format(entry.names[0])], True)
            return
        name, options = source
        # no second question for the key of a plugin
        ask_secrets = bool(entry.connections) or not entry.sources

        if entry.service in LISTED_SERVICES:
            dialog = LayersDialog(
                entry.service, name, options, self.displayed_url, ask_secrets, self
            )
            dialog.exec()
            layers = dialog.sources
            dialog.deleteLater()
        elif (not ask_secrets or confirm_secrets(self, options)) and (
            found := layer_uri(entry)
        ):
            name, uri = found
            is_raster = entry.service == SERVICE_LABELS["xyz"]
            layers = [
                (
                    LayerSource("raster", "wms", uri, name)
                    if is_raster
                    else LayerSource("vector-tile", "", uri, name)
                )
            ]
        else:
            layers = []
        if layers:
            self.layers_requested.emit(layers)

    def confirm_plugin_keys(self, entries: list[CatalogEntry]) -> list[CatalogEntry]:
        """Ask before using a key found in a plugin: it belongs to somebody else.

        :param entries: services chosen by the user
        :type entries: list[CatalogEntry]

        :return: services to use, without these ones if the user refuses
        :rtype: list[CatalogEntry]
        """
        with_key = [
            entry
            for entry in entries
            if entry.sources
            and not entry.connections
            and mask_secrets(entry.url) != entry.url
        ]
        if not with_key:
            return entries
        button = QMessageBox.question(
            self,
            self.tr("Key of a plugin"),
            self.tr(
                "These services come from a plugin, with a password or a key that "
                "probably belongs to its author: {}. Do you want to add them anyway?"
            ).format(self._names([entry.names[0] for entry in with_key])),
        )
        if button == QMessageBox.StandardButton.Yes:
            return entries
        return [entry for entry in entries if entry not in with_key]

    def add_to_profile(self, entries: list[CatalogEntry]) -> None:
        """Copy services to the active profile.

        :param entries: services to copy
        :type entries: list[CatalogEntry]
        """
        entries = self.confirm_plugin_keys(entries)
        if not entries:
            return
        result = add_connections(entries)
        texts = [self.tr("Added to the active profile: {}.").format(len(result.added))]
        if result.existing:
            texts.append(
                self.tr("Already in this profile: {}.").format(len(result.existing))
            )
        if result.missing:
            texts.append(
                self.tr("Not found any more in the profiles: {}.").format(
                    self._names(result.missing)
                )
            )
        if result.without_authentication:
            texts.append(
                self.tr(
                    "Added without their authentication, which can't be copied from "
                    "another profile: {}. Edit these connections to choose one."
                ).format(self._names(result.without_authentication))
            )
        texts += self._without_secrets(result.without_secrets)
        problem = bool(
            result.missing or result.without_authentication or result.without_secrets
        )
        self._report(texts, problem)
        if result.added:
            self.connections_changed.emit()
        # the first scan is only started by the user
        if self.catalog is not None:
            self.scan()

    def _without_secrets(self, names: list[str]) -> list[str]:
        """Message about the connections that are not complete."""
        if not names:
            return []
        text = self.tr(
            "The archive does not have the passwords, keys or headers of: {}. Edit these "
            "connections to type them."
        )
        return [text.format(self._names(names))]

    def restore_records(self, records: list[ArchivedService]) -> None:
        """Put archived connections back in their profiles, after confirmation and backup.

        :param records: connections to restore, see can_be_restored()
        :type records: list[ArchivedService]
        """
        # the setting may be forced by an environment variable: checked again here
        if not PlgOptionsManager.get_plg_settings().allow_deletion or not records:
            return
        folder = self.file_path().parent / "backups"
        profiles = dict.fromkeys(record.profile for record in records)
        button = QMessageBox.question(
            self,
            self.tr("Put back in the profiles"),
            self.tr(
                "Put {} connection(s) back in these profiles? {}\n\nThe settings files are "
                "first copied to {}. If one of these profiles is open in another QGIS "
                "window, close that window first."
            ).format(len(records), ", ".join(profiles), folder),
        )
        if button != QMessageBox.StandardButton.Yes:
            return
        if self.catalog is None:
            # its file is a part of the backup
            self.scan()
        if not self.file_path().exists():
            self.save()
        try:
            result = restore_connections(records, self.file_path(), folder)
        except BackupError as err:
            text = self.tr("Nothing was changed, because the backup failed: {}")
            self._report([text.format(err)], Qgis.MessageLevel.Critical)
            return
        texts = [self.tr("Connections put back: {}.").format(len(result.restored))]
        if result.existing:
            texts.append(
                self.tr("Already in their profile: {}.").format(len(result.existing))
            )
        texts += self._without_secrets(result.without_secrets)
        texts += self._failures(result.failures)
        if result.backup is not None:
            texts.append(self.tr("Backup: {}").format(result.backup))
        self._report(texts, bool(result.failures or result.without_secrets))
        self.connections_changed.emit()
        self.scan()

    def _failures(self, failures: list[tuple[Path, str]]) -> list[str]:
        """Messages about the files that could not be changed."""
        return [
            self.tr("{} was not changed: {}.").format(path, error)
            for path, error in failures
        ]

    def delete_entries(self, entries: list[CatalogEntry]) -> None:
        """Delete connections to services, after confirmation and backup.

        :param entries: services to delete
        :type entries: list[CatalogEntry]
        """
        # the setting may be forced by an environment variable: checked again here
        settings = PlgOptionsManager.get_plg_settings()
        targets = [
            (entry.service, connection)
            for entry in entries
            for connection in entry.connections
        ]
        if not settings.allow_deletion or not targets:
            return
        folder = self.file_path().parent / "backups"
        hidden = {
            id(connection)
            for entry in self.hidden_checked()
            for connection in entry.connections
        }
        projects = {
            id(connection): [*entry.projects, *entry.possible_projects]
            for entry in entries
            for connection in entry.connections
        }
        dialog = DeleteDialog(
            targets, self.displayed_url, folder, self, hidden, projects
        )
        confirmed = dialog.exec()
        targets = dialog.targets()
        dialog.deleteLater()
        if not confirmed or not targets:
            return
        self.apply_deletion(targets, folder)

    def apply_deletion(
        self, targets: list[tuple[str, Connection]], folder: Path
    ) -> None:
        """Delete connections, then report what was done.

        :param targets: type of service and connection
        :type targets: list[tuple[str, Connection]]
        :param folder: folder of the backups
        :type folder: Path
        """
        if not self.file_path().exists():
            self.save()
        try:
            result = delete_connections(targets, self.file_path(), folder)
        except BackupError as err:
            text = self.tr("Nothing was deleted, because the backup failed: {}")
            self._report([text.format(err)], Qgis.MessageLevel.Critical)
            return
        texts = [self.tr("Connections deleted: {}.").format(result.deleted)]
        if result.missing:
            texts.append(
                self.tr("Not found any more in the profiles: {}.").format(
                    self._names([connection.name for connection in result.missing])
                )
            )
        texts += self._failures(result.failures)
        if result.backup is not None:
            texts.append(self.tr("Backup: {}").format(result.backup))
        self._report(texts, bool(result.missing or result.failures))
        # before the scan, which would not know who deleted them
        now = datetime.now().astimezone()
        self.archive(
            [
                replace(connection_record(*item, now), reason=DELETED_HERE)
                for item in result.connections
            ]
        )
        self.connections_changed.emit()
        self.scan()

    @staticmethod
    def _names(names: list[str]) -> str:
        """List some names in a message."""
        return ", ".join(names[:5]) + (", ..." if len(names) > 5 else "")

    def _report(
        self, texts: list[str], problem: bool | Qgis.MessageLevel = False
    ) -> None:
        """Display the result of a change in the message bar of QGIS.

        :param problem: True for a warning, or another level. The message then stays until \
        the user closes it.
        """
        level = Qgis.MessageLevel
        if isinstance(problem, bool):
            level = level.Warning if problem else level.Success
        else:
            level = problem
        # the names come from settings files: they must not be interpreted as HTML
        self.log(
            message=escape(" ".join(texts), quote=False),
            log_level=level,
            push=True,
            duration=0 if problem else 10,
        )

    # -- Export --------------------------------------------------------------

    def _with_projects(self) -> bool:
        """Tell if the projects have a column in the exported files."""
        return self.catalog is not None and self.catalog.with_projects

    def _with_plugins(self) -> bool:
        """Tell if the plugins have a column in the exported files."""
        return self.catalog is not None and self.catalog.plugins

    def export_header(self) -> list[str]:
        """Titles of the exported columns."""
        return [
            self.tr("Name"),
            self.tr("Type"),
            self.tr("Server"),
            "URL",
            self.tr("Profiles"),
            self.tr("State"),
            *([self.tr("Plugins")] if self._with_plugins() else []),
            *([self.tr("Projects")] if self._with_projects() else []),
        ]

    def fill_export_menu(
        self, menu: QMenu, get_entries: Callable[[], list[CatalogEntry]]
    ) -> None:
        """Add the formats to an export menu.

        :param menu: menu of the button, or of a service
        :type menu: QMenu
        :param get_entries: function that lists the services when a format is chosen
        :type get_entries: Callable[[], list[CatalogEntry]]
        """
        menu.addAction(self.tr("CSV...")).triggered.connect(
            lambda: self.export_csv(get_entries())
        )
        menu.addAction(self.tr("Markdown...")).triggered.connect(
            lambda: self.export_markdown(get_entries())
        )
        menu.addAction(self.tr("XML for QGIS...")).triggered.connect(
            lambda: self.export_xml(get_entries())
        )

    def entries_to_export(self) -> list[CatalogEntry]:
        """Services exported by the button: checked, or displayed if none is checked."""
        return self.checked_entries() or self.displayed_entries

    def export_rows(self, entries: list[CatalogEntry]) -> list[list[str]]:
        """Values to export.

        :param entries: services to export
        :type entries: list[CatalogEntry]
        """
        return [
            [
                ", ".join(entry.names),
                service_label(entry.service),
                entry.server,
                self.displayed_url(entry.url),
                ", ".join(entry.profiles),
                self.state_text((entry.service, entry.url)),
                *([", ".join(entry.plugins)] if self._with_plugins() else []),
                *(
                    [", ".join(project.path.name for project in entry.projects)]
                    if self._with_projects()
                    else []
                ),
            ]
            for entry in entries
        ]

    def export_csv(self, entries: list[CatalogEntry]) -> None:
        """Export the services to a CSV file."""
        # the separator expected by the spreadsheets depends on the country
        delimiter = ";" if QLocale().decimalPoint() == "," else ","
        self._export(
            self.tr("CSV files (*.csv)"),
            ".csv",
            lambda: to_csv(self.export_header(), self.export_rows(entries), delimiter),
            # with a byte order mark, otherwise Excel does not recognize UTF-8
            "utf-8-sig",
        )

    def export_markdown(self, entries: list[CatalogEntry]) -> None:
        """Export the services to a Markdown file."""
        self._export(
            self.tr("Markdown files (*.md)"),
            ".md",
            lambda: to_markdown(
                self.windowTitle(), self.export_header(), self.export_rows(entries)
            ),
            "utf-8",
        )

    def export_xml(self, entries: list[CatalogEntry]) -> None:
        """Export the services to files that QGIS can import, one per type of service."""
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Folder of the XML files")
        )
        if not chosen:
            return
        folder = Path(chosen)
        result = to_qgis_xml(entries, keep_secrets=not self.mask_secrets)
        existing = [name for name in result.files if (folder / name).exists()]
        if existing:
            button = QMessageBox.question(
                self,
                self.tr("Export the catalog"),
                self.tr("Replace these files? {}").format(", ".join(existing)),
            )
            if button != QMessageBox.StandardButton.Yes:
                return
        try:
            for name, content in result.files.items():
                (folder / name).write_text(content, encoding="utf-8")
        except OSError as err:
            self.log(
                message=self.tr("The export failed: {}").format(err),
                log_level=Qgis.MessageLevel.Critical,
                push=True,
            )
            return
        texts = [
            self.tr("Files written to {}: {}.").format(folder, ", ".join(result.files))
        ]
        if result.without_secrets:
            texts.append(
                self.tr(
                    "Passwords, keys or headers to type after the import: {}."
                ).format(self._names(result.without_secrets))
            )
        if result.without_authentication:
            texts.append(
                self.tr(
                    "QGIS authentication to configure after the import: {}."
                ).format(self._names(result.without_authentication))
            )
        self._report(texts, len(texts) > 1)

    def _export(
        self, file_filter: str, suffix: str, content: Callable[[], str], encoding: str
    ) -> None:
        """Ask for a file and write it.

        :param file_filter: type of file displayed by the dialog
        :param suffix: extension added if the user does not type it
        :param content: function that returns the text to write
        :param encoding: encoding of the file
        """
        dialog = QFileDialog(self, self.tr("Export the catalog"), "", file_filter)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        # added by the dialog itself, which then asks before replacing an existing file
        dialog.setDefaultSuffix(suffix)
        dialog.selectFile(f"{__title__}{suffix}")
        if not dialog.exec():
            return
        path = Path(dialog.selectedFiles()[0])
        try:
            path.write_text(content(), encoding=encoding)
        except OSError as err:
            self.log(
                message=self.tr("The export failed: {}").format(err),
                log_level=Qgis.MessageLevel.Critical,
                push=True,
            )
        else:
            self.log(
                message=self.tr("Catalog exported to {}").format(path),
                log_level=Qgis.MessageLevel.Success,
                push=True,
            )
