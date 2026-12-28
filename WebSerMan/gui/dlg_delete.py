#! python3  # noqa: E265

"""Window that asks which connections to delete from the QGIS profiles."""

# standard
from collections.abc import Callable, Collection, Mapping
from html import escape
from pathlib import Path

# PyQGIS
from qgis.PyQt import uic
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QTreeWidgetItem, QWidget

# project
from WebSerMan.core.catalog import Connection, Project
from WebSerMan.core.profile_scanner import profile_user
from WebSerMan.gui.labels import service_label

# ############################################################################
# ########## Globals ###############
# ##################################

# projects named in the window, the other ones are in the tooltip
MAX_NAMES: int = 5

# ############################################################################
# ########## Classes ###############
# ##################################


class DeleteDialog(QDialog):
    """List of the connections about to be deleted: the user can uncheck some of them."""

    def __init__(
        self,
        targets: list[tuple[str, Connection]],
        displayed_url: Callable[[str], str],
        backup_folder: Path,
        parent: QWidget | None = None,
        hidden: Collection[int] = (),
        projects: Mapping[int, list[Project]] | None = None,
    ) -> None:
        """Constructor.

        :param targets: type of service and connection
        :type targets: list[tuple[str, Connection]]
        :param displayed_url: function that hides the secrets of a URL
        :type displayed_url: Callable[[str], str]
        :param backup_folder: folder of the backups, displayed to the user
        :type backup_folder: Path
        :param parent: parent widget
        :type parent: QWidget | None
        :param hidden: id() of the connections to services hidden in the catalog
        :type hidden: Collection[int]
        :param projects: projects that use the services, by id() of the connections
        :type projects: Mapping[int, list[Project]] | None
        """
        super().__init__(parent)
        uic.loadUi(Path(__file__).parent / f"{Path(__file__).stem}.ui", self)
        self.lbl_backup.setText(self.lbl_backup.text().format(backup_folder))

        # "Cancel" is the default button: Enter must not delete anything
        self.btn_delete = self.buttons.addButton(
            self.tr("Delete"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.btn_delete.setAutoDefault(False)
        cancel = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setDefault(True)
        cancel.setFocus()

        for service, connection in targets:
            url = displayed_url(connection.url)
            item = QTreeWidgetItem(
                [connection.name, connection.profile, service_label(service), url]
            )
            item.setToolTip(3, escape(url))
            item.setData(0, Qt.ItemDataRole.UserRole, (service, connection))
            item.setCheckState(0, Qt.CheckState.Checked)
            if profile_user(connection.profile_path):
                # replacing the file would give it to the current user
                item.setCheckState(0, Qt.CheckState.Unchecked)
                item.setDisabled(True)
                item.setToolTip(
                    0, self.tr("The profiles of the other users are never changed.")
                )
            if id(connection) in hidden:
                for column in range(self.tree.columnCount()):
                    font = item.font(column)
                    font.setItalic(True)
                    item.setFont(column, font)
            self.tree.addTopLevelItem(item)
        self.lbl_hidden.setVisible(bool(hidden))
        self.projects = projects or {}
        for column, width in enumerate((200, 150, 110)):
            self.tree.header().resizeSection(column, width)
        self.tree.itemChanged.connect(self.update_button)
        self.update_button()

    def targets(self) -> list[tuple[str, Connection]]:
        """Get the connections that are still checked."""
        items = map(self.tree.topLevelItem, range(self.tree.topLevelItemCount()))
        return [
            item.data(0, Qt.ItemDataRole.UserRole)
            for item in items
            if item.checkState(0) == Qt.CheckState.Checked
        ]

    def update_button(self) -> None:
        """Display the number of connections, and the projects that use them."""
        targets = self.targets()
        count = len(targets)
        paths = {
            project.path: None
            for _, connection in targets
            for project in self.projects.get(id(connection), [])
        }
        names = [path.name for path in paths]
        shown = ", ".join(names[:MAX_NAMES]) + (
            ", ..." if len(names) > MAX_NAMES else ""
        )
        self.lbl_projects.setVisible(bool(paths))
        self.lbl_projects.setText(
            self.tr(
                "Projects that use or may use these services: {}. They keep their own copy "
                "of the address: deleting the connection does not change them."
            ).format(shown)
        )
        self.lbl_projects.setToolTip("<br>".join(escape(str(path)) for path in paths))
        self.btn_delete.setText(self.tr("Delete ({})").format(count))
        self.btn_delete.setEnabled(count > 0)
