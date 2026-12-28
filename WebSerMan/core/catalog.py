#! python3  # noqa: E265

"""Catalog of the unique web services, built from the connections of the profiles.

The same service is often saved in several profiles: QGIS 4 imports the settings of the
QGIS 3 profiles, for example. It gives a single entry in the catalog.
"""

# standard
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    # this module does not need QGIS at runtime
    from pathlib import Path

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


@dataclass
class CatalogEntry:
    """Unique web service."""

    service: str  # type, such as "WMS/WMTS"
    url: str
    connections: list[Connection] = field(default_factory=list)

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
        """Names given to the connections, without duplicates."""
        return list(dict.fromkeys(connection.name for connection in self.connections))

    @property
    def profiles(self) -> list[str]:
        """Labels of the profiles that contain the service, without duplicates."""
        return list(dict.fromkeys(item.profile for item in self.connections))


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


def build_catalog(profiles: Iterable["ScannedProfile"]) -> list[CatalogEntry]:
    """Merge the connections of the profiles into unique services.

    :param profiles: result of the scan
    :type profiles: Iterable[ScannedProfile]

    :return: unique services, sorted by server, type then name
    :rtype: list[CatalogEntry]
    """
    entries: dict[tuple[str, str], CatalogEntry] = {}
    for profile in profiles:
        for service in profile.services:
            key = (service.service, normalize_url(service.service, service.url))
            # the URL displayed is the one of the first connection found
            entry = entries.setdefault(key, CatalogEntry(service.service, service.url))
            entry.connections.append(
                Connection(service.name, service.url, profile.label, profile.path)
            )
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
    text = "\n".join([entry.service, url, *entry.names, *entry.profiles]).casefold()
    return all(word in text for word in search.casefold().split())
