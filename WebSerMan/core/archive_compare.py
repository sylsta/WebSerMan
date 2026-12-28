#! python3  # noqa: E265

"""Find the services that disappeared since the previous scan.

A service is only lost if its absence is certain. If its profile could not be read, or if
the plugins were not searched, it waits: it is compared again after the next scan.
"""

# standard
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

# project
from WebSerMan.core.archive_record import (
    CONNECTION_CHANGED,
    CONNECTION_DELETED,
    PLUGIN_CHANGED,
    PLUGIN_DELETED,
    PROFILE_DELETED,
    ArchivedService,
    connection_record,
    source_record,
)
from WebSerMan.core.catalog import normalize_url
from WebSerMan.core.catalog_file import Catalog
from WebSerMan.core.plugin_scanner import PluginScan
from WebSerMan.core.profile_scanner import (
    ScannedProfile,
    ScanResult,
    list_data_folders,
    profile_user,
)

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass
class Comparison:
    """Services of the previous scan that the new one did not find."""

    lost: list[ArchivedService] = field(default_factory=list)
    # nothing proves that they disappeared
    waiting: list[ArchivedService] = field(default_factory=list)


# ############################################################################
# ########## Functions #############
# ##################################


def known_connections(catalog: Catalog | None) -> list[ArchivedService]:
    """Connections of a scan, and the ones that waited for a new comparison.

    The profiles of the other users are ignored: what they delete is their business, and
    an archive may be shared.
    """
    if catalog is None:
        return []
    records = [
        connection_record(entry.service, connection, catalog.date)
        for entry in catalog.entries
        for connection in entry.connections
        if not profile_user(connection.profile_path)
    ]
    return records + [record for record in catalog.waiting if not record.file]


def known_sources(catalog: Catalog | None) -> list[ArchivedService]:
    """Services found in the plugins, and the ones that waited for a new comparison.

    The doubtful URLs are ignored: they change with each version of a plugin.
    """
    if catalog is None:
        return []
    records = [
        source_record(source, catalog.plugins_date or catalog.date)
        for entry in catalog.entries
        for source in entry.sources
        if source.certain and not profile_user(source.profile_path)
    ]
    return records + [record for record in catalog.waiting if record.file]


def profile_is_deleted(path: Path, denied_paths: Iterable[Path]) -> bool:
    """Tell if a profile that was not scanned was really deleted.

    It may also be on a disk that is not connected, or in a folder of profiles that this
    session of QGIS does not use.

    :param path: folder of the profile
    :type path: Path
    :param denied_paths: folders that could not be read
    :type denied_paths: Iterable[Path]
    """
    root = path.parent
    try:
        if path.exists() or root in denied_paths:
            return False
        if root.is_dir():
            return True
        # the folder of a whole version of QGIS was deleted
        data_folder = list_data_folders()[0]
        return root.is_relative_to(data_folder) and data_folder.is_dir()
    except OSError:
        return False


def _find_profile(
    record: ArchivedService, profiles: Iterable[ScannedProfile]
) -> ScannedProfile | None:
    """Profile of a service in the new scan, None if it is not there."""
    application = record.profile.partition("/")[0]
    path = Path(record.profile_path)
    for profile in profiles:
        if profile.application == application and profile.path == path:
            return profile
    return None


def compare_connections(
    records: Iterable[ArchivedService], result: ScanResult
) -> Comparison:
    """Search the connections of the previous scan in the new one.

    A connection that was only renamed is not lost.

    :param records: see known_connections()
    :type records: Iterable[ArchivedService]
    :param result: new scan
    :type result: ScanResult
    """
    comparison = Comparison()
    for record in records:
        profile = _find_profile(record, result.profiles)
        if profile is None:
            if profile_is_deleted(Path(record.profile_path), result.denied_paths):
                comparison.lost.append(replace(record, reason=PROFILE_DELETED))
            else:
                comparison.waiting.append(record)
            continue
        same_type = [
            item for item in profile.services if item.service == record.service
        ]
        url = normalize_url(record.service, record.url)
        if any(normalize_url(item.service, item.url) == url for item in same_type):
            continue
        if profile.unreadable_files:
            comparison.waiting.append(record)
            continue
        changed = any(item.name == record.name for item in same_type)
        reason = CONNECTION_CHANGED if changed else CONNECTION_DELETED
        comparison.lost.append(replace(record, reason=reason))
    return comparison


def compare_sources(
    records: Iterable[ArchivedService],
    profiles: Iterable[ScannedProfile],
    denied_paths: Iterable[Path],
    result: PluginScan,
) -> Comparison:
    """Search the services of the plugins of the previous scan in the new one.

    :param records: see known_sources()
    :type records: Iterable[ArchivedService]
    :param profiles: profiles of the new scan
    :type profiles: Iterable[ScannedProfile]
    :param denied_paths: folders that could not be read
    :type denied_paths: Iterable[Path]
    :param result: complete search in the plugins of these profiles
    :type result: PluginScan
    """
    comparison = Comparison()
    found = {source_record(source, datetime.min).identity for source in result.sources}
    unread = [Path(path) for path in result.unread]
    for record in records:
        if record.identity in found:
            continue
        path = Path(record.profile_path)
        if _find_profile(record, profiles) is None:
            if profile_is_deleted(path, denied_paths):
                comparison.lost.append(replace(record, reason=PROFILE_DELETED))
            else:
                comparison.waiting.append(record)
            continue
        folder = path / "python" / "plugins" / record.plugin_folder
        if folder.parent in unread or any(
            item.is_relative_to(folder) for item in unread
        ):
            comparison.waiting.append(record)
        elif not folder.is_dir():
            comparison.lost.append(replace(record, reason=PLUGIN_DELETED))
        elif (folder / "metadata.txt").is_file():
            comparison.lost.append(replace(record, reason=PLUGIN_CHANGED))
        else:
            # not a plugin at the moment: being updated, for example
            comparison.waiting.append(record)
    return comparison
