#! python3  # noqa: E265

"""Tab of the panel that displays the archive: services that disappeared."""

# standard
from collections.abc import Callable
from html import escape
from pathlib import Path

# PyQGIS
from qgis.core import QgsApplication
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
from qgis.PyQt.QtWidgets import (
    QHeaderView,
    QMenu,
    QMessageBox,
    QTreeWidgetItem,
    QWidget,
)

# project
from WebSerMan.core.archive import (
    Archive,
    ArchiveContent,
    ArchiveError,
    read_archive_settings,
)
from WebSerMan.core.archive_record import (
    ArchivedService,
    build_archive_entries,
    is_present,
)
from WebSerMan.core.catalog import CatalogEntry, matches
from WebSerMan.core.connections import can_be_restored
from WebSerMan.gui.labels import reason_label, service_label
from WebSerMan.gui.name_column import NameDelegate, fit_name_column

# ############################################################################
# ########## Globals ###############
# ##################################

COLUMN_NAME, COLUMN_TYPE, COLUMN_DATE, COLUMN_REASON, COLUMN_ORIGIN = range(5)
# smallest width of the names, and width of the other columns, in pixels
WIDTHS: tuple[int, ...] = (145, 60, 80, 90, 85)

# ############################################################################
# ########## Classes ###############
# ##################################


class ArchiveItem(QTreeWidgetItem):
    """Line of a service, sorted as the user reads it."""

    collator = QCollator()
    collator.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    @property
    def entry(self) -> CatalogEntry:
        """Service of the line."""
        return self.data(COLUMN_NAME, Qt.ItemDataRole.UserRole)

    def __lt__(self, other: QTreeWidgetItem) -> bool:
        """Compare the dates, or the texts of the sorted column, then the names."""
        column = self.treeWidget().sortColumn()
        if column == COLUMN_DATE:
            dates = [item.entry.archived[0].date for item in (self, other)]
            if dates[0] != dates[1]:
                return dates[0] < dates[1]
        for index in (column, COLUMN_NAME):
            if order := self.collator.compare(self.text(index), other.text(index)):
                return order < 0
        return False


class ArchiveTab(QWidget):
    """List of the archived services, with what can be done with them.

    The changes in the profiles are done by the panel, on demand.
    """

    # services to copy to the active profile: list[CatalogEntry]
    add_requested = pyqtSignal(list)
    # connections to put back in their profiles: list[ArchivedService]
    restore_requested = pyqtSignal(list)
    # number of services that are not in the catalog any more
    count_changed = pyqtSignal(int)
    # the archive has to be read again
    erased = pyqtSignal()

    def __init__(
        self,
        displayed_url: Callable[[str], str],
        fill_export_menu: Callable[[QMenu, Callable[[], list[CatalogEntry]]], None],
        parent: QWidget | None = None,
    ) -> None:
        """Constructor. Nothing is read before refresh().

        :param displayed_url: function that hides the secrets of a URL
        :type displayed_url: Callable[[str], str]
        :param fill_export_menu: function that adds the formats of export to a menu
        :type fill_export_menu: Callable
        :param parent: panel
        :type parent: QWidget | None
        """
        super().__init__(parent)
        uic.loadUi(Path(__file__).parent / f"{Path(__file__).stem}.ui", self)
        self.displayed_url = displayed_url
        self.fill_export_menu = fill_export_menu

        self.archive: Archive | None = None
        self.content = ArchiveContent()
        self.error = ""
        self.entries: list[CatalogEntry] = []
        # services that the catalog still contains, by key
        self.present: set[tuple[str, ...]] = set()
        self.displayed_entries: list[CatalogEntry] = []
        self.checked: set[tuple[str, ...]] = set()

        # -- Actions
        export_menu = QMenu(self.btn_export)
        fill_export_menu(
            export_menu, lambda: self.checked_entries() or self.displayed_entries
        )
        self.btn_export.setMenu(export_menu)
        for button, icon in (
            (self.btn_export, "mActionFileSaveAs.svg"),
            (self.btn_erase, "mActionDeleteSelected.svg"),
            (self.btn_add, "symbologyAdd.svg"),
            (self.btn_restore, "mActionUndo.svg"),
            (self.btn_check, "mActionSelectAll.svg"),
            (self.btn_uncheck, "mActionDeselectAll.svg"),
        ):
            button.setIcon(QgsApplication.getThemeIcon(icon))
        self.btn_erase.clicked.connect(lambda: self.erase(self.checked_entries()))
        self.btn_add.clicked.connect(
            lambda: self.add_requested.emit(self.checked_entries())
        )
        self.btn_restore.clicked.connect(
            lambda: self.restore_requested.emit(self.restorable(self.checked_entries()))
        )
        self.btn_check.clicked.connect(
            lambda: self.set_checked(self.displayed_entries, True)
        )
        self.btn_uncheck.clicked.connect(lambda: self.set_checked(self.entries, False))

        # -- List
        self.txt_search.textChanged.connect(self.update_tree)
        self.opt_present.toggled.connect(self.update_tree)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COLUMN_NAME, QHeaderView.ResizeMode.Fixed)
        for column, width in enumerate(WIDTHS):
            header.resizeSection(column, width)
        header.sectionResized.connect(self.on_column_resized)
        # the last ones first
        self.tree.sortByColumn(COLUMN_DATE, Qt.SortOrder.DescendingOrder)
        self.tree.setItemDelegateForColumn(COLUMN_NAME, NameDelegate(self.tree))
        self.tree.viewport().installEventFilter(self)
        self.tree.itemChanged.connect(self.on_item_changed)
        self.tree.currentItemChanged.connect(self.update_detail)
        self.tree.customContextMenuRequested.connect(self.open_context_menu)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 1)

    def on_column_resized(self, column: int) -> None:
        """Give the remaining space to the names."""
        if column != COLUMN_NAME:
            fit_name_column(self.tree, WIDTHS[COLUMN_NAME])

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Adapt the columns when the width of the list changes. Called by Qt."""
        if event.type() == QEvent.Type.Resize:
            fit_name_column(self.tree, WIDTHS[COLUMN_NAME])
        return super().eventFilter(watched, event)

    # -- Data ----------------------------------------------------------------

    def refresh(self, catalog: list[CatalogEntry], allow_changes: bool) -> None:
        """Read the archive again, and display it.

        :param catalog: services of the last scan
        :type catalog: list[CatalogEntry]
        :param allow_changes: the user allowed changing the other profiles
        :type allow_changes: bool
        """
        self.archive = Archive(read_archive_settings())
        self.error = ""
        try:
            self.archive.synchronize()
        except ArchiveError as err:
            self.error = str(err)
        self.content = self.archive.read()
        self.entries = build_archive_entries(self.content.records)
        self.present = {
            self.key(entry) for entry in self.entries if is_present(entry, catalog)
        }
        self.checked &= set(map(self.key, self.entries))
        self.btn_restore.setVisible(allow_changes)
        self.update_tree()
        self.count_changed.emit(len(self.entries) - len(self.present))

    @staticmethod
    def key(entry: CatalogEntry) -> tuple[str, ...]:
        """Identify a service, even after the archive is read again."""
        return entry.archived[0].owner.casefold(), entry.service, entry.url

    def is_mine(self, entry: CatalogEntry) -> bool:
        """Tell if the user can erase a service."""
        return any(map(self.archive.is_mine, entry.archived))

    def restorable(self, entries: list[CatalogEntry]) -> list[ArchivedService]:
        """Connections that can be put back in their profiles, on this computer."""
        return [
            record
            for entry in entries
            for record in entry.archived
            if record.computer == self.archive.computer and can_be_restored(record)
        ]

    # -- List ----------------------------------------------------------------

    def update_tree(self) -> None:
        """Fill the list, according to the search."""
        search = self.txt_search.text()
        self.displayed_entries = [
            entry
            for entry in self.entries
            if (self.opt_present.isChecked() or self.key(entry) not in self.present)
            and matches(entry, search, self.displayed_url(entry.url))
        ]
        current = self.current_entry()
        selected: QTreeWidgetItem | None = None
        self.tree.blockSignals(True)
        # otherwise the list is sorted again after each line
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        for entry in self.displayed_entries:
            record = entry.archived[0]
            name = ", ".join(entry.names)
            item = ArchiveItem(
                [
                    name,
                    service_label(entry.service),
                    self.date_text(record, with_time=False),
                    reason_label(record.reason),
                    self.origin(record),
                ]
            )
            item.setData(COLUMN_NAME, Qt.ItemDataRole.UserRole, entry)
            url = self.displayed_url(entry.url)
            item.setToolTip(COLUMN_NAME, f"{escape(name)}<br>{escape(url)}")
            for column in range(1, self.tree.columnCount()):
                item.setToolTip(column, escape(item.text(column)))
            self._show_checked(item, self.key(entry) in self.checked)
            self.tree.addTopLevelItem(item)
            if current is not None and self.key(entry) == self.key(current):
                selected = item
        self.tree.setSortingEnabled(True)
        self.tree.blockSignals(False)
        self.tree.setCurrentItem(selected)
        self.update_detail()
        self.update_count()
        self.update_checked()

    @staticmethod
    def date_text(record: ArchivedService, with_time: bool = True) -> str:
        """Date of the disappearance, written as usual in the country of the user."""
        date = QDateTime.fromSecsSinceEpoch(int(record.date.timestamp()))
        return QLocale().toString(
            date if with_time else date.date(), QLocale.FormatType.ShortFormat
        )

    def origin(self, record: ArchivedService) -> str:
        """Computer if it is another one, plugin and profile."""
        texts = []
        if record.computer != self.archive.computer:
            texts.append(f"{record.owner} ({record.computer_name})")
        if record.file:
            texts.append(record.plugin)
        texts.append(record.profile)
        return " - ".join(texts)

    @staticmethod
    def _show_checked(item: QTreeWidgetItem, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        item.setCheckState(COLUMN_NAME, state)

    def on_item_changed(self, item: ArchiveItem) -> None:
        """Remember the services checked by the user."""
        key = self.key(item.entry)
        if item.checkState(COLUMN_NAME) == Qt.CheckState.Checked:
            self.checked.add(key)
        else:
            self.checked.discard(key)
        self.update_checked()

    def set_checked(self, entries: list[CatalogEntry], checked: bool) -> None:
        """Check or uncheck services, displayed or not."""
        keys = set(map(self.key, entries))
        self.checked = self.checked | keys if checked else self.checked - keys
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            self._show_checked(item, self.key(item.entry) in self.checked)
        self.tree.blockSignals(False)
        self.update_checked()

    def checked_entries(self) -> list[CatalogEntry]:
        """Get the services checked, even the ones hidden by the search."""
        return [entry for entry in self.entries if self.key(entry) in self.checked]

    def update_checked(self) -> None:
        """Display the number of services checked, and what can be done with them."""
        entries = self.checked_entries()
        displayed = set(map(self.key, self.displayed_entries))
        hidden = sum(self.key(entry) not in displayed for entry in entries)
        text = self.tr("Checked: {}").format(len(entries))
        if hidden:
            text = self.tr("Checked: {} ({} hidden)").format(len(entries), hidden)
        self.lbl_checked.setText(text)
        self.btn_add.setEnabled(bool(entries))
        self.btn_uncheck.setEnabled(bool(entries))
        self.btn_restore.setEnabled(bool(self.restorable(entries)))
        self.btn_erase.setEnabled(any(map(self.is_mine, entries)))
        self.btn_export.setEnabled(bool(entries or self.displayed_entries))

    def update_count(self) -> None:
        """Display the number of services, and what could not be read."""
        texts = [
            (
                self.tr("{} of {} services").format(
                    len(self.displayed_entries), len(self.entries)
                )
                if len(self.displayed_entries) != len(self.entries)
                else self.tr("{} services").format(len(self.entries))
            )
        ]
        lines = [self.tr("Folder: {}").format(self.archive.folder)]
        if not self.content.available:
            texts.append(self.tr("folder not available"))
            lines.append(
                self.tr(
                    "The new services wait on this computer until the folder is back."
                )
            )
        if self.content.unread:
            texts.append(self.tr("unread: {}").format(len(self.content.unread)))
            lines += [str(path) for path in self.content.unread]
        if self.error:
            texts.append(self.tr("not saved"))
            lines.append(self.error)
        self.lbl_count.setText(" - ".join(texts))
        self.lbl_count.setToolTip("<br>".join(map(escape, lines)))

    # -- Detail --------------------------------------------------------------

    def current_entry(self) -> CatalogEntry | None:
        """Get the selected service."""
        item = self.tree.currentItem()
        return None if item is None else item.entry

    def update_detail(self) -> None:
        """Display the selected service."""
        entry = self.current_entry()
        if entry is None:
            self.txt_detail.clear()
            return
        # everything comes from files: it must not be interpreted as HTML
        lines = [
            self.tr("Type: {}").format(service_label(entry.service)),
            self.tr("Server: {}").format(entry.server or "-"),
            self.tr("URL: {}").format(self.displayed_url(entry.url)),
        ]
        if all(record.without_secrets for record in entry.archived):
            lines.append(
                self.tr("Its passwords, keys or headers were removed from the archive.")
            )
        if self.key(entry) in self.present:
            lines.append(self.tr("Still in the catalog, in another place."))
        items = []
        for record in entry.archived:
            origin = self.origin(record)
            if not record.file:
                origin = self.tr("{}: {}").format(origin, record.name)
            elif record.version:
                origin += f" ({record.version})"
            seen = QDateTime.fromSecsSinceEpoch(int(record.seen.timestamp()))
            text = self.tr("{} - {}, noticed on {}, last seen on {}").format(
                origin,
                reason_label(record.reason),
                self.date_text(record),
                QLocale().toString(seen, QLocale.FormatType.ShortFormat),
            )
            items.append(f"<li>{escape(text)}</li>")
        title = self.tr("Disappeared from:")
        self.txt_detail.setHtml(
            f"<p><b>{escape(', '.join(entry.names))}</b><br>"
            f"{'<br>'.join(map(escape, lines))}</p>"
            f"<p>{escape(title)}</p><ul>{''.join(items)}</ul>"
        )

    # -- Actions -------------------------------------------------------------

    def open_context_menu(self, position: QPoint) -> None:
        """Open the menu of the line clicked."""
        item = self.tree.itemAt(position)
        if item is None:
            return
        menu = self.service_menu(item.entry)
        menu.exec(self.tree.viewport().mapToGlobal(position))
        menu.deleteLater()

    def service_menu(self, entry: CatalogEntry) -> QMenu:
        """Menu of a service: it ignores the services checked."""
        menu = QMenu(self)
        theme_icon = QgsApplication.getThemeIcon
        menu.addAction(
            theme_icon("mActionEditCopy.svg"), self.tr("Copy URL")
        ).triggered.connect(
            lambda: QgsApplication.clipboard().setText(self.displayed_url(entry.url))
        )
        menu.addSeparator()
        menu.addAction(self.btn_add.icon(), self.btn_add.text()).triggered.connect(
            lambda: self.add_requested.emit([entry])
        )
        if not self.btn_restore.isHidden():
            restore = menu.addAction(self.btn_restore.icon(), self.btn_restore.text())
            records = self.restorable([entry])
            restore.setEnabled(bool(records))
            restore.triggered.connect(lambda: self.restore_requested.emit(records))
        export = menu.addMenu(self.btn_export.icon(), self.btn_export.text())
        self.fill_export_menu(export, lambda: [entry])
        menu.addSeparator()
        erase = menu.addAction(self.btn_erase.icon(), self.btn_erase.text())
        erase.setEnabled(self.is_mine(entry))
        erase.triggered.connect(lambda: self.erase([entry]))
        return menu

    def erase(self, entries: list[CatalogEntry]) -> None:
        """Erase services for good, after confirmation.

        :param entries: services to erase. The ones of the other users are ignored.
        :type entries: list[CatalogEntry]
        """
        mine = [entry for entry in entries if self.is_mine(entry)]
        if not mine:
            return
        texts = [
            self.tr(
                "Erase {} service(s) from the archive for good? This can't be undone."
            ).format(len(mine))
        ]
        if len(mine) < len(entries):
            texts.append(
                self.tr("Archived by somebody else, and kept: {}.").format(
                    len(entries) - len(mine)
                )
            )
        records = [
            record
            for entry in mine
            for record in entry.archived
            if self.archive.is_mine(record)
        ]
        if any(record.computer != self.archive.computer for record in records):
            texts.append(
                self.tr(
                    "The ones of your other computers are hidden now, and removed from "
                    "their files the next time that WebSerMan is opened there."
                )
            )
        button = QMessageBox.question(
            self,
            self.tr("Erase from the archive"),
            "\n\n".join(texts),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if button != QMessageBox.StandardButton.Yes:
            return
        try:
            self.archive.erase(records)
        except ArchiveError as err:
            QMessageBox.warning(
                self,
                self.tr("Erase from the archive"),
                self.tr("The archive could not be written: {}").format(err),
            )
        self.erased.emit()
