#! python3  # noqa: E265

"""Service that disappeared from a profile or from a plugin, as kept in the archive."""

# standard
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

# project
from WebSerMan.core.catalog import (
    CatalogEntry,
    Connection,
    PluginSource,
    normalize_url,
)
from WebSerMan.core.secrets import is_secret_name, remove_secrets
from WebSerMan.core.xml_file import add_options, clean, get_options

# ############################################################################
# ########## Globals ###############
# ##################################

# -- Why a service disappeared
PROFILE_DELETED: str = "profile_deleted"
CONNECTION_DELETED: str = "connection_deleted"
# the connection now has another URL
CONNECTION_CHANGED: str = "connection_changed"
PLUGIN_DELETED: str = "plugin_deleted"
# the plugin is still there, without the service
PLUGIN_CHANGED: str = "plugin_changed"
# by the user, with this plugin
DELETED_HERE: str = "deleted_here"

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class ArchivedService:
    """Service of a profile, or of a plugin, at the time when it was last seen."""

    service: str  # type, such as "WMS/WMTS"
    name: str
    url: str
    profile: str  # label of the profile
    # a text, and not a Path: it may come from another operating system
    profile_path: str
    seen: datetime  # last scan that found it
    options: dict[str, Any] = field(default_factory=dict, compare=False)

    # -- Only for the services of the plugins
    plugin: str = ""
    version: str = ""
    file: str = ""  # relative to the folder of the plugins

    # -- Once archived
    key: str = ""  # identifies the service in the archive of its computer
    date: datetime | None = None  # when its disappearance was noticed
    reason: str = ""
    # True if passwords, keys or headers were removed from it
    without_secrets: bool = False

    # -- Read from the file that contains it
    computer: str = ""
    computer_name: str = ""
    owner: str = ""

    @property
    def plugin_folder(self) -> str:
        """Folder of the plugin, empty for a connection."""
        return self.file.partition("/")[0]

    @property
    def identity(self) -> tuple[str, ...]:
        """What makes it different from the other services of the same computer."""
        # a plugin may contain the same URL several times, under several names
        name = self.plugin_folder or self.name
        kind = "plugin" if self.file else "connection"
        url = normalize_url(self.service, self.url)
        return (kind, self.profile, self.profile_path, self.service, name, url)


# ############################################################################
# ########## Functions #############
# ##################################


def connection_record(
    service: str, connection: Connection, seen: datetime
) -> ArchivedService:
    """Describe a connection of the catalog."""
    return ArchivedService(
        service=service,
        name=connection.name,
        url=connection.url,
        profile=connection.profile,
        profile_path=str(connection.profile_path),
        seen=seen,
        options=dict(connection.options),
    )


def source_record(source: PluginSource, seen: datetime) -> ArchivedService:
    """Describe a service of a plugin of the catalog."""
    return ArchivedService(
        service=source.service,
        name=source.name,
        url=source.url,
        profile=source.profile,
        profile_path=str(source.profile_path),
        seen=seen,
        plugin=source.plugin,
        version=source.version,
        file=source.file,
    )


def strip_secrets(record: ArchivedService) -> ArchivedService:
    """Remove the passwords, the keys and the HTTP headers of a service.

    The user name and the identifier of a QGIS authentication are kept: they are useless
    without the password, or without the database of the profile.
    """
    if record.without_secrets:
        return record
    options: dict[str, Any] = {}
    for name, value in record.options.items():
        if name == "http-header":
            # a header is often a key, whatever its name: only this one is known
            headers = value if isinstance(value, dict) else {}
            value = {
                header: remove_secrets(str(text))
                for header, text in headers.items()
                if header.lower() == "referer"
            }
        elif is_secret_name(name):
            value = ""
        elif isinstance(value, str):
            value = remove_secrets(value)
        if value or not record.options[name]:
            options[name] = value
    url = remove_secrets(record.url)
    if url == record.url and options == record.options:
        return record
    return replace(record, url=url, options=options, without_secrets=True)


def to_element(parent: ET.Element, tag: str, record: ArchivedService) -> None:
    """Write a service to an XML file."""
    attributes = {
        "type": record.service,
        "name": record.name,
        "url": record.url,
        "profile": record.profile,
        "profile_path": record.profile_path,
        "seen": record.seen.isoformat(timespec="seconds"),
        "plugin": record.plugin,
        "version": record.version,
        "file": record.file,
        "key": record.key,
        "date": record.date.isoformat(timespec="seconds") if record.date else "",
        "reason": record.reason,
        "without_secrets": "true" if record.without_secrets else "",
    }
    element = ET.SubElement(
        parent, tag, {name: clean(value) for name, value in attributes.items() if value}
    )
    add_options(element, record.options)


def from_element(element: ET.Element, **origin: str) -> ArchivedService:
    """Read a service from an XML file.

    :param element: written by to_element()
    :type element: ET.Element
    :param origin: attributes of the file: "computer", "computer_name" and "owner"
    :type origin: str

    :raises KeyError: if an attribute is missing
    :raises ValueError: if a value is not the expected one
    """
    get = element.get
    date = get("date")
    return ArchivedService(
        service=element.attrib["type"],
        name=get("name", ""),
        url=element.attrib["url"],
        profile=element.attrib["profile"],
        profile_path=element.attrib["profile_path"],
        seen=datetime.fromisoformat(element.attrib["seen"]),
        options=get_options(element),
        plugin=get("plugin", ""),
        version=get("version", ""),
        file=get("file", ""),
        key=get("key", ""),
        date=datetime.fromisoformat(date) if date else None,
        reason=get("reason", ""),
        without_secrets=get("without_secrets") == "true",
        **origin,
    )


def build_archive_entries(records: Iterable[ArchivedService]) -> list[CatalogEntry]:
    """Merge the archived services as the catalog does, but separately for each owner.

    :param records: archived services
    :type records: Iterable[ArchivedService]

    :return: unique services. Their connections are the ones that disappeared.
    :rtype: list[CatalogEntry]
    """
    entries: dict[tuple[str, str, str], CatalogEntry] = {}
    # the last one that disappeared first: it gives its name
    for record in sorted(
        records, key=lambda item: item.date or item.seen, reverse=True
    ):
        url = normalize_url(record.service, record.url)
        key = (record.owner.casefold(), record.service, url)
        entry = entries.setdefault(key, CatalogEntry(record.service, record.url))
        entry.archived.append(record)
        path = Path(record.profile_path)
        if record.file:
            entry.sources.append(
                PluginSource(
                    service=record.service,
                    name=record.name,
                    url=record.url,
                    certain=True,
                    plugin=record.plugin,
                    version=record.version,
                    enabled=True,
                    file=record.file,
                    line=0,
                    profile=record.profile,
                    profile_path=path,
                )
            )
        else:
            entry.connections.append(
                Connection(
                    record.name, record.url, record.profile, path, record.options
                )
            )
    return list(entries.values())


def is_present(entry: CatalogEntry, catalog: Iterable[CatalogEntry]) -> bool:
    """Tell if an archived service is still in the catalog, whatever the profile.

    :param entry: archived service
    :type entry: CatalogEntry
    :param catalog: services of the last scan
    :type catalog: Iterable[CatalogEntry]
    """
    # without its key, it can only be compared to the other ones without theirs
    stripped = any(record.without_secrets for record in entry.archived)
    url = normalize_url(entry.service, entry.url)
    return any(
        other.service == entry.service
        and normalize_url(
            other.service, remove_secrets(other.url) if stripped else other.url
        )
        == url
        for other in catalog
    )
