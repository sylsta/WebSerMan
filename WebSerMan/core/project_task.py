#! python3  # noqa: E265

"""Search in the projects in the background, so that QGIS stays usable."""

# standard
import time
from collections.abc import Iterable

# PyQGIS
from qgis.core import QgsTask
from qgis.PyQt.QtCore import QCoreApplication, pyqtSignal

# project
from WebSerMan.core.catalog import Project
from WebSerMan.core.profile_scanner import ScannedProfile
from WebSerMan.core.project_reader import CanceledError
from WebSerMan.core.project_scanner import ProjectScan, scan_projects
from WebSerMan.core.project_settings import ProjectSettings

# ############################################################################
# ########## Globals ###############
# ##################################

# time between two updates of the number of projects displayed, in seconds
PROGRESS_INTERVAL: float = 0.3

# ############################################################################
# ########## Classes ###############
# ##################################


class ProjectTask(QgsTask):
    """Task that reads the projects, see scan_projects()."""

    # The search is finished: ProjectScan, or None if it was stopped or if it failed.
    # Emitted in the main thread.
    scanned = pyqtSignal(object)
    # number of projects read so far
    progressed = pyqtSignal(int)

    def __init__(
        self,
        settings: ProjectSettings,
        profiles: Iterable[ScannedProfile],
        previous: Iterable[Project],
    ) -> None:
        """Constructor.

        :param settings: where to search
        :type settings: ProjectSettings
        :param profiles: profiles that contain the recent projects
        :type profiles: Iterable[ScannedProfile]
        :param previous: projects already read
        :type previous: Iterable[Project]
        """
        super().__init__(
            QCoreApplication.translate(
                "ProjectTask", "Search for web services in the projects"
            ),
            QgsTask.Flag.CanCancel,
        )
        self.settings = settings
        self.profiles = list(profiles)
        self.previous = list(previous)
        self.result: ProjectScan | None = None
        self.error: Exception | None = None
        self._last_progress = 0.0

    def _on_progress(self, count: int) -> None:
        """Tell the panel how many projects are read, but not too often."""
        now = time.monotonic()
        if now - self._last_progress >= PROGRESS_INTERVAL:
            self._last_progress = now
            self.progressed.emit(count)

    def run(self) -> bool:
        """Search, in another thread: nothing is displayed here."""
        try:
            self.result = scan_projects(
                self.settings,
                self.profiles,
                self.previous,
                self.isCanceled,
                self._on_progress,
            )
        except CanceledError:
            return False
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
