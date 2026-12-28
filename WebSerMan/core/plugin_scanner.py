#! python3  # noqa: E265

"""Search for web services in the files of the plugins installed in the QGIS profiles.

The plugins are never imported nor run: their files are only read as text. The Python
files are parsed into a syntax tree, which does not run them either.

The result is a guess: a URL is a service if it looks like one, see identify(). A URL that
the code completes when it runs is only listed as "to check".
"""

# standard
import ast
import configparser
import html
import json
import os
import re
import warnings
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

# project
from WebSerMan.__about__ import DIR_PLUGIN_ROOT
from WebSerMan.core.catalog import PluginSource
from WebSerMan.core.profile_scanner import (
    SERVICE_LABELS,
    SETTINGS_FOLDERS,
    ScannedProfile,
    open_settings,
)

# ############################################################################
# ########## Globals ###############
# ##################################

# -- Files -------------------------------------------------------------------

EXTENSIONS: frozenset[str] = frozenset(
    (".cfg", ".conf", ".csv", ".ini", ".js", ".json", ".py", ".qgs", ".qlr", ".toml")
    + (".txt", ".xml", ".yaml", ".yml")
)
MARKUP: frozenset[str] = frozenset((".qgs", ".qlr", ".xml"))
# documentation, tests and tools of the developers: many URLs, few services used
IGNORED_FOLDERS: frozenset[str] = frozenset(
    ("__pycache__", "doc", "docs", "example", "examples", "help", "i18n")
    + ("node_modules", "test", "testing", "tests")
)
# metadata.txt only has links to the site of the plugin, and the others are generated
IGNORED_FILES: re.Pattern = re.compile(
    r"^(metadata\.txt|changelog.*|licen[cs]e.*|requirements.*|resources.*\.py|.*_rc\.py"
    r"|package(-lock)?\.json)$",
    re.IGNORECASE,
)
MAX_SIZE: int = 5_000_000  # bytes: the larger files are data

# -- URLs in a text ----------------------------------------------------------

# the "://" is percent-encoded when the URL is a parameter, in the sources of the layers
URL: re.Pattern = re.compile(
    r"https?(?:://|(?::|%3A)(?://|%2F%2F))[^\s\"'<>`\\^|]+", re.IGNORECASE
)
# parameters that follow the URL in the source of a layer: "url=https://...&type=xyz"
LAYER_PARAMETER: re.Pattern = re.compile(
    r"&(?:type=xyz|crs=|layers=|styles=|format=|zmax=|zmin=|dpiMode=)"
)
# text that replaces the values unknown without running the code
UNKNOWN: str = "{}"

# -- Services ----------------------------------------------------------------

PLACEHOLDER: re.Pattern = re.compile(r"\$?\{[^{}]*\}|%[sd]|%\(\w+\)[sd]")
# the ones that QGIS replaces in the URL of tiles
TILE_PLACEHOLDERS: frozenset[str] = frozenset(
    ("{x}", "{y}", "{-y}", "{z}", "{q}", "{usage}")
)
# sites that talk about the services, or use their name as an identifier
IGNORED_SERVERS: re.Pattern = re.compile(
    r"(^|\.)(opengis\.net|w3\.org|github\.com|stackoverflow\.com|stackexchange\.com"
    r"|wikipedia\.org|readthedocs\.(io|org)|geoserver\.org|mapserver\.org|osgeo\.org"
    r"|qgis\.org)$"
)
LOCAL_SERVER: re.Pattern = re.compile(
    r"^(localhost|127\..*|10\..*|192\.168\..*|0\.0\.0\.0|(.*\.)?example(\.\w+)?)$"
)
PAGE: re.Pattern = re.compile(
    r"\.(html?|pdf|png|jpe?g|gif|svg|zip|md|rst|css|js|xsd|txt)$"
)
OGC_CODES: dict[str, str] = {
    "wms": SERVICE_LABELS["wms"],
    "wmts": SERVICE_LABELS["wms"],
    "wfs": SERVICE_LABELS["wfs"],
    "wcs": SERVICE_LABELS["wcs"],
    "csw": "OGC CSW 2.0.2",
}
# ".../wms", ".../WMSServer", ".../WMTSCapabilities.xml"
OGC_FOLDER: re.Pattern = re.compile(
    r"^(wms|wmts|wfs|wcs|csw)(server|capabilities\.xml)?$"
)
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
ARCGIS: re.Pattern = re.compile(
    r"^(?P<url>.*/rest/services(?:/.*?/(?:Map|Feature|Image)Server)?)(?=/|$)",
    re.IGNORECASE,
)

# keys that contain the name of a service, beside its URL
NAME_KEYS: tuple[str, ...] = ("name", "title", "label", "alias", "nom", "titre")
# key of a URL that does not name it
GENERIC_KEY: re.Pattern = re.compile(
    r"ur[il]|href|link|endpoint|server|host|source|base|service|address|^\W*$",
    re.IGNORECASE,
)

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class FoundService:
    """Service found in the files of a plugin."""

    service: str  # type, such as "WMS/WMTS"
    name: str  # empty if the file does not name it
    url: str
    certain: bool  # False if it has to be checked by the user
    file: str  # relative to the folder of the plugin
    line: int  # 0 if unknown


@dataclass
class PluginScan:
    """Result of the search in the plugins."""

    sources: list[PluginSource] = field(default_factory=list)
    plugin_count: int = 0
    # files and folders that could not be read
    unread: list[str] = field(default_factory=list)


# State of the files of a plugin and what they contain, by folder, until QGIS is closed:
# a plugin that did not change is not read again.
Fingerprint = tuple[tuple[str, int, int], ...]
_cache: dict[Path, tuple[Fingerprint, list[FoundService]]] = {}

# ############################################################################
# ########## Functions #############
# ##################################


# -- Identification ----------------------------------------------------------


def _identify_ogc(url: str, parts: Any) -> tuple[str, str, bool] | None:
    """Recognize a service of the OGC, see identify()."""
    parameters = [item for item in parts.query.split("&") if item]
    values = {
        key.lower(): value.lower()
        for key, _, value in (item.partition("=") for item in parameters)
    }
    folders = [folder for folder in parts.path.lower().split("/") if folder]
    certain = True
    code = values.get("service")
    if code is None:
        codes = [match[1] for match in map(OGC_FOLDER.match, folders) if match]
        code = codes[-1] if codes else None
        if code is None and folders and re.match(r"ows$|mapserv", folders[-1]):
            # several types of services at the same address
            code, certain = "wms", False
    if code not in OGC_CODES:
        return None

    kept = [
        item
        for item in parameters
        if item.partition("=")[0].lower() not in REQUEST_PARAMETERS
    ]
    # "https://a.org/wms?key=": the code adds the value
    if any(item.endswith("=") for item in kept):
        certain = False
    if code == "wmts" and not folders[-1:] == ["wmtscapabilities.xml"]:
        # without them, QGIS asks for the WMS of the same address
        kept += ["SERVICE=WMTS", "REQUEST=GetCapabilities"]
    return OGC_CODES[code], parts._replace(query="&".join(kept)).geturl(), certain


def identify(url: str) -> tuple[str, str, bool] | None:
    """Tell if a URL looks like a web service, without any request.

    :param url: URL found in a file
    :type url: str

    :return: type of service, URL of the connection, and False if it has to be checked. \\
    None if it does not look like a service.
    :rtype: tuple[str, str, bool] | None
    """
    try:
        parts = urlsplit(url)._replace(fragment="")
        server = (parts.hostname or "").lower()
    except ValueError:
        return None
    known = PLACEHOLDER.sub("", server).strip(".-")
    if not known or IGNORED_SERVERS.search(server):
        return None
    lower_url = parts.geturl().lower()
    path = parts.path.lower().rstrip("/")
    placeholders = set(PLACEHOLDER.findall(lower_url))

    if "{q}" in placeholders or (
        {"{x}", "{z}"} <= placeholders and placeholders & {"{y}", "{-y}"}
    ):
        vector = re.search(r"\.(pbf|mvt)$", path) is not None
        code = "vector-tile" if vector else "xyz"
        found = SERVICE_LABELS[code], parts.geturl(), True
    elif PAGE.search(path):
        return None
    elif ogc := _identify_ogc(url, parts):
        found = ogc
    elif match := ARCGIS.match(parts.path):
        arcgis_url = parts._replace(path=match["url"], query="").geturl()
        if not re.search(r"server$", match["url"], re.IGNORECASE):
            # folder of a server
            arcgis_url = parts._replace(query="").geturl()
        found = SERVICE_LABELS["arcgisfeatureserver"], arcgis_url, True
    elif path.endswith("/tileset.json"):
        found = SERVICE_LABELS["tiled-scene"], parts.geturl(), True
    elif re.search(r"/stac(/v\d+(\.\d+)*)?$|stac.*/catalog\.json$", path):
        found = SERVICE_LABELS["stac"], parts.geturl(), True
    elif re.search(r"/v1\.[01]$", path) and re.search(r"sensorthings|frost", lower_url):
        found = SERVICE_LABELS["sensorthings"], parts.geturl(), True
    else:
        return None

    service, clean_url, certain = found
    remaining = {item.lower() for item in PLACEHOLDER.findall(clean_url)}
    allowed = (
        TILE_PLACEHOLDERS
        if service in (SERVICE_LABELS["xyz"], SERVICE_LABELS["vector-tile"])
        else frozenset()
    )
    if remaining - allowed or LOCAL_SERVER.match(server) or "." not in server:
        certain = False
    return service, clean_url, certain


# -- Reading -----------------------------------------------------------------


def find_urls(text: str) -> Iterator[str]:
    """Find the URLs of a text.

    :param text: line of a file, or string of a Python or JSON file
    :type text: str
    """
    for match in URL.finditer(text):
        url = match[0]
        before = text[: match.start()].lower()
        if before.endswith("&url=") or (
            before.endswith("url=") and LAYER_PARAMETER.search(url)
        ):
            # source of a layer: only this parameter, which is percent-encoded
            url = unquote(url.partition("&")[0])
        elif "%3a" in url[:9].lower():
            url = unquote(url.partition("&")[0])
        # punctuation of a sentence, or end of a call
        url = url.rstrip(".,;:!*")
        while (
            url
            and url[-1] in ")]}"
            and url.count(url[-1]) > url.count("([{"[")]}".index(url[-1])])
        ):
            url = url[:-1].rstrip(".,;:!*")
        yield url


def _sibling_name(values: dict[Any, Any], key: Any) -> str:
    """Name of a URL, according to the dictionary that contains it.

    :param values: strings of the dictionary, by key
    :param key: key of the URL
    """
    by_key = {str(item).lower(): value for item, value in values.items()}
    for name in NAME_KEYS:
        value = by_key.get(name)
        if isinstance(value, str) and value.strip() and not URL.search(value):
            return " ".join(value.split())[:80]
    key = str(key)
    return "" if GENERIC_KEY.search(key) else " ".join(key.split())[:80]


def _json_strings(value: Any, name: str = "") -> Iterator[tuple[str, int, str]]:
    """List the strings of a JSON document, with their name."""
    if isinstance(value, str):
        yield value, 0, name
    elif isinstance(value, dict):
        for key, item in value.items():
            inner = name if isinstance(item, (dict, list)) else ""
            if isinstance(item, str) and not URL.search(item):
                continue
            yield from _json_strings(item, _sibling_name(value, key) or inner or name)
    elif isinstance(value, list):
        for item in value:
            yield from _json_strings(item, name)


def _python_text(node: ast.AST) -> str | None:
    """Text of an expression, with UNKNOWN for what depends on the execution."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(_python_text(item) or UNKNOWN for item in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _python_text(node.left), _python_text(node.right)
        if left is None and right is None:
            return None
        return (UNKNOWN if left is None else left) + (
            UNKNOWN if right is None else right
        )
    return None


def _python_strings(source: bytes) -> Iterator[tuple[str, int, str]]:
    """List the strings of a Python file, with their line and their name.

    The file is parsed, not run. The comments and the docstrings are ignored.
    """
    with warnings.catch_warnings():
        # about the code of the plugin, not ours
        warnings.simplefilter("ignore")
        tree = ast.parse(source)
    pending: list[tuple[ast.AST, str]] = [(tree, "")]
    while pending:
        node, name = pending.pop()
        # docstring, or text without effect
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        text = _python_text(node)
        if text is not None:
            yield text, node.lineno, name
            continue
        if isinstance(node, ast.Dict):
            texts = {
                _python_text(key): _python_text(value)
                for key, value in zip(node.keys, node.values)
                if key is not None and _python_text(key) is not None
            }
            for key, value in zip(node.keys, node.values):
                key_text = None if key is None else _python_text(key)
                found = "" if key_text is None else _sibling_name(texts, key_text)
                pending.append((value, found or name))
            continue
        # a name only applies to what is directly inside its dictionary
        kept = name if isinstance(node, (ast.List, ast.Tuple, ast.Set)) else ""
        pending.extend((child, kept) for child in ast.iter_child_nodes(node))


def _text_lines(text: str, markup: bool) -> Iterator[tuple[str, int, str]]:
    """List the lines of a text file."""
    for number, line in enumerate(text.splitlines(), 1):
        if "http" in line.lower():
            yield html.unescape(line) if markup else line, number, ""


def read_file(path: Path) -> Iterator[tuple[str, int, str]]:
    """List the URLs of a file.

    :param path: file of a plugin
    :type path: Path

    :raises OSError: if the file can't be read

    :return: URL, line (0 if unknown) and name (empty if unknown)
    :rtype: Iterator[tuple[str, int, str]]
    """
    source = path.read_bytes()
    if b"http" not in source.lower():
        return
    suffix = path.suffix.lower()
    text = source.decode("utf-8-sig", errors="replace")
    strings: list[tuple[str, int, str]] | None = None
    # RecursionError and MemoryError: nested too deep for the parsers
    try:
        if suffix == ".py":
            strings = list(_python_strings(source))
        elif suffix == ".json":
            strings = list(_json_strings(json.loads(text)))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        strings = None  # template, or Python 2: read as text
    if strings is None:
        if suffix in (".js", ".json"):
            text = text.replace("\\/", "/")
        strings = list(_text_lines(text, suffix in MARKUP))
    for string, line, name in strings:
        for url in find_urls(string):
            yield url, line, name


# -- Plugins -----------------------------------------------------------------


def list_files(folder: Path) -> tuple[Fingerprint, list[Path]]:
    """List the files to read in a plugin.

    :param folder: folder of the plugin
    :type folder: Path

    :return: state of the files, to know later if they changed, and their paths
    :rtype: tuple[Fingerprint, list[Path]]
    """
    fingerprint: list[tuple[str, int, int]] = []
    paths: list[Path] = []
    # the symbolic links to folders are not followed: they may loop
    for root, folders, files in os.walk(folder):
        folders[:] = sorted(
            name
            for name in folders
            if name.lower() not in IGNORED_FOLDERS and not name.startswith(".")
        )
        for name in sorted(files):
            path = Path(root, name)
            if path.suffix.lower() not in EXTENSIONS or IGNORED_FILES.match(name):
                continue
            try:
                state = path.stat()
            except OSError:
                # broken link
                continue
            if state.st_size <= MAX_SIZE:
                fingerprint.append((str(path), state.st_mtime_ns, state.st_size))
                paths.append(path)
    return tuple(fingerprint), paths


def read_plugin(
    folder: Path, unread: list[str], is_canceled: Callable[[], bool]
) -> list[FoundService]:
    """Search for services in a plugin, unless it did not change since the last time.

    :param folder: folder of the plugin
    :type folder: Path
    :param unread: completed with the files that could not be read
    :type unread: list[str]
    :param is_canceled: tells if the search has to stop
    :type is_canceled: Callable[[], bool]

    :return: services, only once each
    :rtype: list[FoundService]
    """
    fingerprint, paths = list_files(folder)
    cached = _cache.get(folder)
    if cached is not None and cached[0] == fingerprint:
        return cached[1]

    found: dict[tuple[str, str], FoundService] = {}
    names: dict[tuple[str, str], set[str]] = {}
    complete = True
    for path in paths:
        if is_canceled():
            return []
        try:
            urls = list(read_file(path))
        except OSError:
            unread.append(str(path))
            complete = False
            continue
        for url, line, name in urls:
            if (identified := identify(url)) is None:
                continue
            service, clean_url, certain = identified
            file = path.relative_to(folder).as_posix()
            # only the first place is kept, but all the names
            item = FoundService(service, "", clean_url, certain, file, line)
            found.setdefault((service, clean_url), item)
            if name:
                names.setdefault((service, clean_url), set()).add(name)
    # several names: they are the ones of its layers
    services = [
        (
            replace(item, name=next(iter(names[key])))
            if len(names.get(key, ())) == 1
            else item
        )
        for key, item in found.items()
    ]
    if complete:
        _cache[folder] = (fingerprint, services)
    return services


def read_metadata(folder: Path) -> tuple[str, str] | None:
    """Read the name and the version of a plugin.

    :param folder: folder of the plugin
    :type folder: Path

    :return: None if the folder is not the one of a plugin
    :rtype: tuple[str, str] | None
    """
    path = folder / "metadata.txt"
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(path.read_text(encoding="utf-8-sig", errors="replace"))
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, configparser.Error):
        return folder.name, ""
    return (
        parser.get("general", "name", fallback="").strip() or folder.name,
        parser.get("general", "version", fallback="").strip(),
    )


def enabled_plugins(profile: ScannedProfile) -> set[str]:
    """List the folders of the plugins that a profile loads.

    :param profile: QGIS profile
    :type profile: ScannedProfile
    """
    enabled: set[str] = set()
    for folder in SETTINGS_FOLDERS:
        path = profile.path / folder / f"{profile.application}.ini"
        if not path.is_file():
            continue
        settings = open_settings(path)
        settings.beginGroup("PythonPlugins")
        enabled.update(
            name
            for name in settings.childKeys()
            if str(settings.value(name)).lower() == "true"
        )
    return enabled


def scan_plugins(
    profiles: Iterable[ScannedProfile],
    is_canceled: Callable[[], bool] = lambda: False,
) -> PluginScan:
    """Search for services in all the plugins of the profiles, even the disabled ones.

    :param profiles: QGIS profiles
    :type profiles: Iterable[ScannedProfile]
    :param is_canceled: tells if the search has to stop
    :type is_canceled: Callable[[], bool]

    :return: services by plugin and profile
    :rtype: PluginScan
    """
    result = PluginScan()
    own_folder = DIR_PLUGIN_ROOT.name
    for profile in profiles:
        root = profile.path / "python" / "plugins"
        try:
            folders = sorted(path for path in root.iterdir() if path.is_dir())
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            result.unread.append(str(root))
            continue
        enabled = enabled_plugins(profile)
        for folder in folders:
            if is_canceled():
                return result
            # this plugin only has the patterns above
            metadata = None if folder.name == own_folder else read_metadata(folder)
            if metadata is None:
                continue
            result.plugin_count += 1
            result.sources.extend(
                PluginSource(
                    service=item.service,
                    name=item.name,
                    url=item.url,
                    certain=item.certain,
                    plugin=metadata[0],
                    version=metadata[1],
                    enabled=folder.name in enabled,
                    file=f"{folder.name}/{item.file}",
                    line=item.line,
                    profile=profile.label,
                    profile_path=profile.path,
                )
                for item in read_plugin(folder, result.unread, is_canceled)
            )
    return result
