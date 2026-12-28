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
from typing import Any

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

# Keys of the connections before QGIS 3.30, and where the user names were. See
# QgsSettingsRegistryCore::migrateOldSettings(), which renames them when QGIS starts.
OLD_KEY: re.Pattern = re.compile(r"^qgis/connections-(?P<code>[^/]+)/(?P<name>.+)/url$")
OLD_CREDENTIALS: tuple[str, ...] = ("qgis/{}/{}/", "qgis/connections/{}/{}/")
OLD_OPTIONS: dict[str, str] = {
    "ignoreGetMapURI": "ignore-get-map-uri",
    "ignoreGetFeatureInfoURI": "ignore-get-feature-info-uri",
    "smoothPixmapTransform": "smooth-pixmap-transform",
    "reportedLayerExtents": "reported-layer-extents",
    "dpiMode": "dpi-mode",
    "tilePixelRatio": "tile-pixel-ratio",
    "maxnumfeatures": "max-num-features",
    "pagesize": "page-size",
    "pagingenabled": "paging-enabled",
    "preferCoordinatesForWfsT11": "prefer-coordinates-for-wfs-T11",
    "ignoreAxisOrientation": "ignore-axis-orientation",
    "invertAxisOrientation": "invert-axis-orientation",
    "serviceType": "service-type",
    "content_endpoint": "content-endpoint",
    "community_endpoint": "community-endpoint",
}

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
    # all their options, under their current names
    options: dict[WebService, dict[str, Any]] = field(default_factory=dict)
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


def connection_keys(
    settings: QSettings,
    service: WebService,
    services: list[tuple[str, WebService]] | None = None,
) -> dict[str, str]:
    """Find all the settings of a connection.

    :param settings: settings of a profile
    :type settings: QSettings
    :param service: connection, with its exact name and URL
    :type service: WebService
    :param services: result of iterate_services(), if it is already known
    :type services: list[tuple[str, WebService]] | None

    :return: name of the option ("url", "username"...) by key, empty if there is no such \
    connection. The old and the new keys may both exist.
    :rtype: dict[str, str]
    """
    if services is None:
        services = list(iterate_services(settings))
    # folders of the connections: "a/b" is not an option of the connection "a"
    folders = {key.removesuffix("url") for key, _ in services}
    result: dict[str, str] = {}
    all_keys = settings.allKeys()
    for url_key, other in services:
        if other != service:
            continue
        folder = url_key.removesuffix("url")
        prefixes = [folder]
        if match := OLD_KEY.match(url_key):
            code = match["code"].upper()
            prefixes += [
                text.format(code, match["name"])
                for text in OLD_CREDENTIALS
                if text.format(code, match["name"]) not in folders
            ]
        nested = tuple(
            item for item in folders if item != folder and item.startswith(folder)
        )
        for prefix in prefixes:
            for key in all_keys:
                if key.startswith(prefix) and not (nested and key.startswith(nested)):
                    result[key] = key[len(prefix) :]
    return result


def _read_options(
    settings: QSettings,
    service: WebService,
    services: list[tuple[str, WebService]] | None = None,
) -> dict[str, Any] | None:
    """Read the options of a connection, see read_options()."""
    keys = connection_keys(settings, service, services)
    if not keys:
        return None
    options: dict[str, Any] = {}
    headers: dict[str, str] = {}
    # the current keys last: they win over the old ones
    for key in sorted(keys, key=lambda key: not key.startswith("qgis/")):
        option, value = keys[key], settings.value(key)
        if option.startswith("http-header/"):
            # one key per header before QGIS 3.30, all of them in a single one since
            headers[option.removeprefix("http-header/")] = value
        elif option == "referer":
            headers.setdefault("referer", value)
        else:
            options[OLD_OPTIONS.get(option, option)] = value
    if headers:
        options.setdefault("http-header", headers)
    # may have been split at the commas, see iterate_services()
    options["url"] = service.url
    # XYZ connection hidden by its profile: it is wanted here
    options.pop("hidden", None)
    return options


def read_options(path: Path, service: WebService) -> dict[str, Any] | None:
    """Read the options of a connection, under their current names.

    :param path: settings file
    :type path: Path
    :param service: connection, with its exact name and URL
    :type service: WebService

    :return: values by name of option, None if there is no such connection
    :rtype: dict[str, Any] | None
    """
    return _read_options(open_settings(path), service)


def read_services(settings_file: Path) -> dict[WebService, dict[str, Any]] | None:
    """Read the web services saved in a QGIS settings file.

    :param settings_file: .ini file of a QGIS profile
    :type settings_file: Path

    :return: options by service, sorted by type then name, or None if the file can't be \
    read
    :rtype: dict[WebService, dict[str, Any]] | None
    """
    settings = open_settings(settings_file)
    services = list(iterate_services(settings))
    # a set, because of the old and new keys
    result = {
        service: _read_options(settings, service, services) or {}
        for service in sorted({service for _, service in services})
    }
    return result if settings.status() == QSettings.Status.NoError else None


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
            # a profile copied from another operating system has both settings folders
            profile.options = file_services | profile.options
    profile.services = sorted(profile.options)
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
