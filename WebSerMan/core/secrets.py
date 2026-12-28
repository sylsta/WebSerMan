#! python3  # noqa: E265

"""Hide the passwords and keys contained in the URLs of the web services.

Nothing in a URL says for sure that a text is secret: when in doubt, it is hidden. The user
can display the full URLs with an option of the settings.
"""

# standard
import re

# ############################################################################
# ########## Globals ###############
# ##################################

MASK: str = "***"

# "user:password@" or "token@" before the host name
USER_INFO: re.Pattern = re.compile(
    r"(?<=://)(?P<user>[^/?#:]*)(?P<password>:[^/?#]*)?@"
)

# Start of a "name=value" parameter. The separators can be percent-encoded, when a URL is
# itself the parameter of another one (proxies).
PARAMETER: re.Pattern = re.compile(
    r"(?P<start>[?&;#]|%3F|%26|%3B)(?P<name>[\w.\-]+)(?P<equal>=|%3D)",
    re.IGNORECASE,
)
# Value that follows. Inside a percent-encoded URL, "%26" is the "&" of the next parameter.
# Elsewhere, it is a character of the value.
VALUE: re.Pattern = re.compile(r"[^&#\s]*")
ENCODED_VALUE: re.Pattern = re.compile(r"(?:(?!%26)[^&#\s])*")
# Names of secret parameters, in lowercase and without "-", "_" and "."
SECRET_NAMES: frozenset[str] = frozenset(
    ("ak", "appcode", "auth", "authorization", "jwt", "pass", "pwd", "sig", "tk")
)
# also secret: "key", "apikey", "map_key", "access_token", "X-Amz-Signature"...
SECRET_NAME: re.Pattern = re.compile(
    r"key$|token|passw|secret|signature|credential|sessionid"
)

# Folder of the path that looks like a key: either a UUID, or at least 20 letters and
# digits. Examples: wxs.ign.fr/<key>/geoportail/wmts, sentinel-hub.com/ogc/wms/<UUID>
PATH_KEY: re.Pattern = re.compile(
    r"(?<=/)(?:"
    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    r"|(?=[a-z]*[0-9])(?=[0-9]*[a-z])[a-z0-9]{20,}"
    r")(?=[/?#&]|$)",
    re.IGNORECASE,
)

# ############################################################################
# ########## Functions #############
# ##################################


def is_secret_name(name: str) -> bool:
    """Tell if a parameter is a password or a key, according to its name."""
    name = re.sub(r"[-_.]", "", name.lower())
    return name in SECRET_NAMES or SECRET_NAME.search(name) is not None


def _mask_user_info(match: re.Match, mask: str) -> str:
    """Keep the user name, unless it is alone: it is then often a token."""
    if match["password"] is None:
        return f"{mask}@" if mask else ""
    return f"{match['user']}:{mask}@" if mask else f"{match['user']}@"


def _mask_parameters(url: str, mask: str) -> str:
    """Hide the value of the parameters whose name is the one of a secret."""
    masked = ""
    position = 0
    for match in PARAMETER.finditer(url):
        if match.start() < position or not is_secret_name(match["name"]):
            continue
        pattern = VALUE if match["equal"] == "=" else ENCODED_VALUE
        value = pattern.match(url, match.end())
        if value[0]:
            masked += url[position : match.end()] + mask
            position = value.end()
    return masked + url[position:]


def _replace_secrets(url: str, mask: str) -> str:
    """Replace the passwords and keys contained in a URL by a text."""
    url = USER_INFO.sub(lambda match: _mask_user_info(match, mask), url)
    url = _mask_parameters(url, mask)
    return PATH_KEY.sub(mask, url)


def mask_secrets(url: str) -> str:
    """Hide the passwords and keys contained in a URL.

    :param url: URL of a web service
    :type url: str

    :return: same URL, with "***" instead of what looks like a password or a key
    :rtype: str
    """
    return _replace_secrets(url, MASK)


def remove_secrets(url: str) -> str:
    """Remove the passwords and keys contained in a URL.

    The names of the parameters are kept, to show what has to be typed again.

    :param url: URL of a web service
    :type url: str

    :return: same URL, without what looks like a password or a key
    :rtype: str
    """
    return _replace_secrets(url, "")
