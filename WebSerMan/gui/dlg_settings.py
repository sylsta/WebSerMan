#! python3  # noqa: E265

"""
Plugin settings form integrated into QGIS 'Options' menu.
"""

# standard
import platform
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

# PyQGIS
from qgis.core import Qgis, QgsApplication
from qgis.gui import (
    QgsFileWidget,
    QgsOptionsPageWidget,
    QgsOptionsWidgetFactory,
)
from qgis.PyQt import uic
from qgis.PyQt.QtCore import Qt, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import (
    QFileDialog,
    QHeaderView,
    QMessageBox,
    QTreeWidgetItem,
    QWidget,
)

# project
from WebSerMan.__about__ import (
    __icon_path__,
    __title__,
    __uri_tracker__,
    __version__,
)
from WebSerMan.core.archive import (
    Archive,
    ArchiveError,
    ArchiveSettings,
    default_folder,
    default_owner,
    read_archive_settings,
    write_archive_settings,
)
from WebSerMan.core.project_settings import (
    ProjectFolder,
    ProjectSettings,
    read_folder_results,
    read_project_settings,
    write_project_settings,
)
from WebSerMan.gui.online_help import help_url, open_help
from WebSerMan.toolbelt import PlgLogger, PlgOptionsManager
from WebSerMan.toolbelt.preferences import PlgSettingsStructure

if TYPE_CHECKING:
    from collections.abc import Callable

# columns of the folders of projects
COLUMN_FOLDER, COLUMN_SUBFOLDERS, COLUMN_RESULT = range(3)

# ############################################################################
# ########## Classes ###############
# ##################################


class ConfigOptionsPage(QgsOptionsPageWidget):
    """Settings form embedded into QGIS 'options' menu."""

    # the new settings have been saved
    settings_applied = pyqtSignal()

    def __init__(self, parent: QWidget) -> None:
        """Settings dialog constructor.

        :param QgsOptionsPageWidget parent: base class for widgets for pages included
            in the options dialog.
        """
        super().__init__(parent)
        self.log: Callable = PlgLogger().log
        self.plg_settings = PlgOptionsManager()

        # load UI and set objectName
        uic.loadUi(Path(__file__).parent / f"{Path(__file__).stem}.ui", self)
        self.setObjectName(f"mOptionsPage{__title__}")
        self.initGui()

    def initGui(self) -> None:  # noqa: N802
        """Set up UI elements."""
        # header
        report_context_message: str = quote(
            "> Reported from plugin settings\n\n"
            f"- operating system: {platform.system()} "
            f"{platform.release()}_{platform.version()}\n"
            f"- QGIS: {Qgis.QGIS_VERSION}\n"
            f"- plugin version: {__version__}\n"
        )

        # header
        self.lbl_title.setText(f"{__title__} - Version {__version__}")

        # customization
        self.btn_help.setIcon(QIcon(QgsApplication.iconPath("mActionHelpContents.svg")))
        self.btn_help.pressed.connect(open_help)

        self.btn_report.setIcon(
            QIcon(QgsApplication.iconPath("console/iconSyntaxErrorConsole.svg"))
        )
        # open the bug report form of the tracker, prefilled with the versions used
        self.btn_report.pressed.connect(
            partial(
                QDesktopServices.openUrl,
                QUrl(
                    f"{__uri_tracker__}new/?"
                    "template=10_bug_report.yml"
                    f"&about-info={report_context_message}"
                ),
            )
        )

        self.btn_reset.setIcon(QIcon(QgsApplication.iconPath("mActionUndo.svg")))
        self.btn_reset.pressed.connect(self.on_reset_settings)

        # archive
        self.fw_archive_folder.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.fw_archive_folder.setDialogTitle(self.tr("Folder of the archive"))
        self.fw_archive_folder.lineEdit().setPlaceholderText(str(default_folder()))
        self.fw_archive_folder.fileChanged.connect(self.on_archive_folder_changed)

        # projects
        header = self.tree_projects.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COLUMN_FOLDER, QHeaderView.ResizeMode.Stretch)
        self.tree_projects.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.btn_projects_add.clicked.connect(self.add_folder)
        self.btn_projects_remove.clicked.connect(self.remove_folder)
        self.opt_projects.toggled.connect(self.update_projects)
        self.tree_projects.itemSelectionChanged.connect(self.update_projects)

        # load previously saved settings
        self.load_settings()

    def apply(self) -> None:
        """Called to permanently apply the settings shown in the options page (e.g. \
        save them to QgsSettings objects). This is usually called when the options \
        dialog is accepted."""
        settings: PlgSettingsStructure = self.plg_settings.get_plg_settings()

        # scan
        settings.scan_other_users = self.opt_scan_other_users.isChecked()
        settings.scan_plugins = self.opt_scan_plugins.isChecked()

        # changes in the profiles
        settings.allow_deletion = self.opt_allow_deletion.isChecked()

        # confidentiality
        settings.mask_secrets = self.opt_mask_secrets.isChecked()

        # misc
        settings.debug_mode = self.opt_debug.isChecked()
        settings.version = __version__

        # dump new settings into QgsSettings
        self.plg_settings.save_from_object(settings)
        self.apply_archive()
        self.apply_projects()
        self.settings_applied.emit()

        if __debug__:
            self.log(
                message="DEBUG - Settings successfully saved.",
                log_level=Qgis.MessageLevel.NoLevel,
            )

    def load_settings(self) -> None:
        """Load options from QgsSettings into UI form."""
        settings: PlgSettingsStructure = self.plg_settings.get_plg_settings()

        # scan
        self.opt_scan_other_users.setChecked(settings.scan_other_users)
        self.opt_scan_plugins.setChecked(settings.scan_plugins)

        # changes in the profiles
        self.opt_allow_deletion.setChecked(settings.allow_deletion)

        # confidentiality
        self.opt_mask_secrets.setChecked(settings.mask_secrets)

        # projects, common to all the profiles
        self.load_projects()

        # archive, common to all the profiles
        archive = read_archive_settings()
        self.fw_archive_folder.blockSignals(True)
        self.fw_archive_folder.setFilePath(
            "" if archive.is_default_folder else str(archive.folder)
        )
        self.fw_archive_folder.blockSignals(False)
        self.txt_archive_owner.setText(archive.owner)
        self.opt_archive_secrets.setChecked(archive.keep_secrets)

        # global
        self.opt_debug.setChecked(settings.debug_mode)
        self.lbl_version_saved_value.setText(settings.version)

    # -- Projects ------------------------------------------------------------

    def load_projects(self) -> None:
        """Load where the projects are searched into the form."""
        settings = read_project_settings()
        results = read_folder_results()
        self.opt_projects.setChecked(settings.enabled)
        self.opt_projects_recent.setChecked(settings.recent)
        self.txt_projects_ignored.setText(", ".join(settings.ignored))
        self.tree_projects.clear()
        for folder in settings.folders:
            result = results.get(folder.path)
            text = ""
            if result is not None:
                text = (
                    self.tr("{} project(s)").format(result.count)
                    if result.available
                    else self.tr("Folder not available")
                )
            self.show_folder(folder, text)
        self.update_projects()

    def show_folder(self, folder: ProjectFolder, result: str = "") -> QTreeWidgetItem:
        """Add a line to the list of folders.

        :param folder: folder of projects
        :type folder: ProjectFolder
        :param result: what the last search found, empty if there was none
        :type result: str
        """
        checked, unchecked = Qt.CheckState.Checked, Qt.CheckState.Unchecked
        item = QTreeWidgetItem([folder.path, "", result])
        item.setCheckState(COLUMN_FOLDER, checked if folder.enabled else unchecked)
        item.setCheckState(
            COLUMN_SUBFOLDERS, checked if folder.subfolders else unchecked
        )
        item.setToolTip(COLUMN_FOLDER, folder.path)
        self.tree_projects.addTopLevelItem(item)
        return item

    def add_folder(self) -> None:
        """Ask for a folder, and add it to the list."""
        path = QFileDialog.getExistingDirectory(self, self.tr("Folder of projects"))
        if not path:
            return
        known = [folder.path for folder in self.projects_form().folders]
        if path in known:
            item = self.tree_projects.topLevelItem(known.index(path))
        else:
            item = self.show_folder(ProjectFolder(path))
        self.tree_projects.setCurrentItem(item)

    def remove_folder(self) -> None:
        """Remove the selected folder from the list. Nothing is deleted on the disk."""
        for item in self.tree_projects.selectedItems():
            self.tree_projects.takeTopLevelItem(
                self.tree_projects.indexOfTopLevelItem(item)
            )

    def update_projects(self) -> None:
        """Enable what can be used."""
        enabled = self.opt_projects.isChecked()
        for widget in (
            self.opt_projects_recent,
            self.tree_projects,
            self.btn_projects_add,
            self.lbl_projects_ignored,
            self.txt_projects_ignored,
        ):
            widget.setEnabled(enabled)
        self.btn_projects_remove.setEnabled(
            enabled and bool(self.tree_projects.selectedItems())
        )

    def projects_form(self) -> ProjectSettings:
        """Settings of the projects, as chosen by the user."""
        checked = Qt.CheckState.Checked
        count = self.tree_projects.topLevelItemCount()
        items = map(self.tree_projects.topLevelItem, range(count))
        ignored = self.txt_projects_ignored.text().split(",")
        return ProjectSettings(
            enabled=self.opt_projects.isChecked(),
            recent=self.opt_projects_recent.isChecked(),
            folders=tuple(
                ProjectFolder(
                    item.text(COLUMN_FOLDER),
                    item.checkState(COLUMN_FOLDER) == checked,
                    item.checkState(COLUMN_SUBFOLDERS) == checked,
                )
                for item in items
            ),
            ignored=tuple(name.strip() for name in ignored if name.strip()),
        )

    def apply_projects(self) -> None:
        """Save where the projects are searched."""
        settings = self.projects_form()
        if settings == read_project_settings():
            return
        try:
            write_project_settings(settings)
        except OSError as err:
            QMessageBox.warning(
                self,
                self.tr("Services used in the projects"),
                self.tr("The settings of the projects were not saved: {}").format(err),
            )

    # -- Archive -------------------------------------------------------------

    def archive_settings(self) -> ArchiveSettings:
        """Settings of the archive, as typed by the user."""
        folder = self.fw_archive_folder.filePath().strip()
        settings = ArchiveSettings(
            folder=Path(folder) if folder else None,
            owner=self.txt_archive_owner.text().strip() or default_owner(),
            keep_secrets=self.opt_archive_secrets.isChecked(),
        )
        if settings.is_default_folder:
            settings.folder = None
        return settings

    def on_archive_folder_changed(self) -> None:
        """Do not write passwords in a folder that may be shared, unless asked."""
        if not self.archive_settings().is_default_folder:
            self.opt_archive_secrets.setChecked(False)

    def apply_archive(self) -> None:
        """Save the settings of the archive, and move it if its folder changed.

        If the user refuses or if something fails, the archive and its settings stay as
        they were.
        """
        old, new = read_archive_settings(), self.archive_settings()
        if new == old:
            return
        source, target = Archive(old), Archive(new)
        title = self.tr("Archive of the services that disappeared")
        if not target.is_available():
            text = self.tr("The settings of the archive were not changed: {}")
            reason = self.tr("the folder {} does not exist").format(target.folder)
            QMessageBox.warning(self, title, text.format(reason))
            self.load_settings()
            return

        texts = []
        moved = target.folder != source.folder
        available = source.is_available()
        if moved and not available:
            texts.append(
                self.tr(
                    "The folder {} is not available: what it contains will stay there, "
                    "and the archive will continue in {}."
                ).format(source.folder, target.folder)
            )
        elif moved and source.path.exists():
            texts.append(
                self.tr("Move the archive from {} to {}?").format(
                    source.folder, target.folder
                )
            )
        if old.keep_secrets and not new.keep_secrets and source.has_records():
            texts.append(
                self.tr(
                    "The passwords, keys and HTTP headers that it contains will be removed "
                    "for good."
                )
            )
        if texts:
            button = QMessageBox.question(
                self,
                title,
                "\n\n".join([*texts, self.tr("Do you want to continue?")]),
            )
            if button != QMessageBox.StandardButton.Yes:
                self.load_settings()
                return
        try:
            if moved:
                target.move_from(source)
            write_archive_settings(new)
            target.synchronize()
        except (ArchiveError, OSError) as err:
            text = self.tr("The settings of the archive were not changed: {}")
            QMessageBox.warning(self, title, text.format(err))
            self.load_settings()

    def on_reset_settings(self) -> None:
        """Reset settings to default values (set in preferences.py module).

        The ones of the archive and of the projects are common to all the profiles: they
        are left as they are, because the archive would move and the folders be lost.
        """
        default_settings: PlgSettingsStructure = PlgSettingsStructure()

        # dump default settings into QgsSettings
        self.plg_settings.save_from_object(default_settings)

        # update the form
        self.load_settings()

        # the default settings are already saved: update the panel, even if the options
        # are then closed with Cancel
        self.settings_applied.emit()


class PlgOptionsFactory(QgsOptionsWidgetFactory):
    """Factory for options widget."""

    # relays the signal of the pages, which are created each time the options are opened
    settings_applied = pyqtSignal()

    def __init__(self) -> None:
        """Constructor."""
        super().__init__()

    def icon(self) -> QIcon:
        """Returns plugin icon, used to as tab icon in QGIS options tab widget.

        :return: plugin's icon
        :rtype: QIcon
        """
        return QIcon(str(__icon_path__))

    def createWidget(self, parent: QWidget) -> ConfigOptionsPage:  # noqa: N802
        """Create settings widget.

        :param parent: Qt parent where to include the options page.
        :type parent: QObject

        :return: options page for tab widget
        :rtype: ConfigOptionsPage
        """
        page = ConfigOptionsPage(parent)
        page.settings_applied.connect(self.settings_applied)
        return page

    def title(self) -> str:
        """Returns plugin title, used to name the tab in QGIS options tab widget.

        :return: plugin title from about module
        :rtype: str
        """
        return __title__

    def helpId(self) -> str:  # noqa: N802
        """Returns plugin help URL.

        :return: plugin homepage url from about module
        :rtype: str
        """
        return help_url()
