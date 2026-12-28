#! python3  # noqa E265

"""
Usage from the repo root folder:

.. code-block:: bash

    # for whole tests
    python -m unittest tests.qgis.test_plg_preferences
    # for specific test
    python -m unittest tests.qgis.test_plg_preferences.TestPlgPreferences.test_plg_preferences_structure
"""

# standard library
import os
from unittest.mock import patch

# PyQGIS
from qgis.PyQt.QtWidgets import QMessageBox
from qgis.testing import start_app, unittest

# project
from tests.qgis.test_archive import ArchiveCase
from WebSerMan.__about__ import __version__
from WebSerMan.core import archive as module
from WebSerMan.core.archive import Archive, ArchiveSettings, read_archive_settings
from WebSerMan.gui import dlg_settings
from WebSerMan.gui.dlg_settings import ConfigOptionsPage
from WebSerMan.toolbelt.preferences import (
    PREFIX_ENV_VARIABLE,
    PlgOptionsManager,
    PlgSettingsStructure,
)

# ############################################################################
# ########## Classes #############
# ################################


class TestPlgPreferences(unittest.TestCase):
    def test_plg_preferences_structure(self):
        """Test settings types and default values."""
        settings = PlgSettingsStructure()

        # global
        self.assertTrue(hasattr(settings, "debug_mode"))
        self.assertIsInstance(settings.debug_mode, bool)
        self.assertEqual(settings.debug_mode, False)

        self.assertIs(settings.scan_other_users, False)
        self.assertIs(settings.scan_plugins, False)
        self.assertIs(settings.mask_secrets, True)

        self.assertTrue(hasattr(settings, "version"))
        self.assertIsInstance(settings.version, str)
        self.assertEqual(settings.version, __version__)

    def test_save_and_reload(self):
        """Saved values are read back, with their type."""
        manager = PlgOptionsManager()
        self.addCleanup(manager.save_from_object, PlgSettingsStructure())
        manager.save_from_object(
            PlgSettingsStructure(scan_other_users=True, mask_secrets=False)
        )
        settings = manager.get_plg_settings()
        self.assertIs(settings.scan_other_users, True)
        self.assertIs(settings.mask_secrets, False)

    def test_bool_env_variable(self):
        """Test settings with environment value."""
        manager = PlgOptionsManager()
        with patch.dict(
            os.environ, {f"{PREFIX_ENV_VARIABLE}DEBUG_MODE": "true"}, clear=True
        ):
            settings = manager.get_plg_settings()
            self.assertEqual(settings.debug_mode, True)

        with patch.dict(
            os.environ, {f"{PREFIX_ENV_VARIABLE}DEBUG_MODE": "false"}, clear=True
        ):
            settings = manager.get_plg_settings()
            self.assertEqual(settings.debug_mode, False)

        with patch.dict(
            os.environ, {f"{PREFIX_ENV_VARIABLE}DEBUG_MODE": "on"}, clear=True
        ):
            settings = manager.get_plg_settings()
            self.assertEqual(settings.debug_mode, True)

        with patch.dict(
            os.environ, {f"{PREFIX_ENV_VARIABLE}DEBUG_MODE": "off"}, clear=True
        ):
            settings = manager.get_plg_settings()
            self.assertEqual(settings.debug_mode, False)

        with patch.dict(
            os.environ, {f"{PREFIX_ENV_VARIABLE}DEBUG_MODE": "1"}, clear=True
        ):
            settings = manager.get_plg_settings()
            self.assertEqual(settings.debug_mode, True)

        with patch.dict(
            os.environ, {f"{PREFIX_ENV_VARIABLE}DEBUG_MODE": "0"}, clear=True
        ):
            settings = manager.get_plg_settings()
            self.assertEqual(settings.debug_mode, False)

        with patch.dict(
            os.environ,
            {f"{PREFIX_ENV_VARIABLE}DEBUG_MODE": "invalid_value"},
            clear=True,
        ):
            settings = manager.get_plg_settings()
            self.assertEqual(settings.debug_mode, False)


class TestArchiveSettings(ArchiveCase):
    """Settings of the archive, in the page of the QGIS options."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application: widgets can't be created without it."""
        super().setUpClass()
        start_app()

    def test_change_folder(self) -> None:
        """The archive is moved after a confirmation, without its keys."""
        patcher = patch.object(dlg_settings, "default_folder", module.default_folder)
        patcher.start()
        self.addCleanup(patcher.stop)
        page = ConfigOptionsPage(None)
        self.addCleanup(page.deleteLater)
        old = Archive(read_archive_settings())
        old.add([self.record()])
        self.assertEqual(page.fw_archive_folder.filePath(), "")
        self.assertTrue(page.opt_archive_secrets.isChecked())
        with patch.object(QMessageBox, "question") as question:
            page.apply_archive()
            question.assert_not_called()

            page.fw_archive_folder.setFilePath(str(self.shared))
            self.assertFalse(page.opt_archive_secrets.isChecked())
            question.return_value = QMessageBox.StandardButton.No
            page.apply_archive()
            self.assertTrue(old.path.exists())
            self.assertEqual(page.fw_archive_folder.filePath(), "")

            page.fw_archive_folder.setFilePath(str(self.shared))
            page.txt_archive_owner.setText("Zoé")
            question.return_value = QMessageBox.StandardButton.Yes
            page.apply_archive()
        self.assertFalse(old.path.exists())
        settings = read_archive_settings()
        self.assertEqual(settings, ArchiveSettings(self.shared, "Zoé", False))
        (record,) = Archive(settings).read().records
        self.assertEqual((record.owner, record.without_secrets), ("Zoé", True))

        # a folder that does not exist is refused
        page.fw_archive_folder.setFilePath(str(self.root / "missing"))
        with patch.object(QMessageBox, "warning") as warning:
            page.apply_archive()
        warning.assert_called_once()
        self.assertEqual(read_archive_settings(), settings)
        self.assertEqual(page.fw_archive_folder.filePath(), str(self.shared))


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
