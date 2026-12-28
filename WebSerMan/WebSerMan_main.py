#! python3  # noqa: E265

"""Main plugin module: connects WebSerMan to the QGIS interface."""

# standard
from functools import partial
from pathlib import Path

# PyQGIS
from qgis.core import Qgis, QgsApplication, QgsSettings
from qgis.gui import QgisInterface
from qgis.PyQt.QtCore import QCoreApplication, QLocale, Qt, QTranslator, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QAction

# project
from WebSerMan.__about__ import (
    DIR_PLUGIN_ROOT,
    __icon_path__,
    __title__,
    __uri_homepage__,
)
from WebSerMan.core.profile_scanner import scan_profiles
from WebSerMan.core.secrets import mask_secrets
from WebSerMan.gui.dlg_settings import PlgOptionsFactory
from WebSerMan.gui.dock_catalog import CatalogDock
from WebSerMan.gui.labels import service_label
from WebSerMan.toolbelt import PlgLogger, PlgOptionsManager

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

        # -- Catalog panel. QGIS shows any new panel: hide it, so that the profiles are only
        # read on demand. QGIS restores it afterwards if it was open in the last session.
        self.dock_catalog = CatalogDock(self.iface.mainWindow())
        self.iface.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea, self.dock_catalog
        )
        self.dock_catalog.setUserVisible(False)
        self.dock_catalog.opened.connect(self.dock_catalog.scan_if_needed)
        self.dock_catalog.settings_requested.connect(self.open_settings)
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

        self.action_scan = QAction(
            QIcon(str(__icon_path__)),
            self.tr("Scan Profiles"),
            self.iface.mainWindow(),
        )
        self.action_scan.triggered.connect(self.scan_profiles)

        self.action_help = QAction(
            QgsApplication.getThemeIcon("mActionHelpContents.svg"),
            self.tr("Help"),
            self.iface.mainWindow(),
        )
        self.action_help.triggered.connect(
            partial(QDesktopServices.openUrl, QUrl(__uri_homepage__))
        )

        self.action_settings = QAction(
            QgsApplication.getThemeIcon("console/iconSettingsConsole.svg"),
            self.tr("Settings"),
            self.iface.mainWindow(),
        )
        self.action_settings.triggered.connect(self.open_settings)

        # -- Menu: "Plugins > WebSerMan"
        self.iface.addPluginToMenu(__title__, self.action_catalog)
        self.iface.addPluginToMenu(__title__, self.action_scan)
        self.iface.addPluginToMenu(__title__, self.action_settings)
        self.iface.addPluginToMenu(__title__, self.action_help)

        # QGIS creates the "WebSerMan" submenu without icon and does not return it: find it
        # from one of its actions
        for menu_action in self.iface.pluginMenu().actions():
            submenu = menu_action.menu()
            if submenu is not None and self.action_scan in submenu.actions():
                submenu.setIcon(QIcon(str(__icon_path__)))
                break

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

    def open_settings(self) -> None:
        """Open the QGIS options at the page of the plugin."""
        # the page name must match the objectName set in gui/dlg_settings.py
        self.iface.showOptionsDialog(currentPage=f"mOptionsPage{__title__}")

    def scan_profiles(self) -> None:
        """List in the QGIS Python console the URLs of the web services found in the
        QGIS profiles of the user and, if enabled in the settings, of the other users.
        """
        # QGIS redirects print() to the console only once the console has been opened. The
        # action toggles the console, and is checked when the console is visible.
        action_console = self.iface.actionShowPythonDialog()
        if not action_console.isChecked():
            action_console.trigger()

        print(f"\n=== {__title__} - {self.tr('Scan Profiles')} ===")
        settings = PlgOptionsManager.get_plg_settings()
        result = scan_profiles(other_users=settings.scan_other_users)
        has_masked_url = False
        for profile in result.profiles:
            print(f"\n[{profile.application}] {profile.name} ({profile.path})")
            for settings_file in profile.unreadable_files:
                print("  " + self.tr("Unreadable file: {}").format(settings_file))
            for service in profile.services:
                url = (
                    mask_secrets(service.url) if settings.mask_secrets else service.url
                )
                has_masked_url = has_masked_url or url != service.url
                print(f"  {service_label(service.service)} | {service.name} | {url}")
            if not profile.services and not profile.unreadable_files:
                print("  " + self.tr("No web service"))

        if has_masked_url:
            print(
                "\n"
                + self.tr(
                    "*** : hidden password or key. The settings of the plugin allow to "
                    "display it."
                )
            )

        if result.denied_paths:
            print("\n" + self.tr("Access denied, not scanned:"))
            for path in result.denied_paths:
                print(f"  {path}")

        print(
            "\n"
            + self.tr("Profiles: {} - Web services: {}").format(
                len(result.profiles),
                sum(len(profile.services) for profile in result.profiles),
            )
        )

    def unload(self) -> None:
        """Clean up everything set by initGui() and the constructor. Called by QGIS when
        the plugin is disabled, updated or uninstalled."""
        # -- Clean up menus
        self.iface.removePluginMenu(__title__, self.action_help)
        self.iface.removePluginMenu(__title__, self.action_settings)
        self.iface.removePluginMenu(__title__, self.action_scan)
        self.iface.removePluginMenu(__title__, self.action_catalog)
        self.iface.pluginHelpMenu().removeAction(
            self.action_help_plugin_menu_documentation
        )

        # -- Remove the catalog panel
        self.iface.removeDockWidget(self.dock_catalog)
        self.dock_catalog.deleteLater()

        # -- Clean up preferences panel in QGIS settings
        self.iface.unregisterOptionsWidgetFactory(self.options_factory)

        # -- Delete the actions: they are owned by the QGIS main window, so they would
        # otherwise pile up each time the plugin is reloaded
        for action in (
            self.action_catalog,
            self.action_scan,
            self.action_settings,
            self.action_help,
            self.action_help_plugin_menu_documentation,
        ):
            action.deleteLater()

        # -- Stop translating
        if self.translator is not None:
            QCoreApplication.removeTranslator(self.translator)
            self.translator = None
