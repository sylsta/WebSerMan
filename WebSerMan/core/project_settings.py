#! python3  # noqa: E265

"""Where to search for the QGIS projects.

These settings are common to all the profiles of the computer, unlike the other ones: the
projects do not depend on the profile. They stay on this computer, because the same folder
has another path on another one.
"""

# standard
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from typing import Any

# PyQGIS
from qgis.PyQt.QtCore import QSettings

# project
from WebSerMan.core.archive import common_settings_file
from WebSerMan.core.profile_scanner import open_settings

# ############################################################################
# ########## Globals ###############
# ##################################

# Folders without projects: hidden ones, tools of the developers, and recycle bin of Windows
IGNORED_FOLDERS: tuple[str, ...] = (
    ".*",
    "__pycache__",
    "node_modules",
    "$RECYCLE.BIN",
    "System Volume Information",
)

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class ProjectFolder:
    """Folder that contains projects."""

    path: str
    enabled: bool = True
    subfolders: bool = True


@dataclass(frozen=True)
class FolderResult:
    """What the last search found in a folder."""

    count: int  # number of projects read
    available: bool = True


@dataclass(frozen=True)
class ProjectSettings:
    """Settings of the search in the projects."""

    enabled: bool = False
    # projects that QGIS lists when it starts, in each profile
    recent: bool = True
    folders: tuple[ProjectFolder, ...] = ()
    # names of folders, "*" replaces any text
    ignored: tuple[str, ...] = field(default=IGNORED_FOLDERS)


# ############################################################################
# ########## Functions #############
# ##################################


def _read_json(settings: QSettings, key: str, default: Any) -> Any:
    """Read a structured value, ignored if the file was badly edited by hand."""
    value = settings.value(key)
    if isinstance(value, list):
        # Qt splits the unquoted values at the commas
        value = ",".join(map(str, value))
    try:
        result = json.loads(value or "null")
    except ValueError:
        return default
    return result if isinstance(result, type(default)) else default


def _write(values: Mapping[str, str]) -> None:
    """Save values in the common settings.

    :raises OSError: if they could not be saved
    """
    path = common_settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    settings = open_settings(path)
    for key, value in values.items():
        settings.setValue(f"projects/{key}", value)
    settings.sync()
    if settings.status() != QSettings.Status.NoError:
        raise OSError(str(path))


def read_project_settings() -> ProjectSettings:
    """Read where to search for the projects."""
    settings = open_settings(common_settings_file())
    settings.beginGroup("projects")
    default = ProjectSettings()
    folders = [
        ProjectFolder(
            item["path"],
            item.get("enabled") is not False,
            item.get("subfolders") is not False,
        )
        for item in _read_json(settings, "folders", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    ]
    ignored = _read_json(settings, "ignored", list(default.ignored))
    return ProjectSettings(
        enabled=str(settings.value("enabled", "false")) == "true",
        recent=str(settings.value("recent", "true")) == "true",
        folders=tuple(folders),
        ignored=tuple(item for item in ignored if isinstance(item, str)),
    )


def write_project_settings(project_settings: ProjectSettings) -> None:
    """Save where to search for the projects.

    :raises OSError: if the settings could not be saved
    """
    # The lists are written in JSON, in ASCII: Qt5 loses some characters of the paths.
    _write(
        {
            "enabled": str(project_settings.enabled).lower(),
            "recent": str(project_settings.recent).lower(),
            "folders": json.dumps([asdict(item) for item in project_settings.folders]),
            "ignored": json.dumps(project_settings.ignored),
        }
    )


def add_project_folder(path: str) -> None:
    """Add a folder to the list, or enable it again. The search is enabled too.

    :param path: folder that contains projects
    :type path: str

    :raises OSError: if the settings could not be saved
    """
    settings = read_project_settings()
    folders = [
        replace(folder, enabled=True) if folder.path == path else folder
        for folder in settings.folders
    ]
    if path not in [folder.path for folder in folders]:
        folders.append(ProjectFolder(path))
    write_project_settings(replace(settings, enabled=True, folders=tuple(folders)))


def read_folder_results() -> dict[str, FolderResult]:
    """Read what the last search found, by folder."""
    settings = open_settings(common_settings_file())
    results = _read_json(settings, "projects/results", {})
    return {
        path: FolderResult(item["count"], item.get("available") is not False)
        for path, item in results.items()
        if isinstance(item, dict) and isinstance(item.get("count"), int)
    }


def write_folder_results(results: Mapping[str, FolderResult]) -> None:
    """Save what a search found, displayed by the settings.

    :raises OSError: if it could not be saved
    """
    _write(
        {"results": json.dumps({path: asdict(item) for path, item in results.items()})}
    )
