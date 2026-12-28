#! python3  # noqa: E265

"""Save the result of the last scan to an XML file, and read it back.

The file is not in the folder of the plugin, which QGIS deletes at each update, but in the
folder of the active profile: ``<profile>/WebSerMan/scan.xml``.

The URLs are complete, with their passwords and keys: they are only hidden on screen and
in the exports. The file can therefore only be read by its owner, on Linux and macOS. On
Windows, it gets the rights of the folder of the profile.
"""

# standard
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# project
from WebSerMan.core.archive_record import (
    ArchivedService,
    from_element,
    to_element,
)
from WebSerMan.core.catalog import CatalogEntry, Connection, PluginSource
from WebSerMan.core.xml_file import (
    add_options,
    clean,
    get_options,
    read_xml,
    write_xml,
)

# ############################################################################
# ########## Globals ###############
# ##################################

# to increase if the structure of the file changes: the older files are then ignored
FORMAT_VERSION: str = "3"
# The first version did not have the plugins, and the second one did not have the options of
# the connections: they can still be read.
READABLE_VERSIONS: tuple[str, ...] = ("1", "2", FORMAT_VERSION)

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass
class Catalog:
    """Result of a scan, as displayed by the panel."""

    date: datetime  # with its time zone
    entries: list[CatalogEntry]
    profile_count: int
    # files and folders that could not be read
    unread: list[str] = field(default_factory=list)
    # scan of the other users of the computer
    other_users: bool = False
    # search in the plugins
    plugins: bool = False
    # last complete search in the plugins, None if there is none
    plugins_date: datetime | None = None
    # services of a previous scan that could not be compared, see archive_compare.py
    waiting: list[ArchivedService] = field(default_factory=list)


# ############################################################################
# ########## Functions #############
# ##################################


def write_catalog(path: Path, catalog: Catalog) -> None:
    """Write a catalog, in place of the previous one.

    :param path: XML file. Its folder is created if needed.
    :type path: Path
    :param catalog: catalog to save
    :type catalog: Catalog

    :raises OSError: if the file can't be written
    """
    root = ET.Element(
        "catalog",
        {
            "version": FORMAT_VERSION,
            "date": catalog.date.isoformat(timespec="seconds"),
            "profiles": str(catalog.profile_count),
            "other_users": str(catalog.other_users).lower(),
            "plugins": str(catalog.plugins).lower(),
        },
    )
    if catalog.plugins_date is not None:
        root.set("plugins_date", catalog.plugins_date.isoformat(timespec="seconds"))
    for entry in catalog.entries:
        service = ET.SubElement(
            root,
            "service",
            {"type": clean(entry.service), "url": clean(entry.url)},
        )
        for connection in entry.connections:
            element = ET.SubElement(
                service,
                "connection",
                {
                    "name": clean(connection.name),
                    "url": clean(connection.url),
                    "profile": clean(connection.profile),
                    "profile_path": clean(str(connection.profile_path)),
                },
            )
            add_options(element, connection.options)
        for source in entry.sources:
            ET.SubElement(
                service,
                "plugin",
                {
                    "name": clean(source.name),
                    "url": clean(source.url),
                    "certain": str(source.certain).lower(),
                    "plugin": clean(source.plugin),
                    "version": clean(source.version),
                    "enabled": str(source.enabled).lower(),
                    "file": clean(source.file),
                    "line": str(source.line),
                    "profile": clean(source.profile),
                    "profile_path": clean(str(source.profile_path)),
                },
            )
    for unread in catalog.unread:
        ET.SubElement(root, "unread", {"path": clean(unread)})
    for record in catalog.waiting:
        to_element(root, "waiting", record)

    path.parent.mkdir(parents=True, exist_ok=True)
    write_xml(path, root)


def read_catalog(path: Path) -> Catalog | None:
    """Read a catalog.

    :param path: XML file
    :type path: Path

    :raises OSError: if the file exists but can't be read
    :raises ValueError: if its content is not the expected one

    :return: catalog, None if there is no file
    :rtype: Catalog | None
    """
    root = read_xml(path, "catalog", READABLE_VERSIONS)
    if root is None:
        return None
    plugins_date = root.get("plugins_date")
    try:
        return Catalog(
            date=datetime.fromisoformat(root.attrib["date"]),
            entries=[
                CatalogEntry(
                    service.attrib["type"],
                    service.attrib["url"],
                    [
                        Connection(
                            connection.attrib["name"],
                            connection.attrib["url"],
                            connection.attrib["profile"],
                            Path(connection.attrib["profile_path"]),
                            get_options(connection),
                        )
                        for connection in service.iter("connection")
                    ],
                    [
                        PluginSource(
                            service=service.attrib["type"],
                            name=source.attrib["name"],
                            url=source.attrib["url"],
                            certain=source.attrib["certain"] == "true",
                            plugin=source.attrib["plugin"],
                            version=source.attrib["version"],
                            enabled=source.attrib["enabled"] == "true",
                            file=source.attrib["file"],
                            line=int(source.attrib["line"]),
                            profile=source.attrib["profile"],
                            profile_path=Path(source.attrib["profile_path"]),
                        )
                        for source in service.iter("plugin")
                    ],
                )
                for service in root.iter("service")
            ],
            profile_count=int(root.attrib["profiles"]),
            unread=[unread.attrib["path"] for unread in root.iter("unread")],
            other_users=root.attrib["other_users"] == "true",
            plugins=root.get("plugins") == "true",
            plugins_date=(
                datetime.fromisoformat(plugins_date) if plugins_date else None
            ),
            waiting=[from_element(element) for element in root.iter("waiting")],
        )
    except KeyError as err:
        raise ValueError(f"missing attribute: {err}") from err
