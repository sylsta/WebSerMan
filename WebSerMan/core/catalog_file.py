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
from WebSerMan.core.catalog import (
    CatalogEntry,
    Connection,
    PluginSource,
    Project,
    ProjectLayer,
)
from WebSerMan.core.project_reader import READER_VERSION
from WebSerMan.core.project_usage import attach_projects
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
# the connections: they can still be read. The projects did not change the version: the
# previous versions of the plugin ignore them.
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
    # search in the projects
    with_projects: bool = False
    projects: list[Project] = field(default_factory=list)
    # projects ignored: not downloaded by a cloud service, or saved in a database
    not_downloaded: list[str] = field(default_factory=list)
    in_database: int = 0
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
        if entry.only_in_projects:
            # found again from the projects, see read_catalog()
            continue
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
    if catalog.with_projects:
        _add_projects(root, catalog)
    for unread in catalog.unread:
        ET.SubElement(root, "unread", {"path": clean(unread)})
    for record in catalog.waiting:
        to_element(root, "waiting", record)

    path.parent.mkdir(parents=True, exist_ok=True)
    write_xml(path, root)


def _add_projects(root: ET.Element, catalog: Catalog) -> None:
    """Write the projects, with the services that they use."""
    parent = ET.SubElement(
        root,
        "projects",
        {"reader": READER_VERSION, "in_database": str(catalog.in_database)},
    )
    for project in catalog.projects:
        element = ET.SubElement(
            parent,
            "project",
            {
                "path": clean(str(project.path)),
                "title": clean(project.title),
                "modified": str(project.modified),
                "size": str(project.size),
                "date": project.date.isoformat(timespec="seconds"),
                "available": str(project.available).lower(),
            },
        )
        for layer in project.layers:
            layer_element = ET.SubElement(
                element,
                "layers",
                {"type": clean(layer.service), "url": clean(layer.url)},
            )
            for name in layer.names:
                ET.SubElement(layer_element, "layer", {"name": clean(name)})
            add_options(layer_element, layer.options)
    for path in catalog.not_downloaded:
        ET.SubElement(parent, "not_downloaded", {"path": clean(path)})


def _get_projects(parent: ET.Element) -> list[Project]:
    """Read the projects written by _add_projects()."""
    # -1: read again if this version of the plugin reads them in another way
    same_reader = parent.get("reader") == READER_VERSION
    return [
        Project(
            path=Path(element.attrib["path"]),
            title=element.attrib["title"],
            layers=tuple(
                ProjectLayer(
                    layer.attrib["type"],
                    layer.attrib["url"],
                    tuple(item.attrib["name"] for item in layer.iter("layer")),
                    get_options(layer),
                )
                for layer in element.iter("layers")
            ),
            modified=int(element.attrib["modified"]) if same_reader else -1,
            size=int(element.attrib["size"]),
            date=datetime.fromisoformat(element.attrib["date"]),
            available=element.attrib["available"] == "true",
        )
        for element in parent.iter("project")
    ]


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
    parent = root.find("projects")
    try:
        catalog = Catalog(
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
            with_projects=parent is not None,
            waiting=[from_element(element) for element in root.iter("waiting")],
        )
        if parent is not None:
            catalog.projects = _get_projects(parent)
            catalog.in_database = int(parent.attrib["in_database"])
            catalog.not_downloaded = [
                element.attrib["path"] for element in parent.iter("not_downloaded")
            ]
            catalog.entries = attach_projects(catalog.entries, catalog.projects)
        return catalog
    except KeyError as err:
        raise ValueError(f"missing attribute: {err}") from err
