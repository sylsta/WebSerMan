#! python3  # noqa: E265

"""Catalog of the unique web services, built from the connections of the profiles.

The same service is often saved in several profiles: QGIS 4 imports the settings of the
QGIS 3 profiles, for example. It gives a single entry in the catalog.

The plugins and the projects also contain services: see plugin_scanner.py and
project_usage.py.
"""

# standard
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if TYPE_CHECKING:
    # this module does not need QGIS at runtime
    from pathlib import Path

    from WebSerMan.core.archive_record import ArchivedService
    from WebSerMan.core.profile_scanner import ScannedProfile

# ############################################################################
# ########## Globals ###############
# ##################################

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

# Parameters that QGIS adds by itself to the requests: "https://a.org/wms" and
# "https://a.org/wms?SERVICE=WMS&REQUEST=GetCapabilities" are the same service.
IGNORED_PARAMETERS: tuple[str, ...] = ("service", "request", "version")
# types of services using these parameters
OGC_TYPES: tuple[str, ...] = ("WMS/WMTS", "WFS/OGC API Features", "WCS", "OGC CSW")
# Parameters of a request, which are not in the URL of a connection. The others, such as
# "map" or a key, belong to it.
REQUEST_PARAMETERS: frozenset[str] = frozenset(
    ("service", "request", "version", "layers", "layer", "styles", "style", "crs")
    + ("srs", "bbox", "width", "height", "format", "transparent", "tilematrixset")
    + ("tilematrix", "tilerow", "tilecol", "typename", "typenames", "outputformat")
    + ("srsname", "count", "maxfeatures", "startindex", "resulttype", "coverage")
    + ("coverageid", "exceptions", "info_format", "query_layers", "feature_count")
    + ("i", "j", "x", "y", "dpi", "map_resolution", "format_options", "cql_filter")
    + ("filter", "propertyname", "featureid", "sld", "sld_body", "legend_options")
    + ("elementsetname", "constraint", "constraintlanguage", "namespaces")
)
# URL of a service of an ArcGIS server, or of the server
ARCGIS_URL: re.Pattern = re.compile(
    r"^(?P<url>.*/rest/services(?:/.*?/(?:Map|Feature|Image)Server)?)(?=/|$)",
    re.IGNORECASE,
)

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class Connection:
    """Connection to a service, saved in a profile."""

    name: str
    url: str  # as saved: may slightly differ from the one of the entry
    profile: str  # label of the profile
    profile_path: "Path"
    # everything else that QGIS saves: user name, headers, zoom levels...
    options: dict[str, Any] = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class PluginSource:
    """Service found in the files of a plugin installed in a profile."""

    service: str  # type, such as "WMS/WMTS"
    name: str  # empty if the plugin does not name it
    url: str
    certain: bool  # False if the URL has to be checked by the user
    plugin: str  # name of the plugin
    version: str
    enabled: bool  # False if the profile does not load the plugin
    file: str  # relative to the folder of the plugins
    line: int  # 0 if unknown
    profile: str  # label of the profile
    profile_path: "Path"

    @property
    def plugin_label(self) -> str:
        """Name and version of the plugin."""
        return f"{self.plugin} {self.version}".strip()


@dataclass(frozen=True)
class ProjectLayer:
    """Service used by one or several layers of a project."""

    service: str  # type, such as "WMS/WMTS"
    url: str
    names: tuple[str, ...]  # names of the layers
    # what a connection would also save: user name, zoom levels...
    options: dict[str, Any] = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class Project:
    """Project file, with the services that it uses."""

    path: "Path"
    title: str  # empty if the user did not type one
    layers: tuple[ProjectLayer, ...]
    # state of the file when it was read: it is only read again if it changed
    modified: int  # in nanoseconds
    size: int
    date: datetime  # when it was read
    # False if the file could not be reached since: this is its last known content
    available: bool = True


@dataclass(frozen=True)
class ProjectUse:
    """Service of the catalog used by a project."""

    project: Project
    layer: ProjectLayer
    # False if the URL of the project is close to the one of the service, but different
    certain: bool


@dataclass
class CatalogEntry:
    """Unique web service."""

    service: str  # type, such as "WMS/WMTS"
    url: str
    connections: list[Connection] = field(default_factory=list)
    sources: list[PluginSource] = field(default_factory=list)
    uses: list[ProjectUse] = field(default_factory=list)
    # only for the services displayed by the archive
    archived: list["ArchivedService"] = field(default_factory=list)

    @property
    def to_check(self) -> bool:
        """Tell if it may not be a service: only in the plugins, and doubtful there."""
        return not self.connections and not any(
            item.certain for item in [*self.sources, *self.uses]
        )

    @property
    def only_in_projects(self) -> bool:
        """Tell if neither a connection nor a plugin contains the service."""
        return not self.connections and not self.sources

    @property
    def projects(self) -> list[Project]:
        """Projects that use the service, without duplicates."""
        return list(
            {use.project.path: use.project for use in self.uses if use.certain}.values()
        )

    @property
    def possible_projects(self) -> list[Project]:
        """Other projects that may use the service, without duplicates."""
        known = {project.path for project in self.projects}
        return list(
            {
                use.project.path: use.project
                for use in self.uses
                if use.project.path not in known
            }.values()
        )

    @property
    def plugins(self) -> list[str]:
        """Names of the plugins that contain the service, without duplicates."""
        return list(dict.fromkeys(item.plugin for item in self.sources))

    @property
    def count(self) -> int:
        """Number of connections and plugins. The same version of a plugin counts once."""
        return len(self.connections) + len({item.plugin_label for item in self.sources})

    @property
    def server(self) -> str:
        """Name of the server, empty for a local file."""
        try:
            return urlsplit(self.url).hostname or ""
        except ValueError:
            # invalid URL, such as "https://[a.org/"
            return ""

    @property
    def names(self) -> list[str]:
        """Names of the connections, else the ones of the plugins, without duplicates.

        The name of a layer is only used if it is the only one: the other services have
        several layers, whose names say nothing about the service.
        """
        names = [connection.name for connection in self.connections]
        names = names or [source.name for source in self.sources if source.name]
        if not names:
            layers = {
                name for use in self.uses if use.certain for name in use.layer.names
            }
            names = [name for name in layers if name] if len(layers) == 1 else []
        return list(dict.fromkeys(names)) or [self.server or self.url]

    @property
    def profiles(self) -> list[str]:
        """Labels of the profiles that contain the service, without duplicates."""
        return list(
            dict.fromkeys(item.profile for item in [*self.connections, *self.sources])
        )


# ############################################################################
# ########## Functions #############
# ##################################


def normalize_url(service: str, url: str) -> str:
    """Get the form of a URL used to compare two services.

    :param service: type of the service
    :type service: str
    :param url: URL of the service
    :type url: str

    :return: URL with a lowercase server, without final "/", "?" or "&", and without the \\
    parameters added by QGIS. It is meant for comparison only, not to be used as a URL.
    :rtype: str
    """
    url = url.strip()
    try:
        parts = urlsplit(url)
    except ValueError:
        return url

    parameters = [parameter for parameter in parts.query.split("&") if parameter]
    if service.startswith(OGC_TYPES):
        parameters = [
            parameter
            for parameter in parameters
            if parameter.partition("=")[0].lower() not in IGNORED_PARAMETERS
        ]
    # the user name and the password are case-sensitive, unlike the server
    user_info, separator, server = parts.netloc.rpartition("@")
    return parts._replace(
        netloc=f"{user_info}{separator}{server.lower()}",
        path=parts.path.rstrip("/"),
        query="&".join(parameters),
    ).geturl()


def build_catalog(
    profiles: Iterable["ScannedProfile"], sources: Iterable[PluginSource] = ()
) -> list[CatalogEntry]:
    """Merge the connections of the profiles into unique services.

    :param profiles: result of the scan
    :type profiles: Iterable[ScannedProfile]
    :param sources: services found in the plugins
    :type sources: Iterable[PluginSource]

    :return: unique services, sorted by server, type then name
    :rtype: list[CatalogEntry]
    """
    entries: dict[tuple[str, str], CatalogEntry] = {}
    for profile in profiles:
        for service in profile.services:
            key = (service.service, normalize_url(service.service, service.url))
            # the URL displayed is the one of the first connection found
            entry = entries.setdefault(key, CatalogEntry(service.service, service.url))
            options = dict(profile.options.get(service, {}))
            options.pop("url", None)
            entry.connections.append(
                Connection(
                    service.name, service.url, profile.label, profile.path, options
                )
            )
    for source in sources:
        key = (source.service, normalize_url(source.service, source.url))
        entry = entries.setdefault(key, CatalogEntry(source.service, source.url))
        entry.sources.append(source)
    return sort_catalog(entries.values())


def sort_catalog(entries: Iterable[CatalogEntry]) -> list[CatalogEntry]:
    """Sort the services by server, type then name."""
    return sorted(
        entries,
        key=lambda entry: (entry.server, entry.service, entry.names[0].casefold()),
    )


def matches(entry: CatalogEntry, search: str, url: str) -> bool:
    """Tell if a service contains all the words searched, in any order.

    :param entry: service
    :type entry: CatalogEntry
    :param search: words typed by the user
    :type search: str
    :param url: URL as displayed: a hidden password must not be found
    :type url: str
    """
    text = "\n".join(
        [
            entry.service,
            url,
            *entry.names,
            *entry.profiles,
            *entry.plugins,
            *(use.project.path.name for use in entry.uses),
            *(use.project.title for use in entry.uses),
        ]
    ).casefold()
    return all(word in text for word in search.casefold().split())
