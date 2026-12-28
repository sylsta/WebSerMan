#! python3  # noqa: E265

"""Find the QGIS projects, and read the services that they use.

The projects are the ones that QGIS lists as recent in each profile, and the ones of the
folders chosen by the user. Nothing is written.

A project that can't be reached, on a disk that is not connected for example, keeps its last
known content: otherwise, the services that it uses would seem useless.
"""

# standard
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path

# project
from WebSerMan.core.catalog import Project
from WebSerMan.core.profile_scanner import (
    SETTINGS_FOLDERS,
    ScannedProfile,
    open_settings,
)
from WebSerMan.core.project_reader import EXTENSIONS, CanceledError, read_project
from WebSerMan.core.project_settings import FolderResult, ProjectSettings

# ############################################################################
# ########## Globals ###############
# ##################################

# key of the recent projects, see QgisApp::saveRecentProjects()
RECENT_KEY: re.Pattern = re.compile(r"^UI/recentProjects/(?P<position>\d+)/path$")
# "postgresql:..." or "geopackage:...", but not "C:\..."
DATABASE: re.Pattern = re.compile(r"^[a-z][a-z0-9+.-]+:", re.IGNORECASE)

# Files that a cloud service has not downloaded yet: opening them would download them.
# - Linux, and other systems with some settings: small file with another extension
PLACEHOLDERS: tuple[str, ...] = (".nextcloud", ".owncloud", ".icloud")
# - Windows: attributes OFFLINE, RECALL_ON_OPEN and RECALL_ON_DATA_ACCESS
WINDOWS_ONLINE_ONLY: int = 0x1000 | 0x40000 | 0x400000
# - macOS: flag SF_DATALESS
MACOS_ONLINE_ONLY: int = 0x40000000

# Projects already read, by key, until QGIS is closed: a search that was stopped goes on
# from there.
_cache: dict[str, Project] = {}

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass
class ProjectScan:
    """Result of the search in the projects."""

    projects: list[Project] = field(default_factory=list)
    # files and folders that could not be read
    unread: list[str] = field(default_factory=list)
    # projects ignored, because a cloud service has not downloaded them
    not_downloaded: list[str] = field(default_factory=list)
    # recent projects saved in a database
    in_database: int = 0
    # by path of the folders of the settings
    folders: dict[str, FolderResult] = field(default_factory=dict)


@dataclass
class _Search:
    """Projects found, before they are read."""

    # by key: the same project may be found several times
    found: dict[str, Path] = field(default_factory=dict)
    # files and folders that can't be reached at the moment
    unavailable: list[Path] = field(default_factory=list)
    result: ProjectScan = field(default_factory=ProjectScan)


# ############################################################################
# ########## Functions #############
# ##################################


def _key(path: Path) -> str:
    """Identify a file, whatever the folder through which it was found."""
    return os.path.normcase(os.path.realpath(path))


def is_online_only(path: Path) -> bool:
    """Tell if reading a file or a folder would download it.

    :param path: file or folder
    :type path: Path

    :raises OSError: if it can't be reached
    """
    state = path.stat()
    return bool(
        getattr(state, "st_file_attributes", 0) & WINDOWS_ONLINE_ONLY
        or getattr(state, "st_flags", 0) & MACOS_ONLINE_ONLY
    )


def _is_placeholder(name: str) -> bool:
    """Tell if a file replaces a project that is not downloaded."""
    name = name.lower()
    return any(
        name.endswith(f"{extension}{suffix}")
        for extension in EXTENSIONS
        for suffix in PLACEHOLDERS
    )


def _placeholder_target(path: Path) -> Path:
    """Project replaced by a file, see _is_placeholder()."""
    # macOS hides it: ".plan.qgz.icloud"
    name = path.stem.removeprefix(".") if path.suffix == ".icloud" else path.stem
    return path.with_name(name)


def list_recent_projects(profile: ScannedProfile) -> list[str]:
    """List the recent projects of a profile.

    :param profile: QGIS profile
    :type profile: ScannedProfile

    :return: paths, or addresses in a database
    :rtype: list[str]
    """
    projects: list[str] = []
    for folder in SETTINGS_FOLDERS:
        path = profile.path / folder / f"{profile.application}.ini"
        if not path.is_file():
            continue
        settings = open_settings(path)
        for key in settings.allKeys():
            if RECENT_KEY.match(key):
                value = settings.value(key)
                # Qt splits the unquoted values at the commas
                projects.append(
                    ",".join(value) if isinstance(value, list) else str(value or "")
                )
    return [project for project in projects if project]


def _search_recent(search: _Search, profiles: Iterable[ScannedProfile]) -> None:
    """Find the recent projects of the profiles of the user."""
    databases: set[str] = set()
    for profile in profiles:
        # the projects of the other users are their business
        if profile.user:
            continue
        for text in list_recent_projects(profile):
            if DATABASE.match(text) and not Path(text).is_absolute():
                databases.add(text)
                continue
            path = Path(text)
            if path.suffix.lower() not in EXTENSIONS:
                continue
            try:
                exists = path.is_file()
                folder_exists = path.parent.is_dir()
            except OSError:
                exists = folder_exists = False
            if exists:
                search.found.setdefault(_key(path), path)
            elif not folder_exists:
                search.unavailable.append(path)
            elif any(
                path.with_name(f"{path.name}{suffix}").exists()
                for suffix in PLACEHOLDERS
            ):
                search.unavailable.append(path)
                search.result.not_downloaded.append(str(path))
            # else it was deleted or renamed
    search.result.in_database = len(databases)


def _search_folder(
    search: _Search,
    root: Path,
    subfolders: bool,
    ignored: Iterable[str],
    is_canceled: Callable[[], bool],
) -> set[str]:
    """Find the projects of a folder.

    :raises CanceledError: if the search was stopped

    :return: keys of the projects
    """
    patterns = [pattern.casefold() for pattern in ignored]
    keys: set[str] = set()

    def on_error(error: OSError) -> None:
        folder = Path(error.filename or root)
        search.unavailable.append(folder)
        search.result.unread.append(str(folder))

    # the symbolic links to folders are not followed: they may loop
    for folder, names, files in os.walk(root, onerror=on_error):
        if is_canceled():
            raise CanceledError
        kept = []
        for name in sorted(names) if subfolders else []:
            if any(fnmatchcase(name.casefold(), pattern) for pattern in patterns):
                continue
            path = Path(folder, name)
            try:
                online_only = is_online_only(path)
            except OSError:
                # broken link
                continue
            if online_only:
                search.unavailable.append(path)
                search.result.not_downloaded.append(str(path))
            else:
                kept.append(name)
        names[:] = kept
        for name in sorted(files):
            path = Path(folder, name)
            if _is_placeholder(name):
                search.result.not_downloaded.append(str(path))
                # its last known content is still the best one
                search.unavailable.append(_placeholder_target(path))
            # this excludes the backups of QGIS: ".qgs~" and ".qgz~"
            elif path.suffix.lower() in EXTENSIONS:
                key = _key(path)
                keys.add(key)
                search.found.setdefault(key, path)
    return keys


def _is_unavailable(path: Path, unavailable: set[Path]) -> bool:
    """Tell if a project could not be reached, itself or one of its folders."""
    return not unavailable.isdisjoint((path, *path.parents))


def scan_projects(
    settings: ProjectSettings,
    profiles: Iterable[ScannedProfile],
    previous: Iterable[Project] = (),
    is_canceled: Callable[[], bool] = lambda: False,
    on_progress: Callable[[int], None] = lambda count: None,
) -> ProjectScan:
    """Read the projects of the user.

    :param settings: where to search
    :type settings: ProjectSettings
    :param profiles: QGIS profiles, for their recent projects
    :type profiles: Iterable[ScannedProfile]
    :param previous: projects already read. They are not read again if they did not change.
    :type previous: Iterable[Project]
    :param is_canceled: tells if the search has to stop
    :type is_canceled: Callable[[], bool]
    :param on_progress: called with the number of projects processed
    :type on_progress: Callable[[int], None]

    :raises CanceledError: if the search was stopped

    :return: projects with their services
    :rtype: ProjectScan
    """
    search = _Search()
    result = search.result
    known = {_key(project.path): project for project in previous}
    if settings.recent:
        _search_recent(search, profiles)
    folder_keys: dict[str, set[str]] = {}
    for folder in settings.folders:
        if not folder.enabled:
            continue
        root = Path(folder.path)
        try:
            available = root.is_dir()
        except OSError:
            available = False
        if available:
            folder_keys[folder.path] = _search_folder(
                search, root, folder.subfolders, settings.ignored, is_canceled
            )
        else:
            search.unavailable.append(root)
            count = sum(
                _is_unavailable(project.path, {root}) for project in known.values()
            )
            result.folders[folder.path] = FolderResult(count, False)

    projects: dict[str, Project] = {}
    for number, (key, path) in enumerate(search.found.items(), 1):
        if is_canceled():
            raise CanceledError
        old = known.get(key)
        try:
            state = path.stat()
            same = [
                item
                for item in (_cache.get(key), old)
                if item is not None
                and (item.size, item.modified) == (state.st_size, state.st_mtime_ns)
            ]
            if same:
                projects[key] = replace(same[0], path=path, available=True)
            elif is_online_only(path):
                result.not_downloaded.append(str(path))
                if old is not None:
                    projects[key] = replace(old, available=False)
            else:
                title, layers = read_project(path, is_canceled)
                projects[key] = Project(
                    path=path,
                    title=title,
                    layers=layers,
                    modified=state.st_mtime_ns,
                    size=state.st_size,
                    date=datetime.now().astimezone().replace(microsecond=0),
                )
                _cache[key] = projects[key]
        except (OSError, ValueError):
            # damaged, or being written
            result.unread.append(str(path))
            if old is not None:
                projects[key] = replace(old, available=False)
        on_progress(number)

    unavailable = set(search.unavailable)
    for key, project in known.items():
        if key not in projects and _is_unavailable(project.path, unavailable):
            projects[key] = replace(project, available=False)

    for folder, keys in folder_keys.items():
        result.folders[folder] = FolderResult(len(keys & projects.keys()))
    result.not_downloaded = list(dict.fromkeys(result.not_downloaded))
    result.projects = sorted(projects.values(), key=lambda project: str(project.path))
    return result
