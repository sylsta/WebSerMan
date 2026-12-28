#! python3  # noqa: E265

"""Main plugin module: connects WebSerMan to the QGIS interface."""

# standard
from functools import partial
from pathlib import Path

# PyQGIS
from qgis.core import Qgis, QgsApplication, QgsSettings
from qgis.gui import QgisInterface
from qgis.PyQt.QtCore import QCoreApplication, QLocale, QTranslator, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QAction

# project
from WebSerMan.__about__ import (
    DIR_PLUGIN_ROOT,
    __icon_path__,
    __title__,
    __uri_homepage__,
)
from WebSerMan.gui.dlg_settings import PlgOptionsFactory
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

        # -- Actions
        self.action_help = QAction(
            QgsApplication.getThemeIcon("mActionHelpContents.svg"),
            self.tr("Help"),
            self.iface.mainWindow(),
        )
        self.action_help.triggered.connect(
            partial(QDesktopServices.openUrl, QUrl(__uri_homepage__))
        )

        # the page name must match the objectName set in gui/dlg_settings.py
        self.action_settings = QAction(
            QgsApplication.getThemeIcon("console/iconSettingsConsole.svg"),
            self.tr("Settings"),
            self.iface.mainWindow(),
        )
        self.action_settings.triggered.connect(
            lambda: self.iface.showOptionsDialog(currentPage=f"mOptionsPage{__title__}")
        )

        # -- Menu: "Web > WebSerMan"
        self.iface.addPluginToWebMenu(__title__, self.action_settings)
        self.iface.addPluginToWebMenu(__title__, self.action_help)

        # -- Help menu: "Help > Plugins"
        self.action_help_plugin_menu_documentation = QAction(
            QIcon(str(__icon_path__)),
            self.tr("{} - Documentation").format(__title__),
            self.iface.mainWindow(),
        )
        self.action_help_plugin_menu_documentation.triggered.connect(
            partial(QDesktopServices.openUrl, QUrl(__uri_homepage__))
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

    def unload(self) -> None:
        """Clean up everything set by initGui() and the constructor. Called by QGIS when
        the plugin is disabled, updated or uninstalled."""
        # -- Clean up menus
        self.iface.removePluginWebMenu(__title__, self.action_help)
        self.iface.removePluginWebMenu(__title__, self.action_settings)
        self.iface.pluginHelpMenu().removeAction(
            self.action_help_plugin_menu_documentation
        )

        # -- Clean up preferences panel in QGIS settings
        self.iface.unregisterOptionsWidgetFactory(self.options_factory)

        # -- Delete the actions: they are owned by the QGIS main window, so they would
        # otherwise pile up each time the plugin is reloaded
        for action in (
            self.action_settings,
            self.action_help,
            self.action_help_plugin_menu_documentation,
        ):
            action.deleteLater()

        # -- Stop translating
        if self.translator is not None:
            QCoreApplication.removeTranslator(self.translator)
            self.translator = None
