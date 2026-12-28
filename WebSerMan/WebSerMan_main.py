#! python3  # noqa: E265

"""Main plugin module: connects WebSerMan to the QGIS interface."""

# standard
from pathlib import Path

# PyQGIS
from qgis.core import Qgis, QgsApplication, QgsSettings
from qgis.gui import QgisInterface
from qgis.PyQt.QtCore import QCoreApplication, QLocale, Qt, QTranslator
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

# project
from WebSerMan.__about__ import (
    DIR_PLUGIN_ROOT,
    __icon_path__,
    __title__,
)
from WebSerMan.core.layer_uris import LayerSource
from WebSerMan.gui.dlg_settings import PlgOptionsFactory
from WebSerMan.gui.dock_catalog import CatalogDock
from WebSerMan.gui.online_help import open_help
from WebSerMan.toolbelt import PlgLogger

# ############################################################################
# ########## Classes ###############
# ##################################


class WebSerManPlugin:
    """Plugin class instantiated by QGIS through classFactory()."""

    def __init__(self, iface: QgisInterface) -> None:
        """Constructor. No UI element is created here: see initGui().

        :param iface: An interface instance that will be passed to this class which \
        provides the hook by which you can manipulate the QGIS application at run time.
        :type iface: QgisInterface
        """
        self.iface = iface
        self.log = PlgLogger().log

        # -- Translation
        # Only the language part of the locale is used ("fr_FR" -> "fr"). English is the
        # source language: it has no .qm file and is the fallback of any other language.
        self.locale: str = QgsSettings().value("locale/userLocale", QLocale().name())[
            0:2
        ]
        locale_path: Path = (
            DIR_PLUGIN_ROOT
            / "resources"
            / "i18n"
            / f"{__title__.lower()}_{self.locale}.qm"
        )
        self.log(
            message=f"Translation: {self.locale}, {locale_path}",
            log_level=Qgis.MessageLevel.NoLevel,
        )
        # Keep a reference to the translator: Qt does not take its ownership, so it would
        # be garbage-collected, and the translations lost, with a local variable.
        self.translator: QTranslator | None = None
        if locale_path.exists():
            self.translator = QTranslator()
            self.translator.load(str(locale_path.resolve()))
            QCoreApplication.installTranslator(self.translator)

    def initGui(self) -> None:  # noqa: N802
        """Set up plugin UI elements. Called by QGIS when the plugin is enabled."""

        # settings page within the QGIS preferences menu
        self.options_factory = PlgOptionsFactory()
        self.iface.registerOptionsWidgetFactory(self.options_factory)

        # -- Catalog panel. QGIS shows any new panel: hide it, so that it is only opened
        # on demand. QGIS restores it afterwards if it was open in the last session.
        self.dock_catalog = CatalogDock(self.iface.mainWindow())
        self.iface.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea, self.dock_catalog
        )
        # not setUserVisible(False), which does nothing before the QGIS window is displayed
        self.dock_catalog.hide()
        self.dock_catalog.opened.connect(self.dock_catalog.load_if_needed)
        self.dock_catalog.settings_requested.connect(self.open_settings)
        self.dock_catalog.layers_requested.connect(self.add_layers)
        self.dock_catalog.project_requested.connect(self.open_project)
        # refreshes the browser and the data source manager
        self.dock_catalog.connections_changed.connect(self.iface.reloadConnections)
        self.options_factory.settings_applied.connect(
            self.dock_catalog.on_settings_changed
        )

        # -- Actions
        self.action_catalog = QAction(
            QIcon(str(__icon_path__)),
            self.tr("Web services catalog"),
            self.iface.mainWindow(),
        )
        # checked when the panel is visible
        self.action_catalog.setCheckable(True)
        self.dock_catalog.setToggleVisibilityAction(self.action_catalog)

        self.action_help = QAction(
            QgsApplication.getThemeIcon("mActionHelpContents.svg"),
            self.tr("Online help"),
            self.iface.mainWindow(),
        )
        # without the "checked" argument of the signal
        self.action_help.triggered.connect(lambda: open_help())

        self.action_settings = QAction(
            QgsApplication.getThemeIcon("console/iconSettingsConsole.svg"),
            self.tr("Settings"),
            self.iface.mainWindow(),
        )
        self.action_settings.triggered.connect(self.open_settings)

        # -- Menu: "Plugins > WebSerMan"
        self.iface.addPluginToMenu(__title__, self.action_catalog)
        self.iface.addPluginToMenu(__title__, self.action_settings)
        self.iface.addPluginToMenu(__title__, self.action_help)

        # -- "Plugins" toolbar of QGIS: the button stays down when the panel is visible
        self.iface.addToolBarIcon(self.action_catalog)

        # QGIS creates the "WebSerMan" submenu without icon and does not return it: find it
        # from one of its actions
        for menu_action in self.iface.pluginMenu().actions():
            submenu = menu_action.menu()
            if submenu is not None and self.action_catalog in submenu.actions():
                submenu.setIcon(QIcon(str(__icon_path__)))
                break

        # -- Help menu: "Help > Plugins"
        self.action_help_plugin_menu_documentation = QAction(
            QIcon(str(__icon_path__)),
            self.tr("{} - Documentation").format(__title__),
            self.iface.mainWindow(),
        )
        self.action_help_plugin_menu_documentation.triggered.connect(
            lambda: open_help()
        )
        self.iface.pluginHelpMenu().addAction(
            self.action_help_plugin_menu_documentation
        )

    def tr(self, message: str) -> str:
        """Get the translation for a string using Qt translation API.

        The class name is the translation context: it is also the one that pylupdate
        writes into the .ts files.

        :param message: string to be translated.
        :type message: str

        :returns: Translated version of message.
        :rtype: str
        """
        return QCoreApplication.translate(self.__class__.__name__, message)

    def open_settings(self) -> None:
        """Open the QGIS options at the page of the plugin."""
        # the page name must match the objectName set in gui/dlg_settings.py
        self.iface.showOptionsDialog(currentPage=f"mOptionsPage{__title__}")

    def add_layers(self, layers: list[LayerSource]) -> None:
        """Add layers to the project, as the QGIS browser does.

        :param layers: layers to add, in the order wished in the legend
        :type layers: list[LayerSource]
        """
        # QGIS adds each layer above the current one, and itself reports the invalid ones
        for layer in reversed(layers):
            if layer.layer_type == "raster":
                self.iface.addRasterLayer(layer.uri, layer.name, layer.provider)
            elif layer.layer_type == "vector":
                self.iface.addVectorLayer(layer.uri, layer.name, layer.provider)
            else:
                self.iface.addVectorTileLayer(layer.uri, layer.name)

    def open_project(self, path: str) -> None:
        """Open a project, in place of the current one.

        :param path: .qgs or .qgz file
        :type path: str
        """
        if not Path(path).is_file():
            self.log(
                message=self.tr("This project is not available: {}").format(path),
                log_level=Qgis.MessageLevel.Warning,
                push=True,
            )
            return
        # QGIS does not ask to save the current project when a plugin opens another one: a
        # new project is created first, which does it. False if the user cancels.
        if self.iface.newProject(True):
            self.iface.addProject(path)

    def unload(self) -> None:
        """Clean up everything set by initGui() and the constructor. Called by QGIS when
        the plugin is disabled, updated or uninstalled."""
        # -- Clean up the toolbar and the menus
        self.iface.removeToolBarIcon(self.action_catalog)
        self.iface.removePluginMenu(__title__, self.action_help)
        self.iface.removePluginMenu(__title__, self.action_settings)
        self.iface.removePluginMenu(__title__, self.action_catalog)
        self.iface.pluginHelpMenu().removeAction(
            self.action_help_plugin_menu_documentation
        )

        # -- Remove the catalog panel
        self.dock_catalog.stop_search()
        self.dock_catalog.tester.stop()
        self.iface.removeDockWidget(self.dock_catalog)
        self.dock_catalog.deleteLater()

        # -- Clean up preferences panel in QGIS settings
        self.iface.unregisterOptionsWidgetFactory(self.options_factory)

        # -- Delete the actions: they are owned by the QGIS main window, so they would
        # otherwise pile up each time the plugin is reloaded
        for action in (
            self.action_catalog,
            self.action_settings,
            self.action_help,
            self.action_help_plugin_menu_documentation,
        ):
            action.deleteLater()

        # -- Stop translating
        if self.translator is not None:
            QCoreApplication.removeTranslator(self.translator)
            self.translator = None
