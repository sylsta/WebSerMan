#! python3  # noqa: E265

"""Find which services of the catalog the projects use.

The URL of a layer is often a little different from the one of the connection. A wrong
answer would let the user delete a service that they need, so there are two levels:

- certain: same service, apart from the parameters of the requests;
- possible: same type, server and path, but another key, "map" parameter or protocol. The
  user has to check.
"""

# standard
from collections.abc import Iterable
from urllib.parse import unquote, urlsplit

# project
from WebSerMan.core.catalog import (
    SERVICE_LABELS,
    CatalogEntry,
    Project,
    ProjectLayer,
    ProjectUse,
    normalize_url,
    sort_catalog,
)

# ############################################################################
# ########## Globals ###############
# ##################################

ARCGIS: str = SERVICE_LABELS["arcgisfeatureserver"]
STAC: str = SERVICE_LABELS["stac"]

# ############################################################################
# ########## Functions #############
# ##################################


def is_traceable(service: str) -> bool:
    """Tell if a project keeps the address of a type of service.

    The catalogs are only used to find data: the layers have the address of the data.

    :param service: type of service
    :type service: str
    """
    # "OGC CSW 2.0.2" and "OGC API - Records"
    return service != STAC and not service.startswith("OGC ")


def _exact_key(service: str, url: str) -> tuple[str, str]:
    """Identify a service, whatever the way its URL is written."""
    return service, unquote(normalize_url(service, url))


def _close_key(service: str, url: str) -> tuple[str, str, str] | None:
    """Identify what is probably the same service, None if the URL is not valid."""
    try:
        parts = urlsplit(url.strip())
        server = parts.hostname or ""
        port = parts.port
    except ValueError:
        return None
    if not server:
        return None
    if port not in (None, 80, 443):
        server += f":{port}"
    return service, server, unquote(parts.path).rstrip("/")


def _parents(url: str) -> list[str]:
    """List the folders of an ArcGIS server that contain a service, from the closest."""
    parents = []
    while "/rest/services/" in url.lower():
        url = url.rpartition("/")[0]
        parents.append(url)
    return parents


def attach_projects(
    entries: Iterable[CatalogEntry], projects: Iterable[Project]
) -> list[CatalogEntry]:
    """Add the projects to the services that they use.

    The services that are only in the projects are added to the catalog. What a previous
    call added is replaced.

    :param entries: services of the catalog
    :type entries: Iterable[CatalogEntry]
    :param projects: projects read
    :type projects: Iterable[Project]

    :return: services, sorted as by build_catalog()
    :rtype: list[CatalogEntry]
    """
    result = [entry for entry in entries if not entry.only_in_projects]
    exact: dict[tuple, list[CatalogEntry]] = {}
    close: dict[tuple, list[CatalogEntry]] = {}
    for entry in result:
        entry.uses = []
        # the connections of an entry may have slightly different URLs
        exact.setdefault(_exact_key(entry.service, entry.url), []).append(entry)
        if key := _close_key(entry.service, entry.url):
            close.setdefault(key, []).append(entry)

    for project in projects:
        for layer in project.layers:
            key = _exact_key(layer.service, layer.url)
            found = _find(exact, key)
            if not found and urlsplit(layer.url).scheme.lower() in ("http", "https"):
                entry = CatalogEntry(layer.service, layer.url)
                result.append(entry)
                exact[key] = found = [entry]
            for entry in found:
                entry.uses.append(ProjectUse(project, layer, True))
            if all(entry.only_in_projects for entry in found):
                for entry in _find_close(close, layer):
                    entry.uses.append(ProjectUse(project, layer, False))
    return sort_catalog(result)


def _find(
    index: dict[tuple, list[CatalogEntry]], key: tuple[str, str]
) -> list[CatalogEntry]:
    """Find the services that have this URL, or that contain it for ArcGIS."""
    service, url = key
    found = list(index.get(key, []))
    if service == ARCGIS:
        # the connection is often the one of the whole server
        for parent in _parents(url):
            found += [
                entry
                for entry in index.get((service, parent), [])
                if not entry.only_in_projects
            ]
    return found


def _find_close(
    index: dict[tuple, list[CatalogEntry]], layer: ProjectLayer
) -> list[CatalogEntry]:
    """Find the services that are probably the one of a layer."""
    key = _close_key(layer.service, layer.url)
    if key is None:
        return []
    service, server, path = key
    paths = [path, *(_parents(path) if service == ARCGIS else [])]
    return [entry for item in paths for entry in index.get((service, server, item), [])]
