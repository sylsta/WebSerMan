#! python3  # noqa: E265

"""Find the web services used by a QGIS project, without opening it in QGIS.

A .qgs file is an XML document, and a .qgz file is a zip archive that contains one. They are
read piece by piece and never extracted, because some of them are very large. Only the
source of the layers is kept:

.. code-block:: xml

    <qgis>
      <title>...</title>
      <projectlayers>
        <maplayer type="raster">
          <datasource>crs=EPSG:3857&amp;url=https://...&amp;layers=...</datasource>
          <layername>...</layername>
          <provider>wms</provider>

The sources come from the classes QgsDataSourceUri of QGIS: "a=1&b=2", percent-encoded, or
" a='1' b='2'" depending on the provider.
"""

# standard
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any
from urllib.parse import unquote, urlsplit

# project
from WebSerMan.core.catalog import (
    ARCGIS_URL,
    REQUEST_PARAMETERS,
    SERVICE_LABELS,
    ProjectLayer,
)

# ############################################################################
# ########## Globals ###############
# ##################################

# to increase if the same file would give another result: all the projects are read again
READER_VERSION: str = "1"

EXTENSIONS: tuple[str, ...] = (".qgs", ".qgz")
# Size of the XML document, in bytes. A small zip file may contain a huge document, by
# mistake or on purpose.
MAX_SIZE: int = 1_000_000_000
CHUNK_SIZE: int = 1_000_000

# types of services by data provider. "wms" also reads the XYZ tiles, see read_source().
PROVIDERS: dict[str, str] = {
    "wms": SERVICE_LABELS["wms"],
    "wcs": SERVICE_LABELS["wcs"],
    "wfs": SERVICE_LABELS["wfs"],
    "oapif": SERVICE_LABELS["wfs"],
    "arcgismapserver": SERVICE_LABELS["arcgisfeatureserver"],
    "arcgisfeatureserver": SERVICE_LABELS["arcgisfeatureserver"],
    "sensorthings": SERVICE_LABELS["sensorthings"],
    "vectortile": SERVICE_LABELS["vector-tile"],
    "xyzvectortiles": SERVICE_LABELS["vector-tile"],
    "arcgisvectortileservice": SERVICE_LABELS["vector-tile"],
    "cesiumtiles": SERVICE_LABELS["tiled-scene"],
    "quantizedmesh": SERVICE_LABELS["tiled-scene"],
    "esrii3s": SERVICE_LABELS["tiled-scene"],
}
# elements read, with the name of their value
LAYER: tuple[str, ...] = ("qgis", "projectlayers", "maplayer")
TEXTS: dict[tuple[str, ...], str] = {
    ("qgis", "title"): "title",
    (*LAYER, "datasource"): "datasource",
    (*LAYER, "layername"): "layername",
    (*LAYER, "provider"): "provider",
}

# "url='https://...' typename='roads'": a quote inside a value is escaped
QUOTED_PARAMETER: re.Pattern = re.compile(
    r"(?P<name>[\w:.-]+)=(?:'(?P<quoted>(?:[^'\\]|\\.)*)'|(?P<plain>[^\s']\S*))"
)

# ############################################################################
# ########## Classes ###############
# ##################################


class CanceledError(Exception):
    """The user stopped the search."""


class _ProjectTarget:
    """Receives the content of a project from the XML parser, without building a tree."""

    def __init__(self) -> None:
        """Constructor."""
        self.title = ""
        self.layers: list[dict[str, str]] = []
        self._path: list[str] = []
        self._key: str | None = None
        self._texts: list[str] = []

    def start(self, tag: str, attributes: dict[str, str]) -> None:
        """Beginning of an element."""
        self._path.append(tag)
        if len(self._path) == 1 and tag != "qgis":
            raise ValueError(f"not a QGIS project: {tag}")
        # the elements read are at most at the fourth level
        if len(self._path) > 4:
            return
        path = tuple(self._path)
        if path == LAYER:
            self.layers.append({"type": attributes.get("type", "")})
        self._key = TEXTS.get(path)
        self._texts = []

    def data(self, text: str) -> None:
        """Text of an element, possibly in several pieces."""
        if self._key is not None:
            self._texts.append(text)

    def end(self, _: str) -> None:
        """End of an element."""
        self._path.pop()
        if self._key is None:
            return
        text = "".join(self._texts)
        if self._key == "title":
            self.title = " ".join(text.split())
        else:
            self.layers[-1][self._key] = text
        self._key = None

    def close(self) -> None:
        """End of the document."""


# ############################################################################
# ########## Functions #############
# ##################################


def parse_source(source: str) -> dict[str, str]:
    """Read the parameters of the source of a layer.

    :param source: content of the "datasource" element
    :type source: str

    :return: decoded values by name
    :rtype: dict[str, str]
    """
    source = source.strip()
    # "url='...'" is never in the percent-encoded form, where the quotes are not used
    if re.search(r"(^|\s)[\w:.-]+='", source):
        return {
            match["name"]: (
                match["plain"]
                if match["quoted"] is None
                else re.sub(r"\\(.)", r"\1", match["quoted"])
            )
            for match in QUOTED_PARAMETER.finditer(source)
        }
    parameters: dict[str, str] = {}
    for item in source.split("&"):
        name, _, value = item.partition("=")
        # the layers of a WMS are repeated: only the first value is useful here
        parameters.setdefault(unquote(name), unquote(value))
    return parameters


def _connection_url(service: str, url: str) -> str:
    """Remove from the URL of a layer what the one of a connection does not have."""
    if service == SERVICE_LABELS["arcgisfeatureserver"]:
        # ".../FeatureServer/0": number of the layer
        parts = urlsplit(url)
        if match := ARCGIS_URL.match(parts.path):
            return parts._replace(path=match["url"]).geturl()
        return url
    if service not in (SERVICE_LABELS[code] for code in ("wms", "wfs", "wcs")):
        return url
    parts = urlsplit(url)
    parameters = [item for item in parts.query.split("&") if item]
    names = {item.partition("=")[0].lower() for item in parameters}
    if not names & {"layers", "layer", "typename", "typenames", "coverage"}:
        return url
    # complete request, in the projects of the first versions of QGIS
    kept = [
        item
        for item in parameters
        if item.partition("=")[0].lower() not in REQUEST_PARAMETERS
    ]
    return parts._replace(query="&".join(kept)).geturl()


def read_source(
    provider: str, layer_type: str, source: str
) -> tuple[str, str, dict[str, Any]] | None:
    """Recognize the web service of a layer.

    :param provider: data provider of the layer
    :type provider: str
    :param layer_type: type of layer, such as "vector-tile"
    :type layer_type: str
    :param source: content of the "datasource" element
    :type source: str

    :return: type of service, URL and options of the connection. None if the layer does \\
    not use a service.
    :rtype: tuple[str, str, dict[str, Any]] | None
    """
    provider = provider.strip().lower()
    if not provider and layer_type == "vector-tile":
        # before QGIS 3.30, or if the provider is not known
        provider = "vectortile"
    service = PROVIDERS.get(provider)
    if service is None:
        return None
    if provider == "wfs" and re.match(r"\s*https?://", source):
        # the source was the URL itself
        parameters = {"url": source.strip()}
    else:
        parameters = parse_source(source)
    if provider == "wms" and parameters.get("type") == "xyz":
        service = SERVICE_LABELS["xyz"]
    url = parameters.get("url", "").strip()
    try:
        if urlsplit(url).scheme.lower() not in ("http", "https", "file"):
            # local tiles
            return None
        url = _connection_url(service, url)
    except ValueError:
        return None

    # under the names of the settings of the connections
    options: dict[str, Any] = {
        name: parameters[name]
        for name in ("username", "password", "authcfg")
        if parameters.get(name)
    }
    if service in (SERVICE_LABELS["xyz"], SERVICE_LABELS["vector-tile"]):
        options |= {
            option: parameters[name]
            for name, option in (
                ("zmin", "zmin"),
                ("zmax", "zmax"),
                ("tilePixelRatio", "tile-pixel-ratio"),
                ("interpretation", "interpretation"),
                ("styleUrl", "styleUrl"),
            )
            if parameters.get(name)
        }
    arcgis = "arcgis" in (parameters.get("type"), parameters.get("serviceType"))
    if service == SERVICE_LABELS["vector-tile"] and (
        arcgis or provider == "arcgisvectortileservice"
    ):
        options["service-type"] = "arcgis"
    elif service == SERVICE_LABELS["tiled-scene"]:
        options["provider"] = provider
    headers = {
        name.partition(":")[2]: value
        for name, value in parameters.items()
        if name.startswith("http-header:") and value
    }
    if not headers and parameters.get("referer"):
        headers["referer"] = parameters["referer"]
    if headers:
        options["http-header"] = headers
    return service, url, options


def _parse(file: IO[bytes], is_canceled: Callable[[], bool]) -> _ProjectTarget:
    """Read an XML document piece by piece."""
    target = _ProjectTarget()
    parser = ET.XMLParser(target=target)
    size = 0
    while chunk := file.read(CHUNK_SIZE):
        if is_canceled():
            raise CanceledError
        # not the size announced by the zip file, which may be wrong
        size += len(chunk)
        if size > MAX_SIZE:
            raise ValueError("the project is too large")
        parser.feed(chunk)
    parser.close()
    return target


def read_project(
    path: Path, is_canceled: Callable[[], bool] = lambda: False
) -> tuple[str, tuple[ProjectLayer, ...]]:
    """Read the services used by a project.

    :param path: .qgs or .qgz file
    :type path: Path
    :param is_canceled: tells if the reading has to stop
    :type is_canceled: Callable[[], bool]

    :raises OSError: if the file can't be read
    :raises ValueError: if it is not a QGIS project
    :raises CanceledError: if it was stopped

    :return: title of the project, and services
    :rtype: tuple[str, tuple[ProjectLayer, ...]]
    """
    try:
        if path.suffix.lower() == ".qgz":
            with zipfile.ZipFile(path) as archive:
                names = [
                    name for name in archive.namelist() if name.lower().endswith(".qgs")
                ]
                if not names:
                    raise ValueError("no project in the .qgz file")
                with archive.open(names[0]) as file:
                    target = _parse(file, is_canceled)
        else:
            with path.open("rb") as file:
                target = _parse(file, is_canceled)
    except (
        ET.ParseError,
        zipfile.BadZipFile,
        zlib.error,
        EOFError,
        # encrypted file, or unknown compression
        RuntimeError,
    ) as err:
        raise ValueError(str(err) or type(err).__name__) from err

    names_by_service: dict[tuple[str, str], list[str]] = {}
    options: dict[tuple[str, str], dict[str, Any]] = {}
    for layer in target.layers:
        found = read_source(
            layer.get("provider", ""), layer["type"], layer.get("datasource", "")
        )
        if found is None:
            continue
        key = found[:2]
        names = names_by_service.setdefault(key, [])
        name = " ".join(layer.get("layername", "").split())
        if name not in names:
            names.append(name)
        options.setdefault(key, found[2])
    return target.title, tuple(
        ProjectLayer(service, url, tuple(names), options[service, url])
        for (service, url), names in names_by_service.items()
    )
