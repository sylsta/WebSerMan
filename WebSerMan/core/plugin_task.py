#! python3  # noqa: E265

"""Search in the plugins in the background, so that QGIS stays usable."""

# standard
from collections.abc import Iterable

# PyQGIS
from qgis.core import QgsTask
from qgis.PyQt.QtCore import QCoreApplication, pyqtSignal

# project
from WebSerMan.core.plugin_scanner import PluginScan, scan_plugins
from WebSerMan.core.profile_scanner import ScannedProfile

# ############################################################################
# ########## Classes ###############
# ##################################


class PluginTask(QgsTask):
    """Task that reads the files of the plugins, see scan_plugins()."""

    # The search is finished: PluginScan, or None if it was stopped or if it failed.
    # Emitted in the main thread.
    scanned = pyqtSignal(object)

    def __init__(self, profiles: Iterable[ScannedProfile]) -> None:
        """Constructor.

        :param profiles: profiles that contain the plugins
        :type profiles: Iterable[ScannedProfile]
        """
        super().__init__(
            QCoreApplication.translate(
                "PluginTask", "Search for web services in the plugins"
            ),
            QgsTask.Flag.CanCancel,
        )
        self.profiles = list(profiles)
        self.result: PluginScan | None = None
        self.error: Exception | None = None

    def run(self) -> bool:
        """Search, in another thread: nothing is displayed here."""
        try:
            self.result = scan_plugins(self.profiles, self.isCanceled)
        except Exception as err:
            # QGIS would crash: an unexpected file must only stop the search
            self.error = err
        return self.error is None and not self.isCanceled()

    def finished(self, result: bool) -> None:
        """Called by QGIS in the main thread.

        :param result: value returned by run()
        :type result: bool
        """
        self.scanned.emit(self.result if result else None)
