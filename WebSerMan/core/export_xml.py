#! python3  # noqa: E265

"""Export of the catalog to the XML files that QGIS can import.

QGIS has one format per type of service, hence one file per type. They are the files of
the buttons "Save" and "Load" of the data source manager, see
src/gui/qgsmanageconnectionsdialog.cpp in the sources of QGIS, and
python/plugins/MetaSearch/dialogs/manageconnectionsdialog.py for the catalogs.
"""

# standard
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

# project
from WebSerMan.core.catalog import CatalogEntry
from WebSerMan.core.connections import find_source
from WebSerMan.core.profile_scanner import SERVICE_LABELS
from WebSerMan.core.secrets import is_secret_name, remove_secrets

# ############################################################################
# ########## Globals ###############
# ##################################

HEADER_PREFIX: str = "http-header"
# header names that can be written as XML attributes
HEADER_NAME: re.Pattern = re.compile(r"^[A-Za-z0-9_][\w.\-]*$", re.ASCII)
# characters forbidden in XML 1.0
FORBIDDEN: re.Pattern = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")

# The settings may contain the name of the value, instead of its number as in the XML
DPI_MODES: dict[str, str] = {
    "off": "0",
    "qgis": "1",
    "umn": "2",
    "geoserver": "4",
    "all": "7",
}


@dataclass(frozen=True)
class XmlFormat:
    """Format of the file of a type of service."""

    root: str  # name of the root element
    element: str  # name of the element of a connection
    # attribute, option in the settings and default value
    attributes: tuple[tuple[str, str, str], ...] = ()
    version: str = "1.0"
    # attributes that are booleans, with the text that means "true" when QGIS reads them
    booleans: dict[str, str] = field(default_factory=dict)
    # False if QGIS does not read them in this format
    credentials: bool = True
    headers: bool = True
    # True if QGIS reads the user name and the password, but loses them: it saves those of
    # WMS and WCS in "ows/items/WMS" instead of "ows/items/wms", and then does not find
    # them, except on the systems that ignore the case of the settings (QGIS 3.44 to 4.4)
    credentials_lost: bool = False


# Formats by code of SERVICE_LABELS. The code is also the name of the file. The default
# values matter: QGIS replaces a missing number by 0, and not by its own default value.
XML_FORMATS: dict[str, XmlFormat] = {
    "wms": XmlFormat(
        "qgsWMSConnections",
        "wms",
        (
            ("ignoreGetMapURI", "ignore-get-map-uri", ""),
            ("ignoreGetFeatureInfoURI", "ignore-get-feature-info-uri", ""),
            ("ignoreAxisOrientation", "ignore-axis-orientation", ""),
            ("invertAxisOrientation", "invert-axis-orientation", ""),
            ("smoothPixmapTransform", "smooth-pixmap-transform", ""),
            ("dpiMode", "dpi-mode", "7"),
            (
                "disableDecompressedSafetyCheckThreshold",
                "disable-decompressed-safety-check-threshold",
                "",
            ),
        ),
        credentials_lost=True,
        booleans={
            "ignoreGetMapURI": "true",
            "ignoreGetFeatureInfoURI": "true",
            "ignoreAxisOrientation": "true",
            "invertAxisOrientation": "true",
            "smoothPixmapTransform": "true",
            "disableDecompressedSafetyCheckThreshold": "true",
        },
    ),
    "wfs": XmlFormat(
        "qgsWFSConnections",
        "wfs",
        (
            ("version", "version", "auto"),
            ("maxnumfeatures", "max-num-features", ""),
            ("pagesize", "page-size", ""),
            ("pagingenabled", "paging-enabled", "default"),
            ("ignoreAxisOrientation", "ignore-axis-orientation", ""),
            ("invertAxisOrientation", "invert-axis-orientation", ""),
            ("httpMethod", "http-method", "get"),
            ("featureMode", "feature-mode", "default"),
            (
                "disableDecompressedSafetyCheckThreshold",
                "disable-decompressed-safety-check-threshold",
                "",
            ),
        ),
        version="1.1",
        # not the same text as WMS: QGIS converts the first two to numbers
        booleans={
            "ignoreAxisOrientation": "1",
            "invertAxisOrientation": "1",
            "disableDecompressedSafetyCheckThreshold": "true",
        },
        headers=False,
    ),
    "wcs": XmlFormat("qgsWCSConnections", "wcs", credentials_lost=True),
    "sensorthings": XmlFormat("qgsSensorThingsConnections", "sensorthings"),
    "xyz": XmlFormat(
        "qgsXYZTilesConnections",
        "xyztiles",
        (
            ("zmin", "zmin", "-1"),
            ("zmax", "zmax", "-1"),
            ("tilePixelRatio", "tile-pixel-ratio", "0"),
        ),
    ),
    "vector-tile": XmlFormat(
        "qgsVectorTileConnections",
        "vectortile",
        (
            ("zmin", "zmin", "-1"),
            ("zmax", "zmax", "-1"),
            ("serviceType", "service-type", ""),
            ("styleUrl", "styleUrl", ""),
        ),
    ),
    # QGIS 4 writes another root element, but QGIS 3 only reads this one
    "arcgisfeatureserver": XmlFormat(
        "qgsARCGISFEATURESERVERConnections", "arcgisfeatureserver"
    ),
    "stac": XmlFormat("qgsStacConnections", "stac"),
    "tiled-scene": XmlFormat(
        "qgsTiledSceneConnections", "tiledscene", (("provider", "provider", ""),)
    ),
}
# Catalogs, read by the MetaSearch core plugin. Their label is their type.
METASEARCH: str = "metasearch"
METASEARCH_FORMAT: XmlFormat = XmlFormat(
    "qgsCSWConnections", "csw", credentials=False, headers=False
)

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass
class XmlExport:
    """Files to write, and what they do not contain."""

    # content by file name
    files: dict[str, str] = field(default_factory=dict)
    # names of the connections
    without_secrets: list[str] = field(default_factory=list)
    without_authentication: list[str] = field(default_factory=list)


# ############################################################################
# ########## Functions #############
# ##################################


def _attributes(xml_format: XmlFormat, options: dict[str, Any]) -> dict[str, str]:
    """Convert the options of a connection that depend on the type of service."""
    result: dict[str, str] = {}
    for attribute, option, default in xml_format.attributes:
        value = options.get(option)
        text = default if value in (None, "") else str(value)
        if attribute in xml_format.booleans:
            true = xml_format.booleans[attribute]
            false = "0" if true == "1" else "false"
            text = true if text.lower() in ("true", "1") else false
        elif attribute == "dpiMode":
            text = DPI_MODES.get(text.lower(), text)
        elif attribute == "httpMethod":
            text = "post" if text.lower() in ("post", "1") else "get"
        result[attribute] = text
    return result


def _add_connection(
    root: ET.Element,
    xml_format: XmlFormat,
    name: str,
    options: dict[str, Any],
    keep_secrets: bool,
) -> bool:
    """Add a connection to a file.

    :param root: root element of the file
    :param xml_format: format of the file
    :param name: name of the connection, unique in the file
    :param options: see read_options()
    :param keep_secrets: write the passwords and the keys

    :return: False if passwords, keys or headers have to be typed after the import
    :rtype: bool
    """
    complete = True
    url = options["url"]
    attributes = {"name": name, "url": url} | _attributes(xml_format, options)
    username = str(options.get("username") or "")
    password = str(options.get("password") or "")
    if xml_format.credentials:
        attributes |= {"username": username, "password": password}
    if (username or password) and (
        xml_format.credentials_lost or not xml_format.credentials
    ):
        complete = False

    headers = options.get(HEADER_PREFIX)
    for header, value in (headers if isinstance(headers, dict) else {}).items():
        if not value:
            continue
        if not xml_format.headers or not HEADER_NAME.match(header):
            complete = False
            continue
        # a header is often a key, whatever its name: only this one is known
        if header.lower() != "referer" and not keep_secrets:
            complete = False
            continue
        attributes[f"{HEADER_PREFIX}:{header}"] = str(value)
        if header == "referer":
            attributes[header] = str(value)
        root.set(f"xmlns:{HEADER_PREFIX}", f"https://qgis.org/{HEADER_PREFIX}")

    if not keep_secrets:
        for attribute, value in attributes.items():
            if attribute == "name":
                continue
            cleaned = "" if is_secret_name(attribute) else remove_secrets(value)
            if cleaned != value:
                attributes[attribute] = cleaned
                complete = False
    ET.SubElement(
        root,
        xml_format.element,
        {key: FORBIDDEN.sub("", value) for key, value in attributes.items()},
    )
    return complete


def to_qgis_xml(entries: Iterable[CatalogEntry], keep_secrets: bool) -> XmlExport:
    """Export services to the XML formats of QGIS.

    :param entries: services of the catalog
    :type entries: Iterable[CatalogEntry]
    :param keep_secrets: write the passwords and the keys. Otherwise they are removed, \
    and not replaced by "***", which QGIS would import.
    :type keep_secrets: bool

    :return: content of the files, and connections to complete after the import
    :rtype: XmlExport
    """
    result = XmlExport()
    codes = {label: code for code, label in SERVICE_LABELS.items()}
    roots: dict[str, ET.Element] = {}
    names: dict[str, set[str]] = {}
    for entry in entries:
        code = codes.get(entry.service, METASEARCH)
        xml_format = XML_FORMATS.get(code, METASEARCH_FORMAT)
        if code not in roots:
            roots[code] = ET.Element(xml_format.root, version=xml_format.version)
            names[code] = set()

        # the connection may have been deleted since the scan: its URL is still known
        source = find_source(entry)
        name, options = entry.names[0], {"url": entry.url}
        if source is not None:
            name, options = source[0].name, source[1]
        # QGIS would only import one of two connections with the same name
        number, base = 1, name
        while name.casefold() in names[code]:
            number += 1
            name = f"{base} ({number})"
        names[code].add(name.casefold())

        if not _add_connection(roots[code], xml_format, name, options, keep_secrets):
            result.without_secrets.append(name)
        if code == METASEARCH:
            # MetaSearch writes the first one and reads the second one
            roots[code][-1].set("type", entry.service)
            roots[code][-1].set("catalog-type", entry.service)
        # in an encrypted database of the profile: useless elsewhere
        if options.get("authcfg"):
            result.without_authentication.append(name)

    for code, root in roots.items():
        ET.indent(root)
        content = ET.tostring(root, encoding="unicode")
        result.files[f"{code}.xml"] = f"<!DOCTYPE connections>\n{content}\n"
    return result
