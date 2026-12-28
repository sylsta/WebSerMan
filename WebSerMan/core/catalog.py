#! python3  # noqa: E265

"""Catalog of the unique web services, built from the connections of the profiles.

The same service is often saved in several profiles: QGIS 4 imports the settings of the
QGIS 3 profiles, for example. It gives a single entry in the catalog.
"""

# standard
from collections.abc import Iterable
from dataclasses import dataclass, field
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

# Parameters that QGIS adds by itself to the requests: "https://a.org/wms" and
# "https://a.org/wms?SERVICE=WMS&REQUEST=GetCapabilities" are the same service.
IGNORED_PARAMETERS: tuple[str, ...] = ("service", "request", "version")
# types of services using these parameters
OGC_TYPES: tuple[str, ...] = ("WMS/WMTS", "WFS/OGC API Features", "WCS", "OGC CSW")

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


@dataclass
class CatalogEntry:
    """Unique web service."""

    service: str  # type, such as "WMS/WMTS"
    url: str
    connections: list[Connection] = field(default_factory=list)
    sources: list[PluginSource] = field(default_factory=list)
    # only for the services displayed by the archive
    archived: list["ArchivedService"] = field(default_factory=list)

    @property
    def to_check(self) -> bool:
        """Tell if it may not be a service: no connection, and doubtful in the plugins."""
        return not self.connections and not any(item.certain for item in self.sources)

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
        """Names of the connections, else the ones of the plugins, without duplicates."""
        names = [connection.name for connection in self.connections]
        names = names or [source.name for source in self.sources if source.name]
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
    return sorted(
        entries.values(),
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
        [entry.service, url, *entry.names, *entry.profiles, *entry.plugins]
    ).casefold()
    return all(word in text for word in search.casefold().split())
