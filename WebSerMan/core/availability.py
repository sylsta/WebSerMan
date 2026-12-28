#! python3  # noqa: E265

"""Rules of the availability test: what to request from a service, and what its reply means.

This module sends nothing: see gui/service_tester.py.
"""

# standard
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

# ############################################################################
# ########## Globals ###############
# ##################################

# -- States of a service
AVAILABLE: str = "available"
# the server replied, but asks for a user name, a password or a key
AUTHENTICATION: str = "authentication"
# the server replied, but does not have the tile requested: this may be normal
NO_TILE: str = "no_tile"
# the server replied something else than the service expected, such as a web page
UNEXPECTED: str = "unexpected"
# error reported by the server (HTTP code) or by the service (no code)
ERROR: str = "error"
# -- without any reply
SERVER_NOT_FOUND: str = "server_not_found"
REFUSED: str = "refused"
CERTIFICATE: str = "certificate"
TIMEOUT: str = "timeout"
NETWORK_ERROR: str = "network_error"
# local file, or protocol other than HTTP
NOT_TESTABLE: str = "not_testable"

# -- Content expected in a reply
CAPABILITIES: str = "capabilities"
JSON: str = "json"
TILE: str = "tile"

# "SERVICE" parameter of the OGC services described by a GetCapabilities request. WMTS
# connections are WMS ones for QGIS, and have their own parameter in the URL.
OGC_SERVICES: dict[str, str] = {
    "WMS/WMTS": "WMS",
    "WFS/OGC API Features": "WFS",
    "WCS": "WCS",
    "OGC CSW": "CSW",
}
TILE_SERVICES: tuple[str, ...] = ("XYZ", "Vector tiles")
# Tile requested: x=1, y=0 at zoom level 1, where "-y" is the row counted from the south
# and "q" the quadkey. It does not exist if the service only covers a region.
TILE_VALUES: dict[str, str] = {"z": "1", "x": "1", "y": "0", "-y": "1", "q": "1"}
# the braces may be percent-encoded
TILE_PATTERN: re.Pattern = re.compile(
    r"(?:\{|%7B)(z|x|y|-y|q)(?:\}|%7D)", re.IGNORECASE
)

# HTTP codes: unauthorized, forbidden, proxy authentication, then the two codes that
# ArcGIS writes in the content of a successful reply (invalid token, token required)
AUTHENTICATION_CODES: tuple[int, ...] = (401, 403, 407, 498, 499)
# error of ArcGIS REST: {"error":{"code":499,"message":...
ARCGIS_ERROR: re.Pattern = re.compile(
    rb'^\s*\{\s*"error"\s*:\s*\{\s*"code"\s*:\s*(\d+)'
)

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class Check:
    """Request that tests a service."""

    url: str
    expected: str  # content expected: CAPABILITIES, JSON or TILE


@dataclass(frozen=True)
class Availability:
    """Result of the test of a service."""

    state: str
    code: int | None = None  # HTTP code, or the one of ArcGIS


# ############################################################################
# ########## Functions #############
# ##################################


def capabilities_url(url: str, service: str) -> str:
    """Complete a URL into a GetCapabilities request.

    :param url: URL of the connection, which may already contain a part of the request
    :type url: str
    :param service: value of "SERVICE", if the URL has none
    :type service: str

    :return: URL to request. The other parameters, such as "map" or a key, are kept as is.
    :rtype: str
    """
    parts = urlsplit(url)
    if parts.path.lower().endswith(".xml"):
        # capabilities saved in a file, usual for the WMTS
        return url
    parameters = [
        parameter
        for parameter in parts.query.split("&")
        if parameter and parameter.partition("=")[0].lower() != "request"
    ]
    if not any(item.partition("=")[0].lower() == "service" for item in parameters):
        parameters.append(f"SERVICE={service}")
    parameters.append("REQUEST=GetCapabilities")
    return parts._replace(query="&".join(parameters), fragment="").geturl()


def list_checks(service: str, url: str) -> list[Check]:
    """List the requests that test a service: the next one is used if one fails.

    :param service: type of the service
    :type service: str
    :param url: complete URL of the service
    :type url: str

    :return: requests, none if the service can't be tested
    :rtype: list[Check]
    """
    url = url.strip()
    try:
        parts = urlsplit(url)
    except ValueError:
        return []
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return []

    if service in TILE_SERVICES:
        return [
            Check(
                TILE_PATTERN.sub(lambda match: TILE_VALUES[match[1].lower()], url), TILE
            )
        ]

    for label, ogc_service in OGC_SERVICES.items():
        # startswith: the type of a CSW contains its version
        if service.startswith(label):
            checks = [Check(capabilities_url(url, ogc_service), CAPABILITIES)]
            if ogc_service == "WFS":
                # same connections in QGIS, but OGC API - Features has no GetCapabilities
                checks.append(Check(url, JSON))
            return checks

    if service == "ArcGIS REST" or "/sceneserver" in parts.path.lower():
        # otherwise ArcGIS replies with a web page
        parameters = [
            item
            for item in parts.query.split("&")
            if item and item.partition("=")[0].lower() != "f"
        ]
        url = parts._replace(query="&".join([*parameters, "f=json"])).geturl()
    return [Check(url, JSON)]


def read_reply(expected: str, code: int, content: bytes) -> Availability:
    """Interpret the reply of a server.

    :param expected: content expected: CAPABILITIES, JSON or TILE
    :type expected: str
    :param code: HTTP code
    :type code: int
    :param content: beginning of the reply
    :type content: bytes

    :return: state of the service
    :rtype: Availability
    """
    if code in AUTHENTICATION_CODES:
        return Availability(AUTHENTICATION, code)
    if expected == TILE and code == 404:
        return Availability(NO_TILE, code)
    if not 200 <= code < 300:
        return Availability(ERROR, code)

    if expected == CAPABILITIES:
        if b"Capabilities" in content:
            return Availability(AVAILABLE, code)
        # ServiceExceptionReport or ExceptionReport, often sent with the code 200
        if b"ExceptionReport" in content:
            return Availability(ERROR)
        return Availability(UNEXPECTED, code)

    if expected == JSON:
        if match := ARCGIS_ERROR.match(content):
            error = int(match[1])
            state = AUTHENTICATION if error in AUTHENTICATION_CODES else ERROR
            return Availability(state, error)
        # the first bytes may be a byte order mark
        if not content.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
            return Availability(UNEXPECTED, code)
    return Availability(AVAILABLE, code)
