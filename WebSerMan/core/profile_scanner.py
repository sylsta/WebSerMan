#! python3  # noqa: E265

"""Search for web services in the settings of the QGIS profiles.

This module only reads files: it never changes a profile, and displays nothing.

Where QGIS stores what is searched here:

- profiles: ``<application data>/QGIS/<QGIS3|QGIS4>/profiles/<profile name>/``
- settings of a profile, in INI format: ``QGIS/<QGIS3|QGIS4>.ini`` in the profile folder.
  Qt names the first folder after the organization on Windows and Linux ("QGIS") and after
  its internet domain on macOS ("qgis.org").
"""

# standard
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

# PyQGIS
from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QCoreApplication, QSettings, QStandardPaths

# ############################################################################
# ########## Globals ###############
# ##################################

# QGIS versions whose profiles are scanned: names of the folder and of the .ini file
QGIS_APPLICATIONS: tuple[str, ...] = ("QGIS3", "QGIS4")

# folder of the .ini file inside a profile: Windows and Linux, then macOS
SETTINGS_FOLDERS: tuple[str, ...] = ("QGIS", "qgis.org")

# Windows folders beside the home folders which are not user accounts, and Linux one
IGNORED_HOMES: tuple[str, ...] = (
    "All Users",
    "Default",
    "Default User",
    "Public",
    "lost+found",
)

# Connection types stored by QGIS under a lowercase code, with the label displayed to the
# user. WMTS layers are read through WMS connections, OGC API - Features through WFS ones.
SERVICE_LABELS: dict[str, str] = {
    "wms": "WMS/WMTS",
    "wfs": "WFS/OGC API Features",
    "wcs": "WCS",
    "sensorthings": "SensorThings",
    "xyz": "XYZ",
    "vector-tile": "Vector tiles",
    "arcgisfeatureserver": "ArcGIS REST",
    "stac": "STAC",
    # 3D Tiles and the other formats of tiled scenes
    "tiled-scene": "3D scenes",
}

# Settings keys that contain the URL of a connection. The connection name may itself
# contain "/", hence ".+".
CONNECTION_KEYS: tuple[re.Pattern, ...] = (
    # WMS, WFS and WCS since QGIS 3.30 (class QgsOwsConnection)
    re.compile(
        r"^connections/ows/items/(?P<service>wms|wfs|wcs)"
        r"/connections/items/(?P<name>.+)/url$"
    ),
    # other types since QGIS 3.30
    re.compile(
        r"^connections/"
        r"(?P<service>sensorthings|xyz|vector-tile|arcgisfeatureserver|stac|tiled-scene)"
        r"/items/(?P<name>.+)/url$"
    ),
    # before QGIS 3.30: still there if the profile was not opened since. QGIS moves
    # these keys to the ones above at startup (class QgsSettingsRegistryCore)
    re.compile(
        r"^qgis/connections-(?P<service>wms|wfs|wcs|xyz|vector-tile|arcgisfeatureserver)"
        r"/(?P<name>.+)/url$"
    ),
)
# catalogs of the MetaSearch core plugin
METASEARCH_KEY: re.Pattern = re.compile(r"^MetaSearch/(?P<name>.+)/url$")

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True, order=True)
class WebService:
    """Connection to a web service, as saved in a QGIS profile."""

    service: str  # label of the service type, such as "WMS/WMTS"
    name: str  # name given to the connection by the user
    url: str


@dataclass
class ScannedProfile:
    """Result of the scan of a QGIS profile."""

    application: str  # "QGIS3" or "QGIS4"
    path: Path
    services: list[WebService] = field(default_factory=list)
    # settings files that could not be read
    unreadable_files: list[Path] = field(default_factory=list)

    @property
    def name(self) -> str:
        """Name of the profile: QGIS uses the name of its folder."""
        return self.path.name

    @property
    def user(self) -> str:
        """Name of the home folder that contains the profile, empty for the current user.

        Also empty if the profile is not in a home folder.
        """
        return profile_user(self.path)

    @property
    def label(self) -> str:
        """Text displayed to the user: "QGIS3/default", or "QGIS3/default (bob)"."""
        label = f"{self.application}/{self.name}"
        return f"{label} ({self.user})" if self.user else label


@dataclass
class ScanResult:
    """Result of the scan of all the profiles."""

    profiles: list[ScannedProfile] = field(default_factory=list)
    # folders that the system does not allow to read
    denied_paths: list[Path] = field(default_factory=list)


# ############################################################################
# ########## Functions #############
# ##################################


def profile_user(path: Path) -> str:
    """Name of the home folder that contains a profile, empty for the current user.

    Also empty if the profile is not in a home folder.

    :param path: folder of the profile
    :type path: Path
    """
    home = Path.home()
    if (
        path.is_relative_to(home)
        or not path.is_relative_to(home.parent)
        # home folder at the root of the disk (/root): it has no siblings
        or home.parent == Path(home.anchor)
    ):
        return ""
    return path.relative_to(home.parent).parts[0]


def list_data_folders(other_users: bool = False) -> list[Path]:
    """List the folders that contain "QGIS3" and "QGIS4", existing or not.

    :param other_users: also list the folders of the other user accounts of the computer
    :type other_users: bool

    :return: folder of the current user, then those of the other users
    :rtype: list[Path]
    """
    # The running QGIS gives ".../QGIS/QGIS3" or ".../QGIS/QGIS4": the parent folder is
    # common to both versions.
    current = Path(
        QStandardPaths.standardLocations(
            QStandardPaths.StandardLocation.AppDataLocation
        )[0]
    ).parent
    folders = [current]

    # The other accounts have the same tree, beside the home folder of the current user:
    # C:\Users\*, /home/* or /Users/*. This can't be guessed if the data folder is not in
    # the home folder, or if the home folder is at the root of the disk (/root).
    home = Path.home()
    if (
        other_users
        and current.is_relative_to(home)
        and home.parent != Path(home.anchor)
    ):
        try:
            homes = sorted(home.parent.iterdir())
        except OSError:
            # some systems hide the list of the accounts
            homes = []
        folders.extend(
            other_home / current.relative_to(home)
            for other_home in homes
            if other_home != home and other_home.name not in IGNORED_HOMES
        )
    return folders


def list_profile_roots(folders: list[Path]) -> list[tuple[str, Path]]:
    """List the folders that may contain profiles.

    :param folders: see list_data_folders()
    :type folders: list[Path]

    :return: QGIS application ("QGIS3" or "QGIS4") and "profiles" folder, existing or not
    :rtype: list[tuple[str, Path]]
    """
    roots = [
        (application, folder / application / "profiles")
        for folder in folders
        for application in QGIS_APPLICATIONS
    ]

    # The active profile is elsewhere if QGIS was started with --profiles-path or
    # QGIS_CUSTOM_CONFIG_PATH: its siblings are scanned too.
    active_root = Path(QgsApplication.qgisSettingsDirPath()).parent
    if active_root.name == "profiles" and active_root not in [r for _, r in roots]:
        roots.append((QCoreApplication.applicationName(), active_root))
    return roots


def open_settings(settings_file: Path) -> QSettings:
    """Open a QGIS settings file, to read it.

    :param settings_file: .ini file of a QGIS profile
    :type settings_file: Path

    :return: its settings. Check their status(): Qt does not raise any error.
    :rtype: QSettings
    """
    # QSettings is used, and not configparser, because the INI format of Qt has its own
    # escaping rules, for the connection names in particular.
    settings = QSettings(str(settings_file), QSettings.Format.IniFormat)
    if hasattr(settings, "setIniCodec"):
        # Qt5 only: Qt6 always writes and reads UTF-8. Files written by Qt5 stay readable
        # since they contain only ASCII characters.
        settings.setIniCodec("UTF-8")
    return settings


def iterate_services(settings: QSettings) -> Iterator[tuple[str, WebService]]:
    """List the web services saved in the settings of a profile.

    :param settings: settings of a profile
    :type settings: QSettings

    :return: key of the URL, and service. A connection can exist under both the old and \
    the new keys: it is then listed twice.
    :rtype: Iterator[tuple[str, WebService]]
    """
    for key in settings.allKeys():
        service: str | None = None
        for pattern in CONNECTION_KEYS:
            if match := pattern.match(key):
                service = SERVICE_LABELS[match["service"]]
                break
        else:
            if match := METASEARCH_KEY.match(key):
                # "OGC CSW 2.0.2" or "OGC API - Records"
                service = settings.value(
                    f"MetaSearch/{match['name']}/catalog-type", "OGC CSW 2.0.2"
                )
        if service is None:
            continue

        url = settings.value(key)
        if isinstance(url, list):
            # Qt splits unquoted values at commas: happens with hand-written files
            url = ",".join(url)
        if url:
            yield key, WebService(service, match["name"], url)


def read_services(settings_file: Path) -> list[WebService] | None:
    """Read the web services saved in a QGIS settings file.

    :param settings_file: .ini file of a QGIS profile
    :type settings_file: Path

    :return: services sorted by type then name, or None if the file can't be read
    :rtype: list[WebService] | None
    """
    settings = open_settings(settings_file)
    # a set, because of the old and new keys
    services = {service for _, service in iterate_services(settings)}
    if settings.status() != QSettings.Status.NoError:
        return None
    return sorted(services)


def scan_profile(application: str, profile_path: Path) -> ScannedProfile:
    """Scan a single QGIS profile.

    :param application: "QGIS3" or "QGIS4", which is also the name of the settings file
    :type application: str
    :param profile_path: folder of the profile
    :type profile_path: Path

    :return: services found in the profile
    :rtype: ScannedProfile
    """
    profile = ScannedProfile(application=application, path=profile_path)
    # a set: a profile copied from another operating system has both settings folders
    services: set[WebService] = set()
    for folder in SETTINGS_FOLDERS:
        settings_file = profile_path / folder / f"{application}.ini"
        try:
            # opened first: QSettings does not complain about a missing file
            settings_file.open("rb").close()
        except FileNotFoundError:
            continue
        except OSError:
            profile.unreadable_files.append(settings_file)
            continue
        file_services = read_services(settings_file)
        if file_services is None:
            profile.unreadable_files.append(settings_file)
        else:
            services.update(file_services)
    profile.services = sorted(services)
    return profile


def scan_profiles(
    other_users: bool = False, roots: list[tuple[str, Path]] | None = None
) -> ScanResult:
    """Scan all the QGIS profiles of the current user, and of the other ones on demand.

    :param other_users: also scan the other user accounts of the computer. What the \
    system does not allow to read is listed in the result.
    :type other_users: bool
    :param roots: folders to scan. Defaults to the result of list_profile_roots().
    :type roots: list[tuple[str, Path]] | None

    :return: profiles by user, QGIS version and name, and folders without read access
    :rtype: ScanResult
    """
    if roots is None:
        roots = list_profile_roots(list_data_folders(other_users))

    result = ScanResult()
    for application, root in roots:
        try:
            # "profiles" also contains a file: profiles.ini
            profile_paths = sorted(path for path in root.iterdir() if path.is_dir())
        except (FileNotFoundError, NotADirectoryError):
            # this user does not use this version of QGIS
            continue
        except OSError:
            result.denied_paths.append(root)
            continue
        result.profiles.extend(
            scan_profile(application, profile_path) for profile_path in profile_paths
        )
    return result
