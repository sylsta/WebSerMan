#! python3  # noqa: E265

"""Data source of the layers of a service, written as the QGIS browser does.

See QgsWMSItemBase::createUri(), QgsWMTSLayerItem::createUri(), QgsWfsLayerItem,
QgsArcGisMapServiceLayerItem and the constructors of QgsOwsConnection and QgsWfsConnection
in the sources of QGIS.
"""

# standard
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

# PyQGIS
from qgis.core import (
    QgsApplication,
    QgsDataSourceUri,
    QgsHttpHeaders,
    QgsProviderRegistry,
)

# project
from WebSerMan.core import service_layers
from WebSerMan.core.secrets import mask_secrets
from WebSerMan.core.service_layers import OAPIF_VERSION, Layer

# ############################################################################
# ########## Globals ###############
# ##################################

# Options of the connections, under the names of the profiles, and parameters of the layers.
FLAGS: dict[str, str] = {
    "ignore-axis-orientation": "IgnoreAxisOrientation",
    "invert-axis-orientation": "InvertAxisOrientation",
    "disable-decompressed-safety-check-threshold": (
        "disableDecompressedSafetyCheckThreshold"
    ),
}
WMS_FLAGS: dict[str, str] = FLAGS | {
    "ignore-get-map-uri": "IgnoreGetMapUrl",
    "ignore-get-feature-info-uri": "IgnoreGetFeatureInfoUrl",
    "smooth-pixmap-transform": "SmoothPixmapTransform",
    "reported-layer-extents": "IgnoreReportedLayerExtents",
}
WMS_NUMBERS: dict[str, str] = {
    "dpi-mode": "dpiMode",
    "tile-pixel-ratio": "tilePixelRatio",
    "feature-count": "featureCount",
}
WFS_VALUES: dict[str, str] = {
    "max-num-features": "maxNumFeatures",
    "page-size": "pageSize",
    "paging-enabled": "pagingEnabled",
    "prefer-coordinates-for-wfs-T11": "preferCoordinatesForWfsT11",
    "force-initial-get-feature": "forceInitialGetFeature",
    "feature-mode": "featureMode",
}

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class LayerSource:
    """Layer to add to the project."""

    # "raster" or "vector"
    layer_type: str
    provider: str
    uri: str
    name: str


@dataclass(frozen=True)
class LayerChoices:
    """What the user chose for the layers. Empty: the plugin chooses."""

    crs: str = ""
    image_format: str = ""
    # features limited to the extent displayed by the map
    in_extent: bool = True
    # ArcGIS layers available in both forms
    as_image: bool = False


# ############################################################################
# ########## Functions #############
# ##################################


def usable_authentication(options: dict[str, Any]) -> str:
    """Authentication of a connection, empty if the active profile does not have it."""
    authentication = options.get("authcfg") or ""
    # the ones of the other profiles are in their own encrypted database
    if authentication in QgsApplication.authManager().configIds():
        return authentication
    return ""


def http_headers(options: dict[str, Any]) -> dict[str, Any]:
    """HTTP headers of a connection."""
    headers = options.get("http-header")
    return headers if isinstance(headers, dict) else {}


def has_secrets(options: dict[str, Any]) -> bool:
    """Tell if a project would contain a password or a key with this connection.

    The authentications of QGIS are not concerned: the project only has their identifier.
    """
    headers = {name for name, value in http_headers(options).items() if value}
    return bool(
        mask_secrets(options["url"]) != options["url"]
        or options.get("password")
        # any other header may be a key
        or {name.lower() for name in headers} - {"referer", "user-agent"}
    )


def _is_true(value: Any) -> bool:
    """Read a flag: the settings files only contain texts."""
    return str(value).lower() in ("true", "1")


def _connection_uri(options: dict[str, Any], url: str) -> QgsDataSourceUri:
    """Prepare a data source with what is common to all the services."""
    uri = QgsDataSourceUri()
    uri.setParam("url", url)
    if authentication := usable_authentication(options):
        uri.setAuthConfigId(authentication)
    if options.get("username"):
        uri.setUsername(str(options["username"]))
        uri.setPassword(str(options.get("password") or ""))
    if headers := http_headers(options):
        uri.setHttpHeaders(QgsHttpHeaders(headers))
    return uri


def _set_flags(
    uri: QgsDataSourceUri, options: dict[str, Any], flags: dict[str, str]
) -> None:
    """Copy the boolean options of a connection."""
    for option, parameter in flags.items():
        if _is_true(options.get(option)):
            uri.setParam(parameter, "1")


def _wms_uri(
    layer: Layer, options: dict[str, Any], choices: LayerChoices, project_crs: str
) -> str:
    """Data source of a WMS or WMTS layer."""
    uri = _connection_uri(options, options["url"])
    _set_flags(uri, options, WMS_FLAGS)
    for option, parameter in WMS_NUMBERS.items():
        value = str(options.get(option) or "")
        if value.isdigit() and value != "0":
            uri.setParam(parameter, value)
    if not uri.hasParam("featureCount"):
        uri.setParam("featureCount", "10")
    wanted = choices.image_format or str(options.get("default-image-format") or "")
    uri.setParam("format", service_layers.choose_format(layer, wanted))
    uri.setParam("layers", layer.name)
    uri.setParam("styles", layer.style)
    crs = service_layers.choose_crs(layer, choices.crs, project_crs)
    if layer.kind == service_layers.WMTS:
        uri.setParam("crs", crs)
        uri.setParam("tileMatrixSet", layer.matrix_sets[crs])
        if layer.dimensions:
            uri.setParam("tileDimensions", layer.dimensions)
    else:
        # as the server writes it
        uri.setParam("crs", layer.crs.get(crs, crs))
        if layer.times:
            uri.setParam("type", "wmst")
            for parameter, value in layer.times.items():
                uri.setParam(parameter, value)
            uri.setParam("temporalSource", "provider")
            uri.setParam("allowTemporalUpdates", "true")
    return bytes(uri.encodedUri()).decode()


def _wfs_uri(
    layer: Layer, options: dict[str, Any], choices: LayerChoices, project_crs: str
) -> str:
    """Data source of a WFS or OGC API - Features layer."""
    uri = _connection_uri(options, options["url"])
    _set_flags(uri, options, FLAGS)
    for option, parameter in WFS_VALUES.items():
        value = str(options.get(option) or "")
        if value and value != "default":
            uri.setParam(parameter, value)
    if str(options.get("http-method") or "").lower() in ("post", "1"):
        uri.setParam("httpMethod", "post")
    uri.setParam("typename", layer.name)
    if layer.kind == service_layers.WFS:
        version = str(options.get("version") or "auto")
        uri.setParam("version", "auto" if version == OAPIF_VERSION else version)
        if crs := service_layers.choose_crs(layer, choices.crs, project_crs):
            uri.setParam("srsname", crs)
        if options.get("default-feature-format"):
            uri.setParam("outputformat", str(options["default-feature-format"]))
    if choices.in_extent:
        uri.setParam("restrictToRequestBBOX", "1")
    return uri.uri(False)


def _arcgis_source(
    layer: Layer, options: dict[str, Any], choices: LayerChoices
) -> tuple[str, str, str]:
    """Type, provider and data source of an ArcGIS layer."""
    if layer.features and not (layer.image and choices.as_image):
        # the URL may end with parameters, such as a key
        parts = urlsplit(layer.url)
        url = parts._replace(path=f"{parts.path}/{layer.name}").geturl()
        uri = _connection_uri(options, url)
        found = ("vector", "arcgisfeatureserver")
    elif (
        layer.kind == service_layers.ARCGIS_IMAGE_SERVICE
        # this provider is recent
        and "arcgisimageserver" in QgsProviderRegistry.instance().providerList()
    ):
        uri = _connection_uri(options, layer.url)
        found = ("raster", "arcgisimageserver")
    else:
        uri = _connection_uri(options, layer.url)
        uri.setParam("format", service_layers.choose_format(layer, ""))
        # empty for all the layers of the service
        uri.setParam("layer", layer.name)
        found = ("raster", "arcgismapserver")
    if options.get("urlprefix"):
        uri.setParam("urlprefix", str(options["urlprefix"]))
    return *found, uri.uri(False)


def layer_source(
    layer: Layer, options: dict[str, Any], choices: LayerChoices, project_crs: str
) -> LayerSource:
    """Prepare the opening of a layer.

    :param layer: layer of the service
    :type layer: Layer
    :param options: options of the connection, see find_source()
    :type options: dict[str, Any]
    :param choices: what the user chose
    :type choices: LayerChoices
    :param project_crs: code of the CRS of the project, empty if it has none
    :type project_crs: str
    """
    if layer.kind in (service_layers.WMS, service_layers.WMTS):
        uri = _wms_uri(layer, options, choices, project_crs)
        return LayerSource("raster", "wms", uri, layer.title)
    if layer.kind in (service_layers.WFS, service_layers.OAPIF):
        provider = "WFS" if layer.kind == service_layers.WFS else "OAPIF"
        uri = _wfs_uri(layer, options, choices, project_crs)
        return LayerSource("vector", provider, uri, layer.title)
    return LayerSource(*_arcgis_source(layer, options, choices), layer.title)
