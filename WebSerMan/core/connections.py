#! python3  # noqa: E265

"""Copy connections to the active profile, and delete connections from any profile.

The active profile is changed through the settings of the running QGIS. The other ones are
changed in their file, where only the lines of the deleted connections are removed. The
file is not written by QSettings: the one of QGIS 4 (Qt6) would write again the whole file
of a QGIS 3 profile in UTF-8, whereas QGIS 3 (Qt5) reads it as Latin-1. All the accents of
the file would be damaged.
"""

# standard
import re
import shutil
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

# PyQGIS
from qgis.core import (
    QgsApplication,
    QgsDataSourceUri,
    QgsHttpHeaders,
    QgsSettings,
)
from qgis.PyQt.QtCore import QCoreApplication, QLockFile, QSettings

# project
from WebSerMan.core.catalog import CatalogEntry, Connection, normalize_url
from WebSerMan.core.profile_scanner import (
    SERVICE_LABELS,
    SETTINGS_FOLDERS,
    WebService,
    iterate_services,
    open_settings,
)

# ############################################################################
# ########## Globals ###############
# ##################################

# types saved by QGIS under "connections/ows", unlike the other ones
OWS_CODES: tuple[str, ...] = ("wms", "wfs", "wcs")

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

# how long to wait for a file that QGIS is writing, in milliseconds
LOCK_TIMEOUT: int = 5000

# ############################################################################
# ########## Classes ###############
# ##################################


class BackupError(Exception):
    """The files could not be backed up: nothing was deleted."""


@dataclass
class AddResult:
    """What was copied to the active profile. The services are given by their name."""

    added: list[str] = field(default_factory=list)
    # already in the active profile
    existing: list[str] = field(default_factory=list)
    # not found any more in the profiles
    missing: list[str] = field(default_factory=list)
    # added, but without the authentication that they need
    without_authentication: list[str] = field(default_factory=list)


@dataclass
class DeleteResult:
    """What was deleted from the profiles."""

    deleted: int = 0
    # not found any more in the profiles
    missing: list[Connection] = field(default_factory=list)
    # settings files that could not be changed, with the reason
    failures: list[tuple[Path, str]] = field(default_factory=list)
    # folder of the backup, None if there was nothing to delete
    backup: Path | None = None


# ############################################################################
# ########## Functions #############
# ##################################

# -- Settings of a connection ------------------------------------------------


def settings_files(connection: Connection) -> list[Path]:
    """Settings files of the profile of a connection."""
    # the label is "QGIS3/default": the file has the name of the application
    application = connection.profile.partition("/")[0]
    paths = [
        connection.profile_path / folder / f"{application}.ini"
        for folder in SETTINGS_FOLDERS
    ]
    return [path for path in paths if path.is_file()]


def active_file() -> Path:
    """Settings file of the active profile, up to date."""
    settings = QgsSettings()
    settings.sync()
    return Path(settings.fileName())


def is_active(path: Path) -> bool:
    """Tell if a settings file is the one of the active profile."""
    return path.resolve() == active_file().resolve()


def connection_keys(settings: QSettings, service: WebService) -> dict[str, str]:
    """Find all the settings of a connection.

    :param settings: settings of a profile
    :type settings: QSettings
    :param service: connection, with its exact name and URL
    :type service: WebService

    :return: name of the option ("url", "username"...) by key, empty if there is no such \
    connection. The old and the new keys may both exist.
    :rtype: dict[str, str]
    """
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


def read_options(path: Path, service: WebService) -> dict[str, Any] | None:
    """Read the options of a connection, under their current names.

    :param path: settings file
    :type path: Path
    :param service: connection, with its exact name and URL
    :type service: WebService

    :return: values by name of option, None if there is no such connection
    :rtype: dict[str, Any] | None
    """
    settings = open_settings(path)
    keys = connection_keys(settings, service)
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


def find_source(entry: CatalogEntry) -> tuple[str, dict[str, Any]] | None:
    """Find the connection to copy or to open, among the ones of a service.

    The one of the active profile comes first: its authentication can be used.

    :param entry: service of the catalog
    :type entry: CatalogEntry

    :return: name and options, None if it is not in the profiles any more
    :rtype: tuple[str, dict[str, Any]] | None
    """
    active = Path(QgsApplication.qgisSettingsDirPath()).resolve()
    for connection in sorted(
        entry.connections, key=lambda item: item.profile_path.resolve() != active
    ):
        service = WebService(entry.service, connection.name, connection.url)
        for path in settings_files(connection):
            if options := read_options(path, service):
                return connection.name, options
    if not entry.sources:
        return None
    # service of a plugin: nothing else than its URL is known
    options = {"url": entry.url}
    if entry.service not in SERVICE_LABELS.values():
        options["catalog-type"] = entry.service
    elif entry.service == SERVICE_LABELS["tiled-scene"]:
        # format of the "tileset.json" files
        options["provider"] = "cesiumtiles"
    return entry.names[0], options


def folder_key(service: WebService) -> str:
    """Key under which the current versions of QGIS save the options of a connection."""
    for code, label in SERVICE_LABELS.items():
        if label == service.service:
            parent = (
                f"connections/ows/items/{code}/connections"
                if code in OWS_CODES
                else f"connections/{code}"
            )
            return f"{parent}/items/{service.name}/"
    # catalogs of the MetaSearch plugin: their type is one of the options
    return f"MetaSearch/{service.name}/"


# -- Layer -------------------------------------------------------------------


def can_be_layer(entry: CatalogEntry) -> bool:
    """Tell if a service is itself a layer, without having to choose one in a list."""
    return entry.service in (SERVICE_LABELS["xyz"], SERVICE_LABELS["vector-tile"])


def layer_uri(entry: CatalogEntry) -> tuple[str, str] | None:
    """Prepare the opening of an XYZ or vector tiles service.

    See QgsXyzConnection::encodedUri() and
    QgsVectorTileProviderConnection::encodedLayerUri().

    :param entry: service of the catalog, see can_be_layer()
    :type entry: CatalogEntry

    :return: name and URI of the layer, None if the connection is not in the profiles any \
    more
    :rtype: tuple[str, str] | None
    """
    active_file()
    source = find_source(entry)
    if source is None:
        return None
    name, options = source
    url = options["url"]
    uri = QgsDataSourceUri()
    mbtiles = Path(url).suffix.lower().startswith(".mbtiles")
    uri.setParam("type", "mbtiles" if mbtiles else "xyz")
    uri.setParam("url", url)
    for option, parameter, default in (
        ("zmin", "zmin", "-1"),
        ("zmax", "zmax", "-1"),
        ("tile-pixel-ratio", "tilePixelRatio", "0"),
        ("interpretation", "interpretation", ""),
        ("styleUrl", "styleUrl", ""),
    ):
        value = str(options.get(option) or "")
        if value and value != default:
            uri.setParam(parameter, value)
    if options.get("service-type") == "arcgis":
        uri.setParam("serviceType", "arcgis")
    # an authentication of another profile does not exist in this one
    if options.get("authcfg") in QgsApplication.authManager().configIds():
        uri.setAuthConfigId(options["authcfg"])
    if options.get("username"):
        uri.setUsername(options["username"])
    if options.get("password"):
        uri.setPassword(options["password"])
    headers = options.get("http-header")
    if isinstance(headers, dict):
        uri.setHttpHeaders(QgsHttpHeaders(headers))
    return name, bytes(uri.encodedUri()).decode()


# -- Addition ----------------------------------------------------------------


def add_connections(entries: Iterable[CatalogEntry]) -> AddResult:
    """Copy services to the active profile, with all their options.

    The name is completed if another service of the active profile already has it. The
    authentications of QGIS are in an encrypted database of each profile: they are not
    copied. The connection only keeps its one if the active profile has it too, which is
    the case if a profile is the copy of the other.

    :param entries: services of the catalog
    :type entries: Iterable[CatalogEntry]
    """
    result = AddResult()
    settings = QgsSettings()
    current = [item for _, item in iterate_services(open_settings(active_file()))]
    urls = {(item.service, normalize_url(item.service, item.url)) for item in current}
    # MetaSearch has a single list of names for its different types of services
    folders = {folder_key(item).casefold() for item in current}
    authentications = QgsApplication.authManager().configIds()

    for entry in entries:
        name = entry.names[0]
        url = (entry.service, normalize_url(entry.service, entry.url))
        if url in urls:
            result.existing.append(name)
            continue
        source = find_source(entry)
        if source is None:
            result.missing.append(name)
            continue
        name, options = source

        number, base = 1, name
        while folder_key(WebService(entry.service, name, "")).casefold() in folders:
            number += 1
            name = f"{base} ({number})"
        folder = folder_key(WebService(entry.service, name, ""))

        if options.get("authcfg") and options["authcfg"] not in authentications:
            del options["authcfg"]
            result.without_authentication.append(name)
        for option, value in options.items():
            settings.setValue(folder + option, value)
        urls.add(url)
        folders.add(folder.casefold())
        result.added.append(name)
    settings.sync()
    return result


# -- Deletion ----------------------------------------------------------------


def back_up(folder: Path, scan_file: Path, files: Iterable[Path]) -> dict[Path, bytes]:
    """Copy the files before a deletion, in a new folder.

    They contain passwords: only the current user can read the copies, on Linux and macOS.

    :param folder: folder to create
    :type folder: Path
    :param scan_file: file of the last scan
    :type scan_file: Path
    :param files: settings files that will be changed
    :type files: Iterable[Path]

    :raises BackupError: if a single file could not be copied

    :return: content of the settings files, as copied
    :rtype: dict[Path, bytes]
    """
    contents: dict[Path, bytes] = {}
    origins: list[str] = []
    try:
        folder.parent.mkdir(parents=True, exist_ok=True)
        folder.mkdir(mode=0o700)
        for path in (scan_file, *files):
            content = path.read_bytes()
            name = path.name
            if path != scan_file:
                contents[path] = content
                # "<profile>/QGIS/QGIS3.ini" gives "QGIS3_<profile>.ini"
                name = f"{path.stem}_{path.parent.parent.name}{path.suffix}"
            copy = folder / name
            number = 1
            while copy.exists():
                number += 1
                copy = folder / f"{Path(name).stem}_{number}{path.suffix}"
            copy.touch(mode=0o600)
            copy.write_bytes(content)
            if copy.read_bytes() != content:
                raise OSError(f"{copy}: incomplete copy")
            origins.append(f"{copy.name} = {path}\n")
        # where to put them back
        (folder / "origins.txt").write_text(
            "".join(origins), encoding="utf-8", errors="surrogateescape"
        )
    except OSError as err:
        raise BackupError(str(err)) from err
    return contents


def decode_key(key: bytes) -> str:
    """Decode the key of a line of a settings file, as Qt does.

    "%E9" is a character, "%U20AC" too, and "\\\\" separates the parts of the key.
    """
    text = key.decode("utf-8", errors="replace").replace("\\", "/")
    text = re.sub(
        "%U([0-9A-Fa-f]{4})|%([0-9A-Fa-f]{2})",
        lambda match: chr(int(match[1] or match[2], 16)),
        text,
    )
    # the characters beyond U+FFFF, such as emojis, are written in two parts
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def remove_lines(content: bytes, keys: set[str]) -> bytes:
    """Remove settings from the content of a settings file, and nothing else.

    :param content: content of the file
    :type content: bytes
    :param keys: settings to remove, with their section: "connections/xyz/items/osm/url"
    :type keys: set[str]
    """
    section = ""
    lines: list[bytes] = []
    for line in content.splitlines(keepends=True):
        text = line.strip()
        if text.startswith(b"["):
            title = text[1:].partition(b"]")[0].strip()
            if title.lower() == b"general":
                section = ""
            elif title.lower() == b"%general":
                section = f"{title[1:].decode()}/"
            else:
                section = f"{decode_key(title)}/"
        elif b"=" in text:
            key = decode_key(text.partition(b"=")[0].strip())
            if section + key in keys:
                continue
        lines.append(line)
    return b"".join(lines)


def edit_file(path: Path, keys: set[str], expected: bytes) -> None:
    """Remove settings from the file of a profile which is not the active one.

    :param path: settings file
    :type path: Path
    :param keys: settings to remove
    :type keys: set[str]
    :param expected: content that was backed up
    :type expected: bytes

    :raises OSError: if the file can't be changed safely. It is then left as it was.
    """
    # the file itself if it is a link
    path = path.resolve()
    # the lock that QSettings takes to write: another QGIS may be running
    lock = QLockFile(f"{path}.lock")
    if not lock.tryLock(LOCK_TIMEOUT):
        raise OSError(
            QCoreApplication.translate(
                "Connections",
                "the file is locked by another program, or can't be written",
            )
        )
    temporary_path = path.with_name(f"{path.stem}_webserman.tmp")
    try:
        if path.read_bytes() != expected:
            raise OSError(
                QCoreApplication.translate(
                    "Connections", "the file has just been changed by another program"
                )
            )
        before = set(open_settings(path).allKeys())
        temporary_path.touch(mode=0o600)
        temporary_path.write_bytes(remove_lines(expected, keys))
        # read again as QGIS does, before replacing the file: everything else must be there
        settings = open_settings(temporary_path)
        if (
            set(settings.allKeys()) != before - keys
            or settings.status() != QSettings.Status.NoError
        ):
            raise OSError(
                QCoreApplication.translate(
                    "Connections", "the format of the file is not the expected one"
                )
            )
        shutil.copymode(path, temporary_path)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)
        lock.unlock()


def edit_active_profile(keys: set[str]) -> None:
    """Remove settings from the active profile.

    :param keys: settings to remove
    :type keys: set[str]

    :raises OSError: if the file could not be written
    """
    settings = QgsSettings()
    for key in keys:
        settings.remove(key)
    if keys & set(open_settings(active_file()).allKeys()):
        raise OSError(
            QCoreApplication.translate("Connections", "the file can't be written")
        )


def delete_connections(
    targets: Iterable[tuple[str, Connection]], scan_file: Path, backup_root: Path
) -> DeleteResult:
    """Delete connections from their profiles, after a backup.

    :param targets: type of service and connection
    :type targets: Iterable[tuple[str, Connection]]
    :param scan_file: file of the last scan, backed up too
    :type scan_file: Path
    :param backup_root: folder where the folder of this backup is created
    :type backup_root: Path

    :raises BackupError: if the backup failed. Nothing is deleted.
    """
    result = DeleteResult()
    # what to remove from each file, and the number of connections that it makes
    plan: dict[Path, set[str]] = {}
    counts: dict[Path, int] = {}
    # writes what QGIS still has in memory
    active_file()
    for service, connection in targets:
        found = False
        for path in settings_files(connection):
            keys = connection_keys(
                open_settings(path),
                WebService(service, connection.name, connection.url),
            )
            if keys:
                plan.setdefault(path, set()).update(keys)
                counts[path] = counts.get(path, 0) + (not found)
                found = True
        if not found:
            result.missing.append(connection)
    if not plan:
        return result

    result.backup = backup_root / datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
    contents = back_up(result.backup, scan_file, plan)
    for path, keys in plan.items():
        try:
            if is_active(path):
                edit_active_profile(keys)
            else:
                edit_file(path, keys, contents[path])
        except OSError as err:
            result.failures.append((path, str(err)))
        else:
            result.deleted += counts[path]
    return result
