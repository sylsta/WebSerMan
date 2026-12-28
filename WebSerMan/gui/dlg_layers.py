#! python3  # noqa: E265

"""Window that lists the layers of a service, to add some of them to the project."""

# standard
from collections.abc import Callable
from html import escape
from pathlib import Path
from typing import Any

# PyQGIS
from qgis.core import QgsCoordinateReferenceSystem, QgsProject, QgsSettings
from qgis.PyQt import uic
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QMessageBox,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QWidget,
)

# project
from WebSerMan.core import service_layers
from WebSerMan.core.catalog import SERVICE_LABELS
from WebSerMan.core.layer_uris import (
    LayerChoices,
    LayerSource,
    has_secrets,
    layer_source,
    usable_authentication,
)
from WebSerMan.core.service_layers import Content, Folder, Layer
from WebSerMan.gui.labels import service_label
from WebSerMan.gui.layer_loader import LayerLoader

# ############################################################################
# ########## Globals ###############
# ##################################

COLUMN_TITLE: int = 0
COLUMN_NAME: int = 1

# what a line is: a Layer, a Folder or nothing
CONTENT_ROLE = Qt.ItemDataRole.UserRole
# text in which the search is done
SEARCH_ROLE = Qt.ItemDataRole.UserRole + 1

# beyond, the names of the CRS take too long to find
MAX_NAMED_CRS: int = 300

# choice made in the window of QGIS that adds WFS layers
EXTENT_SETTING: str = "Windows/WFSSourceSelect/FeatureCurrentViewExtent"

# ############################################################################
# ########## Functions #############
# ##################################


def confirm_secrets(parent: QWidget, options: dict[str, Any]) -> bool:
    """Ask before writing a password or a key in the project.

    :param parent: window that asks
    :type parent: QWidget
    :param options: options of the connection
    :type options: dict[str, Any]

    :return: True if there is none, or if the user accepts
    :rtype: bool
    """
    if not has_secrets(options):
        return True
    button = QMessageBox.question(
        parent,
        QCoreApplication.translate("LayersDialog", "Password or key in the project"),
        QCoreApplication.translate(
            "LayersDialog",
            "The project will contain the password or the key of this service: anyone who "
            "receives the project file will be able to read it. Do you want to continue?",
        ),
    )
    return button == QMessageBox.StandardButton.Yes


# ############################################################################
# ########## Classes ###############
# ##################################


class LayersDialog(QDialog):
    """List of the layers of a service. The ones checked are in "sources" at the end."""

    def __init__(
        self,
        service: str,
        name: str,
        options: dict[str, Any],
        displayed_url: Callable[[str], str],
        ask_secrets: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        """Constructor. The server is requested at once.

        :param service: type of service, one of LISTED_SERVICES
        :type service: str
        :param name: name of the connection
        :type name: str
        :param options: options of the connection, see find_source()
        :type options: dict[str, Any]
        :param displayed_url: function that hides the secrets of a URL
        :type displayed_url: Callable[[str], str]
        :param ask_secrets: ask before writing a password or a key in the project
        :type ask_secrets: bool
        :param parent: parent widget
        :type parent: QWidget | None
        """
        super().__init__(parent)
        uic.loadUi(Path(__file__).parent / f"{Path(__file__).stem}.ui", self)
        self.options = options
        self.ask_secrets = ask_secrets
        self.project_crs: str = QgsProject.instance().crs().authid()
        # layers to add, filled when the window is accepted
        self.sources: list[LayerSource] = []
        self.pending: int = 0

        self.lbl_service.setText(
            f"<b>{escape(name)}</b> ({escape(service_label(service))})<br>"
            f"{escape(displayed_url(options['url']))}"
        )
        self.lbl_authentication.setVisible(
            bool(options.get("authcfg")) and not usable_authentication(options)
        )
        self.tree.setColumnWidth(COLUMN_TITLE, 400)

        # -- Options, according to the type of service
        is_wms = service == SERVICE_LABELS["wms"]
        is_wfs = service == SERVICE_LABELS["wfs"]
        is_arcgis = service == SERVICE_LABELS["arcgisfeatureserver"]
        for widgets, visible in (
            ((self.lbl_crs, self.cbb_crs), is_wms or is_wfs),
            ((self.lbl_format, self.cbb_format), is_wms),
            ((self.lbl_arcgis, self.cbb_arcgis), is_arcgis),
            ((self.chk_extent,), is_wfs),
        ):
            for widget in widgets:
                widget.setVisible(visible)
        self.chk_extent.setChecked(QgsSettings().value(EXTENT_SETTING, True, type=bool))

        self.btn_ok = self.btn_box.button(QDialogButtonBox.StandardButton.Ok)
        self.btn_box.accepted.connect(self.accept)
        self.btn_box.rejected.connect(self.reject)
        self.txt_search.textChanged.connect(self.filter_layers)
        self.tree.itemChanged.connect(self.update_options)
        self.tree.itemExpanded.connect(self.open_folder)

        self.loader = LayerLoader(options, self)
        self.loader.loaded.connect(self.on_loaded)
        self.loader.failed.connect(self.on_failed)
        # without this, the requests would go on after the window is closed
        self.finished.connect(self.loader.stop)
        self.update_options()
        self._set_pending(1)
        self.loader.start(service)

    # -- List ----------------------------------------------------------------

    def _set_pending(self, change: int) -> None:
        """Count the requests in progress."""
        self.pending += change
        self.progress.setVisible(self.pending > 0)

    def on_loaded(self, item: QTreeWidgetItem | None, content: Content) -> None:
        """Display the layers of the service, or of a folder.

        :param item: folder opened, None for the service itself
        :type item: QTreeWidgetItem | None
        :param content: what the server sent
        :type content: Content
        """
        parent = item or self.tree.invisibleRootItem()
        self.tree.blockSignals(True)
        self._add_content(parent, content)
        self.tree.blockSignals(False)
        self._set_pending(-1)
        self.filter_layers()
        if parent.childCount():
            if item is None:
                self._expand_groups()
            return
        text = self.tr("No layer that QGIS can open.")
        if item is None:
            self.lbl_status.setText(text)
        else:
            self._add_note(item, text)

    def on_failed(self, item: QTreeWidgetItem | None, text: str) -> None:
        """Tell why there is no list.

        :param item: folder opened, None for the service itself
        :type item: QTreeWidgetItem | None
        :param text: explanation
        :type text: str
        """
        self._set_pending(-1)
        text = self.tr("The layers could not be listed: {}").format(text)
        if item is None:
            self.lbl_status.setText(text)
        else:
            self._add_note(item, text)

    def open_folder(self, item: QTreeWidgetItem) -> None:
        """Request the content of a folder of an ArcGIS server, the first time.

        :param item: line opened
        :type item: QTreeWidgetItem
        """
        folder = item.data(COLUMN_TITLE, CONTENT_ROLE)
        if isinstance(folder, Folder) and not item.childCount():
            # requested once, even if the line is closed and opened again
            item.setData(COLUMN_TITLE, CONTENT_ROLE, None)
            self._set_pending(1)
            self.loader.open_folder(item, folder.url)

    def _add_note(self, item: QTreeWidgetItem, text: str) -> None:
        """Write a text in a folder without layer."""
        note = QTreeWidgetItem(item, [text])
        note.setFirstColumnSpanned(True)
        note.setFlags(Qt.ItemFlag.NoItemFlags)

    def _add_content(self, parent: QTreeWidgetItem, content: Content) -> None:
        """Add lines to the list."""
        # last line met for each group: the layers follow the group that contains them
        groups: dict[tuple[str, ...], QTreeWidgetItem] = {(): parent}
        for layer in content.layers:
            for depth in range(1, len(layer.parents) + 1):
                path = layer.parents[:depth]
                if path not in groups:
                    groups[path] = self._add_item(groups[path[:-1]], path[-1])
            item = self._add_item(groups[layer.parents], self._layer_title(layer))
            item.setText(COLUMN_NAME, layer.name)
            item.setData(COLUMN_TITLE, CONTENT_ROLE, layer)
            item.setData(
                COLUMN_TITLE,
                SEARCH_ROLE,
                f"{layer.title}\n{layer.name}\n{layer.abstract}".casefold(),
            )
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(COLUMN_TITLE, Qt.CheckState.Unchecked)
            if layer.abstract:
                # escaped: Qt would display the HTML of the server
                item.setToolTip(COLUMN_TITLE, f"<p>{escape(layer.abstract)}</p>")
            groups[(*layer.parents, layer.title)] = item
        for folder in content.folders:
            item = self._add_item(parent, folder.title)
            item.setData(COLUMN_TITLE, CONTENT_ROLE, folder)
            item.setChildIndicatorPolicy(
                QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator
            )

    def _add_item(self, parent: QTreeWidgetItem, title: str) -> QTreeWidgetItem:
        """Add a line that has no box."""
        item = QTreeWidgetItem(parent, [title])
        item.setData(COLUMN_TITLE, SEARCH_ROLE, title.casefold())
        return item

    def _layer_title(self, layer: Layer) -> str:
        """Text displayed for a layer."""
        if layer.kind == service_layers.ARCGIS_LAYER and not layer.name:
            return self.tr("All the layers, in a single image")
        return layer.title

    def _expand_groups(self) -> None:
        """Open the first levels until there is a choice to make."""
        parent = self.tree.invisibleRootItem()
        while parent.childCount() == 1:
            parent = parent.child(0)
            # an ArcGIS folder is requested at the same time
            self.tree.expandItem(parent)

    def _items(self) -> list[QTreeWidgetItem]:
        """All the lines, in the order of the list."""
        items = []
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            items.append(iterator.value())
            iterator += 1
        return items

    def filter_layers(self) -> None:
        """Only display the layers that contain all the words of the search."""
        words = self.txt_search.text().casefold().split()

        def show(item: QTreeWidgetItem, inherited: bool) -> bool:
            """Display a line if it is found, or the group or a layer of it."""
            text = item.data(COLUMN_TITLE, SEARCH_ROLE) or ""
            found = inherited or all(word in text for word in words)
            visible = found
            for index in range(item.childCount()):
                visible = show(item.child(index), found) or visible
            item.setHidden(not visible)
            if words and visible and not found:
                item.setExpanded(True)
            return visible

        root = self.tree.invisibleRootItem()
        displayed = [show(root.child(i), False) for i in range(root.childCount())]
        if displayed:
            self.lbl_status.setText(
                "" if any(displayed) else self.tr("No layer matches the search.")
            )

    # -- Choices -------------------------------------------------------------

    def checked_layers(self) -> list[Layer]:
        """Layers to add, in the order of the list. The hidden ones are included."""
        return [
            layer
            for item in self._items()
            if isinstance(layer := item.data(COLUMN_TITLE, CONTENT_ROLE), Layer)
            and item.checkState(COLUMN_TITLE) == Qt.CheckState.Checked
        ]

    def update_options(self) -> None:
        """Adapt the options to the checked layers."""
        layers = self.checked_layers()
        self.btn_ok.setEnabled(bool(layers))
        self.btn_ok.setText(
            self.tr("Add ({})").format(len(layers)) if layers else self.tr("Add")
        )
        self.cbb_arcgis.setEnabled(
            any(layer.features and layer.image for layer in layers)
        )

        codes = self._common([list(item.matrix_sets or item.crs) for item in layers])
        if self.project_crs in codes:
            codes.remove(self.project_crs)
            codes.insert(0, self.project_crs)
        names = {}
        if len(codes) <= MAX_NAMED_CRS:
            for code in codes:
                description = QgsCoordinateReferenceSystem(code).description()
                names[code] = f"{code} - {description}" if description else code
        self._fill_choices(
            self.cbb_crs,
            {service_layers.choose_crs(item, "", self.project_crs) for item in layers},
            {code: names.get(code, code) for code in codes},
        )
        formats = self._common([list(layer.formats) for layer in layers])
        wanted = str(self.options.get("default-image-format") or "")
        self._fill_choices(
            self.cbb_format,
            {service_layers.choose_format(layer, wanted) for layer in layers},
            {name: name for name in formats},
        )

    @staticmethod
    def _common(lists: list[list[str]]) -> list[str]:
        """Values that are in all the lists, in the order of the first one."""
        if not lists:
            return []
        others = [set(values) for values in lists[1:]]
        return [value for value in lists[0] if all(value in item for item in others)]

    def _fill_choices(
        self, combobox: QComboBox, automatic: set[str], choices: dict[str, str]
    ) -> None:
        """Fill a list of choices, and keep the current one if it is still possible.

        :param combobox: list to fill
        :type combobox: QComboBox
        :param automatic: values that the plugin would choose for the checked layers
        :type automatic: set[str]
        :param choices: values and texts
        :type choices: dict[str, str]
        """
        current = combobox.currentData()
        text = self.tr("Automatic")
        if len(automatic) == 1 and (value := next(iter(automatic))):
            text = self.tr("Automatic ({})").format(value)
        combobox.clear()
        combobox.addItem(text, "")
        for value, label in choices.items():
            combobox.addItem(label, value)
        combobox.setCurrentIndex(max(0, combobox.findData(current)))
        combobox.setEnabled(bool(choices))

    def accept(self) -> None:
        """Prepare the layers, after confirmation if the project will contain a key."""
        layers = self.checked_layers()
        if not layers:
            return
        if self.ask_secrets and not confirm_secrets(self, self.options):
            return
        choices = LayerChoices(
            crs=self.cbb_crs.currentData() or "",
            image_format=self.cbb_format.currentData() or "",
            in_extent=self.chk_extent.isChecked(),
            as_image=self.cbb_arcgis.currentIndex() == 1,
        )
        self.sources = [
            layer_source(layer, self.options, choices, self.project_crs)
            for layer in layers
        ]
        super().accept()
