#! python3  # noqa: E265

"""Save the result of the last scan to an XML file, and read it back.

The file is not in the folder of the plugin, which QGIS deletes at each update, but in the
folder of the active profile: ``<profile>/WebSerMan/scan.xml``.

The URLs are complete, with their passwords and keys: they are only hidden on screen and
in the exports. The file can therefore only be read by its owner, on Linux and macOS. On
Windows, it gets the rights of the folder of the profile.
"""

# standard
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# project
from WebSerMan.core.catalog import CatalogEntry, Connection, PluginSource

# ############################################################################
# ########## Globals ###############
# ##################################

# to increase if the structure of the file changes: the older files are then ignored
FORMAT_VERSION: str = "2"
# the first version did not have the plugins: it can still be read
READABLE_VERSIONS: tuple[str, ...] = ("1", FORMAT_VERSION)

# characters that XML does not allow, even escaped. Neither can the surrogates be encoded:
# Python uses them for the file names that are not valid UTF-8.
INVALID_CHARACTERS: re.Pattern = re.compile(
    "[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]"
)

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

    def clean(text: str) -> str:
        return INVALID_CHARACTERS.sub("\N{REPLACEMENT CHARACTER}", text)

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
    for entry in catalog.entries:
        service = ET.SubElement(
            root,
            "service",
            {"type": clean(entry.service), "url": clean(entry.url)},
        )
        for connection in entry.connections:
            ET.SubElement(
                service,
                "connection",
                {
                    "name": clean(connection.name),
                    "url": clean(connection.url),
                    "profile": clean(connection.profile),
                    "profile_path": clean(str(connection.profile_path)),
                },
            )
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
    ET.indent(root)

    # written beside then renamed: the previous file stays complete if the writing fails
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(".tmp")
    # access restricted before anything is written in it
    temporary_path.touch(mode=0o600)
    temporary_path.chmod(0o600)
    ET.ElementTree(root).write(temporary_path, encoding="utf-8", xml_declaration=True)
    temporary_path.replace(path)


def read_catalog(path: Path) -> Catalog | None:
    """Read a catalog.

    :param path: XML file
    :type path: Path

    :raises OSError: if the file exists but can't be read
    :raises ValueError: if its content is not the expected one

    :return: catalog, None if there is no file
    :rtype: Catalog | None
    """
    try:
        root = ET.parse(path).getroot()
    except FileNotFoundError:
        return None
    except ET.ParseError as err:
        raise ValueError(str(err)) from err

    if root.tag != "catalog" or root.get("version") not in READABLE_VERSIONS:
        raise ValueError(f"unknown format: {root.tag} {root.get('version')}")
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
        )
    except KeyError as err:
        raise ValueError(f"missing attribute: {err}") from err
