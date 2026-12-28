#! python3  # noqa: E265

"""Column of the names, in the lists of services: it takes all the width available."""

# PyQGIS
from qgis.PyQt.QtCore import QModelIndex, Qt
from qgis.PyQt.QtWidgets import (
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
)

# ############################################################################
# ########## Classes ###############
# ##################################


class NameDelegate(QStyledItemDelegate):
    """Shorten the names in their middle, unlike the texts of the other columns.

    The names of the services of a server often have the same beginning.
    """

    def initStyleOption(  # noqa: N802
        self, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        """Choose how a name is drawn. Called by Qt."""
        super().initStyleOption(option, index)
        option.textElideMode = Qt.TextElideMode.ElideMiddle


# ############################################################################
# ########## Functions #############
# ##################################


def fit_name_column(tree: QTreeWidget, minimum: int) -> None:
    """Give all the space that the other columns do not use to the first one.

    :param tree: list of services
    :type tree: QTreeWidget
    :param minimum: smallest width of the first column, in pixels
    :type minimum: int
    """
    header = tree.header()
    others = sum(map(header.sectionSize, range(1, header.count())))
    header.resizeSection(0, max(tree.viewport().width() - others, minimum))
