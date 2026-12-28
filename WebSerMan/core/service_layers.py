#! python3  # noqa: E265

"""Layers offered by a service: what to request from it, and how to read its replies.

QGIS does the same thing in its data providers, but does not give access to it from Python
without saving a connection first: see QgsWmsCapabilities, QgsWfsGetCapabilitiesRequest,
QgsOapifLandingPageRequest and QgsArcGisRestQueryUtils in its sources.

This module sends nothing (see gui/layer_loader.py), and does not need QGIS.
"""

# standard
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

# project
from WebSerMan.core.availability import capabilities_url
from WebSerMan.core.catalog import SERVICE_LABELS

# ############################################################################
# ########## Globals ###############
# ##################################

# types of services whose layers can be listed
LISTED_SERVICES: tuple[str, ...] = tuple(
    SERVICE_LABELS[code] for code in ("wms", "wfs", "arcgisfeatureserver")
)

# -- Kinds of requests
CAPABILITIES: str = "capabilities"  # WMS, WMTS and WFS
LANDING_PAGE: str = "landing_page"  # OGC API - Features
COLLECTIONS: str = "collections"
ARCGIS: str = "arcgis"

# -- Kinds of layers
WMS: str = "wms"
WMTS: str = "wmts"
WFS: str = "wfs"
OAPIF: str = "oapif"
# an ArcGIS layer can be opened as features, as an image, or both
ARCGIS_LAYER: str = "arcgis_layer"
ARCGIS_IMAGE_SERVICE: str = "arcgis_image_service"

# value of the "version" option of the WFS connections
OAPIF_VERSION: str = "OGC_API_FEATURES"

# services of ArcGIS that contain layers. The scenes are not read yet.
ARCGIS_TYPES: tuple[str, ...] = ("FeatureServer", "MapServer", "ImageServer")
# ".../rest/services", then a service, then the number of a layer
ARCGIS_ROOT: re.Pattern = re.compile(r"^(.*/rest/services)(?:/|$)", re.IGNORECASE)
ARCGIS_SERVICE: re.Pattern = re.compile(
    r"^(?P<service>.*/(?P<type>FeatureServer|MapServer|ImageServer))(?:/(?P<id>\d+))?/?$",
    re.IGNORECASE,
)

# "EPSG:2154", "urn:ogc:def:crs:EPSG::2154", "http://www.opengis.net/def/crs/EPSG/0/2154" or
# "http://www.opengis.net/gml/srs/epsg.xml#2154"
EPSG: re.Pattern = re.compile(
    r"^(?:EPSG:|urn:(?:x-)?ogc:def:crs:EPSG:[^:]*:|urn:(?:x-)?ogc:def:crs:EPSG:"
    r"|https?://www\.opengis\.net/def/crs/EPSG/[^/]+/"
    r"|https?://www\.opengis\.net/gml/srs/epsg\.xml#)(\d+)$",
    re.IGNORECASE,
)

# used when the CRS of the project is not available
USUAL_CRS: tuple[str, ...] = ("EPSG:3857", "EPSG:4326")

# ############################################################################
# ########## Classes ###############
# ##################################


class LayersError(Exception):
    """The reply is not the one expected. The text comes from the server, or is empty."""


@dataclass(frozen=True)
class Request:
    """Request that lists layers."""

    url: str
    kind: str


@dataclass(frozen=True)
class Layer:
    """Layer offered by a service."""

    kind: str
    # identifier for the server, number of the layer for ArcGIS
    name: str
    title: str
    abstract: str = ""
    # titles of the groups that contain it
    parents: tuple[str, ...] = ()
    # as written by the server, by code such as "EPSG:2154"
    crs: dict[str, str] = field(default_factory=dict)
    formats: tuple[str, ...] = ()
    style: str = ""
    # WMTS: matrix sets by code of CRS
    matrix_sets: dict[str, str] = field(default_factory=dict)
    # other dimensions than the time, "name=value;name=value"
    dimensions: str = ""
    # WMS: extent of the time dimensions, by parameter of QGIS
    times: dict[str, str] = field(default_factory=dict)
    # ArcGIS: URL of the service
    url: str = ""
    features: bool = False
    image: bool = False


@dataclass(frozen=True)
class Folder:
    """Folder or service of an ArcGIS server, which has to be requested."""

    title: str
    url: str


@dataclass
class Content:
    """What a reply contains."""

    layers: list[Layer] = field(default_factory=list)
    folders: list[Folder] = field(default_factory=list)
    # request for what follows, None if the list is complete
    following: Request | None = None


# ############################################################################
# ########## Functions #############
# ##################################


def first_requests(service: str, url: str, version: str = "") -> list[Request]:
    """List the requests to try, in this order, to read the layers of a service.

    :param service: type of service, one of LISTED_SERVICES
    :type service: str
    :param url: complete URL of the connection
    :type url: str
    :param version: version of the WFS chosen in the connection, empty if it is not known
    :type version: str
    """
    url = url.strip()
    if service == SERVICE_LABELS["arcgisfeatureserver"]:
        return [Request(json_url(url), ARCGIS)]
    if service == SERVICE_LABELS["wfs"]:
        landing_page = Request(url, LANDING_PAGE)
        if version == OAPIF_VERSION:
            return [landing_page]
        # QGIS does not know either, for the connections in automatic mode
        return [Request(capabilities_url(url, "WFS"), CAPABILITIES), landing_page]
    return [Request(capabilities_url(url, "WMS"), CAPABILITIES)]


def json_url(url: str) -> str:
    """Ask an ArcGIS server for JSON: it replies with a web page by default."""
    parts = urlsplit(url)
    parameters = [
        item
        for item in parts.query.split("&")
        if item and item.partition("=")[0].lower() != "f"
    ]
    return parts._replace(query="&".join([*parameters, "f=json"])).geturl()


def crs_code(text: str) -> str:
    """Shorten the name of a CRS: "urn:ogc:def:crs:EPSG::2154" is "EPSG:2154"."""
    text = text.strip()
    if match := EPSG.match(text):
        return f"EPSG:{match[1]}"
    if text.upper().endswith(("CRS84", "CRS:84")):
        return "OGC:CRS84"
    return text


def choose_crs(layer: Layer, wanted: str, project: str) -> str:
    """Choose the CRS to request.

    :param layer: layer to add
    :type layer: Layer
    :param wanted: code chosen by the user, empty to let the plugin choose
    :type wanted: str
    :param project: code of the CRS of the project, empty if it has none
    :type project: str

    :return: one of the codes of the layer, empty if it does not give any
    :rtype: str
    """
    codes = list(layer.matrix_sets or layer.crs)
    # the first CRS of a WFS is the one of its data, but the ones of a WMS have no order
    usual = () if layer.kind == WFS else USUAL_CRS
    for code in (wanted, project, *usual):
        if code in codes:
            return code
    return codes[0] if codes else ""


def choose_format(layer: Layer, wanted: str) -> str:
    """Choose the image format to request.

    :param layer: layer to add
    :type layer: Layer
    :param wanted: format chosen by the user, empty to let the plugin choose
    :type wanted: str
    """
    # PNG first: it can be transparent, and does not alter the colors
    for name in (wanted, "image/png", "image/jpeg", "image/jpg", "image/webp"):
        if name and name in layer.formats:
            return name
    return layer.formats[0] if layer.formats else ""


# -- XML ---------------------------------------------------------------------


def _tag(element: ET.Element) -> str:
    """Name of an element, without its namespace: the servers do not agree on them."""
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


def _children(element: ET.Element, *tags: str) -> Iterator[ET.Element]:
    """Direct children that have one of these names."""
    return (child for child in element if _tag(child) in tags)


def _text(element: ET.Element, *tags: str) -> str:
    """Text of the first direct child that has one of these names."""
    child = next(_children(element, *tags), None)
    return " ".join((child.text or "").split()) if child is not None else ""


def _find(element: ET.Element, *path: str) -> ET.Element | None:
    """Follow a path of names."""
    for tag in path:
        child = next(_children(element, tag), None)
        if child is None:
            return None
        element = child
    return element


def _image_formats(texts: Iterator[str]) -> tuple[str, ...]:
    """Keep the formats of images that QGIS can display, once each."""
    return tuple(
        dict.fromkeys(
            text
            for text in texts
            if text.lower().startswith("image/") and "svg" not in text.lower()
        )
    )


def _read_wms_layer(
    element: ET.Element,
    formats: tuple[str, ...],
    parents: tuple[str, ...],
    inherited_crs: dict[str, str],
    inherited_style: str,
) -> Iterator[Layer]:
    """Read a layer of a WMS, then the ones that it contains."""
    name, title = _text(element, "Name"), _text(element, "Title")
    crs = dict(inherited_crs)
    for child in _children(element, "CRS", "SRS"):
        # several ones in the same element, before WMS 1.1.1
        for text in (child.text or "").split():
            crs.setdefault(crs_code(text), text)
    style = inherited_style or next(
        (_text(child, "Name") for child in _children(element, "Style")), ""
    )
    if name:
        # "Dimension" contains the values since WMS 1.3, they were in "Extent" before
        times = {}
        for child in _children(element, "Dimension", "Extent"):
            parameter = {
                "time": "timeDimensionExtent",
                "reference_time": "referenceTimeDimensionExtent",
            }.get(child.get("name", "").lower())
            if parameter and (text := "".join((child.text or "").split())):
                times[parameter] = text
        yield Layer(
            kind=WMS,
            name=name,
            title=title or name,
            abstract=_text(element, "Abstract"),
            parents=parents,
            crs=crs,
            formats=formats,
            style=style,
            times=times,
        )
    for child in _children(element, "Layer"):
        yield from _read_wms_layer(
            child, formats, (*parents, title or name), crs, style
        )


def _read_wms(root: ET.Element) -> list[Layer]:
    """Read the capabilities of a WMS."""
    capability = _find(root, "Capability")
    if capability is None:
        raise LayersError
    get_map = _find(capability, "Request", "GetMap")
    formats: tuple[str, ...] = ()
    if get_map is not None:
        formats = _image_formats(
            (child.text or "").strip() for child in _children(get_map, "Format")
        )
    return [
        layer
        for element in _children(capability, "Layer")
        for layer in _read_wms_layer(element, formats, (), {}, "")
    ]


def _read_dimensions(element: ET.Element) -> str:
    """Choose the values of the dimensions of a WMTS layer, except the time."""
    values = []
    for dimension in _children(element, "Dimension"):
        name = _text(dimension, "Identifier")
        available = [
            (child.text or "").strip() for child in _children(dimension, "Value")
        ]
        if not name or not available:
            continue
        # QGIS itself displays the several dates of a layer, with its temporal controller
        if name.lower() == "time" and (len(available) > 1 or "/P" in available[0]):
            continue
        default = _text(dimension, "Default")
        values.append(f"{name}={default if default else available[0]}")
    return ";".join(values)


def _read_wmts(root: ET.Element) -> list[Layer]:
    """Read the capabilities of a WMTS."""
    contents = _find(root, "Contents")
    if contents is None:
        raise LayersError
    codes = {
        _text(element, "Identifier"): crs_code(_text(element, "SupportedCRS"))
        for element in _children(contents, "TileMatrixSet")
    }
    layers = []
    for element in _children(contents, "Layer"):
        matrix_sets: dict[str, str] = {}
        for link in _children(element, "TileMatrixSetLink"):
            identifier = _text(link, "TileMatrixSet")
            if code := codes.get(identifier):
                # the first one of each CRS
                matrix_sets.setdefault(code, identifier)
        styles = list(_children(element, "Style"))
        # the default style first
        styles.sort(key=lambda style: style.get("isDefault") != "true")
        name = _text(element, "Identifier")
        formats = _image_formats(
            (child.text or "").strip() for child in _children(element, "Format")
        )
        if not name or not matrix_sets or not formats:
            # vector tiles for example: QGIS can't open them as a WMTS
            continue
        layers.append(
            Layer(
                kind=WMTS,
                name=name,
                title=_text(element, "Title") or name,
                abstract=_text(element, "Abstract"),
                formats=formats,
                # name that QGIS gives to a missing style
                style=_text(styles[0], "Identifier") if styles else "default",
                matrix_sets=matrix_sets,
                dimensions=_read_dimensions(element),
            )
        )
    return layers


def _read_wfs(root: ET.Element) -> list[Layer]:
    """Read the capabilities of a WFS."""
    layers = []
    feature_types = _find(root, "FeatureTypeList")
    if feature_types is None:
        raise LayersError
    for element in _children(feature_types, "FeatureType"):
        name = _text(element, "Name")
        if not name:
            continue
        crs: dict[str, str] = {}
        # the default one first
        for tags in (("DefaultCRS", "DefaultSRS"), ("OtherCRS", "OtherSRS"), ("SRS",)):
            for child in _children(element, *tags):
                if code := crs_code(child.text or ""):
                    crs.setdefault(code, code)
        layers.append(
            Layer(
                kind=WFS,
                name=name,
                title=_text(element, "Title") or name,
                abstract=_text(element, "Abstract"),
                crs=crs,
            )
        )
    return layers


def _read_capabilities(content: bytes) -> Content:
    """Read a GetCapabilities reply."""
    try:
        root = ET.fromstring(content)
    except (ET.ParseError, LookupError, ValueError) as err:
        raise LayersError from err
    tag = _tag(root)
    if tag in ("WMS_Capabilities", "WMT_MS_Capabilities"):
        return Content(_read_wms(root))
    if tag == "WFS_Capabilities":
        return Content(_read_wfs(root))
    if tag == "Capabilities":
        return Content(_read_wmts(root))
    if "Exception" in tag:
        # explanation of the server, in one of the elements
        text = " ".join(" ".join(root.itertext()).split())
        raise LayersError(text)
    raise LayersError


# -- JSON --------------------------------------------------------------------


def _items(data: Any, key: str) -> list[dict[str, Any]]:
    """Objects of a list, without what does not have the form expected."""
    values = data.get(key) if isinstance(data, dict) else None
    if not isinstance(values, list):
        return []
    return [value for value in values if isinstance(value, dict)]


def _string(data: dict[str, Any], key: str) -> str:
    """Text or number of an object, empty if it is missing."""
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return ""
    return " ".join(str(value).split())


def _find_link(data: Any, relations: tuple[str, ...]) -> str:
    """Find a link of an OGC API, in JSON if there are several formats."""
    links = [
        link
        for relation in relations
        for link in _items(data, "links")
        if link.get("rel") == relation and _string(link, "href")
    ]
    links.sort(key=lambda link: "json" not in _string(link, "type"))
    return _string(links[0], "href") if links else ""


def _same_query(url: str, base: str) -> str:
    """Complete a link with the parameters of the connection: they may contain a key."""
    parts, query = urlsplit(url), urlsplit(base).query
    names = {item.partition("=")[0].lower() for item in parts.query.split("&")}
    missing = [
        item
        for item in query.split("&")
        if item and item.partition("=")[0].lower() not in names
    ]
    # a key must not be sent to another server
    if not missing or parts.netloc.lower() != urlsplit(base).netloc.lower():
        return url
    return parts._replace(
        query="&".join([*filter(None, [parts.query]), *missing])
    ).geturl()


def _read_landing_page(data: Any, url: str) -> Content:
    """Read the first page of an OGC API: it gives the address of the list."""
    link = _find_link(
        data,
        ("data", "http://www.opengis.net/def/rel/ogc/1.0/data", "collections"),
    )
    if not link:
        raise LayersError
    # QGIS also ignores the parameters of this link, such as "f=html"
    address = urlsplit(urljoin(url, link))._replace(query="", fragment="").geturl()
    return Content(following=Request(_same_query(address, url), COLLECTIONS))


def _read_collections(data: Any, url: str) -> Content:
    """Read a page of the list of an OGC API - Features."""
    if not isinstance(data, dict) or "collections" not in data:
        raise LayersError
    content = Content()
    for item in _items(data, "collections"):
        name = _string(item, "id")
        # some servers also have tiles or coverages, which are not features
        if name and _string(item, "itemType").lower() in ("", "feature"):
            content.layers.append(
                Layer(
                    kind=OAPIF,
                    name=name,
                    title=_string(item, "title") or name,
                    abstract=_string(item, "description"),
                )
            )
    if link := _find_link(data, ("next",)):
        content.following = Request(_same_query(urljoin(url, link), url), COLLECTIONS)
    return content


def _read_arcgis_layers(data: dict[str, Any], service: str, kind: str) -> list[Layer]:
    """Read the layers of a FeatureServer or MapServer service."""
    capabilities = {
        item.strip().lower() for item in _string(data, "capabilities").split(",")
    }
    features = "query" in capabilities
    image = kind == "MapServer" and "map" in capabilities
    # "PNG32,PNG24,PNG,JPG..."
    formats = tuple(
        item.strip()
        for item in _string(data, "supportedImageFormatTypes").split(",")
        if item.strip().lower().startswith(("png", "jpg", "jpeg", "gif", "bmp"))
    )
    layers = []
    items = _items(data, "layers")
    if image and len(items) > 1 and formats:
        # all of them in a single image, drawn by the server
        layers.append(
            Layer(
                kind=ARCGIS_LAYER,
                name="",
                # the name of the map is often "Layers"
                title=urlsplit(service).path.split("/")[-2],
                abstract=_string(data, "serviceDescription"),
                formats=formats,
                url=service,
                image=True,
            )
        )
    groups = {_string(item, "id"): item for item in items}
    for item in items + (_items(data, "tables") if features else []):
        name = _string(item, "id")
        parents: list[str] = []
        parent = groups.get(_string(item, "parentLayerId"))
        # the length is limited: nothing prevents a loop in a reply
        while parent is not None and len(parents) < 20:
            parents.insert(0, _string(parent, "name"))
            parent = groups.get(_string(parent, "parentLayerId"))
        is_table = item.get("type") == "Table" or item not in items
        # QGIS does not open the groups
        if not name or item.get("subLayerIds") or not (features or image):
            continue
        layers.append(
            Layer(
                kind=ARCGIS_LAYER,
                name=name,
                title=_string(item, "name") or name,
                abstract=_string(item, "description"),
                parents=tuple(parents),
                formats=formats,
                url=service,
                features=features,
                image=image and not is_table,
            )
        )
    return layers


def _read_arcgis(data: Any, url: str) -> Content:
    """Read a folder, a service or a layer of an ArcGIS server."""
    if not isinstance(data, dict):
        raise LayersError
    if isinstance(data.get("error"), dict):
        raise LayersError(_string(data["error"], "message"))
    parts = urlsplit(url)
    path = parts.path.rstrip("/")

    def address(new_path: str) -> str:
        """URL of another page of the server, with the same parameters."""
        return parts._replace(path=new_path).geturl()

    content = Content()
    if match := ARCGIS_SERVICE.match(path):
        kind = next(
            item for item in ARCGIS_TYPES if item.lower() == match["type"].lower()
        )
        # without "f=json", which QGIS adds itself
        kept = [
            item for item in parts.query.split("&") if item and item.lower() != "f=json"
        ]
        service = parts._replace(path=match["service"], query="&".join(kept)).geturl()
        if kind == "ImageServer":
            content.layers.append(
                Layer(
                    kind=ARCGIS_IMAGE_SERVICE,
                    name="",
                    title=_string(data, "name") or match["service"].split("/")[-2],
                    abstract=_string(data, "description"),
                    url=service,
                    image=True,
                )
            )
        elif match["id"] is not None:
            # the connection is a single layer: its parent service is not known
            layers = _read_arcgis_layers(
                {
                    "layers": [data],
                    # "Map,Query,Data"
                    "capabilities": _string(data, "capabilities"),
                    "supportedImageFormatTypes": "PNG32",
                },
                service,
                kind,
            )
            content.layers = [layer for layer in layers if layer.name == match["id"]]
        else:
            content.layers = _read_arcgis_layers(data, service, kind)
        return content

    if not isinstance(data.get("services"), list) and "folders" not in data:
        raise LayersError
    # the names of the services contain their folder: "Transport/Roads"
    match = ARCGIS_ROOT.match(path)
    root = match[1] if match else path
    for name in data.get("folders") or []:
        if isinstance(name, str) and name:
            content.folders.append(Folder(name, address(f"{root}/{name}")))
    for item in _items(data, "services"):
        name, kind = _string(item, "name"), _string(item, "type")
        if name and kind in ARCGIS_TYPES:
            title = f"{name.split('/')[-1]} ({kind})"
            content.folders.append(Folder(title, address(f"{root}/{name}/{kind}")))
    return content


# -- Reply -------------------------------------------------------------------


def read_content(request: Request, content: bytes) -> Content:
    """Read the reply to a request.

    :param request: request sent
    :type request: Request
    :param content: complete reply
    :type content: bytes

    :raises LayersError: if it is not the reply expected
    """
    if request.kind == CAPABILITIES:
        return _read_capabilities(content)
    try:
        # the byte order mark is not allowed in JSON, but some servers write it
        data = json.loads(content.decode("utf-8-sig"))
    except (ValueError, RecursionError) as err:
        raise LayersError from err
    if request.kind == LANDING_PAGE:
        return _read_landing_page(data, request.url)
    if request.kind == COLLECTIONS:
        return _read_collections(data, request.url)
    return _read_arcgis(data, request.url)
