#! python3  # noqa E265

"""Load and unload the plugin with a mocked QGIS interface.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_plugin_load
"""

# standard library
from unittest.mock import MagicMock, patch

# PyQGIS
from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import QMainWindow, QMenu, QWidget
from qgis.testing import start_app, unittest

# project
from WebSerMan import classFactory
from WebSerMan.gui.dlg_settings import ConfigOptionsPage

# ############################################################################
# ########## Classes #############
# ################################


class TestPluginLoad(unittest.TestCase):
    """Test the plugin life cycle."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application: widgets can't be created without it."""
        super().setUpClass()
        start_app()

    def setUp(self) -> None:
        """Prepare a QGIS interface limited to what the plugin needs."""
        self.previous_locale = QgsSettings().value("locale/userLocale")
        self.window = QMainWindow()
        self.help_menu = QMenu(self.window)
        self.iface = MagicMock()
        self.iface.mainWindow.return_value = self.window
        self.iface.pluginHelpMenu.return_value = self.help_menu

    def tearDown(self) -> None:
        """Restore the locale changed by the tests."""
        if self.previous_locale is None:
            QgsSettings().remove("locale/userLocale")
        else:
            QgsSettings().setValue("locale/userLocale", self.previous_locale)

    def test_load_and_unload(self) -> None:
        """Everything added to the interface must be removed by unload()."""
        plugin = classFactory(self.iface)
        plugin.initGui()
        self.assertEqual(self.iface.addPluginToMenu.call_count, 3)
        self.assertEqual(len(self.help_menu.actions()), 1)
        action = plugin.action_catalog
        self.iface.addToolBarIcon.assert_called_once_with(action)
        self.assertFalse(action.icon().pixmap(24, 24).isNull())

        plugin.unload()
        self.assertEqual(self.iface.removePluginMenu.call_count, 3)
        self.iface.removeToolBarIcon.assert_called_once_with(action)
        self.assertEqual(len(self.help_menu.actions()), 0)
        self.iface.removeDockWidget.assert_called_once_with(plugin.dock_catalog)
        self.iface.unregisterOptionsWidgetFactory.assert_called_once_with(
            plugin.options_factory
        )

    def test_french_translation(self) -> None:
        """The compiled French translation applies to the code and to the .ui forms."""
        QgsSettings().setValue("locale/userLocale", "fr_FR")
        plugin = classFactory(self.iface)
        plugin.initGui()
        self.assertEqual(plugin.action_settings.text(), "Paramètres")

        parent = QWidget()
        page = ConfigOptionsPage(parent)
        self.assertEqual(page.btn_report.text(), "Signaler un problème")

        plugin.unload()
        self.assertEqual(
            QCoreApplication.translate("WebSerManPlugin", "Settings"), "Settings"
        )

    def test_online_help(self) -> None:
        """The menu opens the documentation in the language of QGIS."""
        plugin = classFactory(self.iface)
        plugin.initGui()
        for locale, expected in (
            ("fr_FR", "https://webserman.readthedocs.io/page/fr/"),
            ("en_US", "https://webserman.readthedocs.io/"),
            ("de_DE", "https://webserman.readthedocs.io/"),
        ):
            QgsSettings().setValue("locale/userLocale", locale)
            with patch("WebSerMan.gui.online_help.QDesktopServices.openUrl") as opened:
                plugin.action_help.trigger()
            self.assertEqual(opened.call_args.args[0].toString(), expected)
        plugin.unload()

    def test_english_is_the_fallback(self) -> None:
        """A language without translation gets the English source texts."""
        QgsSettings().setValue("locale/userLocale", "de_DE")
        plugin = classFactory(self.iface)
        plugin.initGui()
        self.assertIsNone(plugin.translator)
        self.assertEqual(plugin.action_settings.text(), "Settings")
        plugin.unload()


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
