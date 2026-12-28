#! python3  # noqa: E265

"""Reading and writing shared by the XML files of the plugin: last scan and archive."""

# standard
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

# ############################################################################
# ########## Globals ###############
# ##################################

# characters that XML does not allow, even escaped. Neither can the surrogates be encoded:
# Python uses them for the file names that are not valid UTF-8.
INVALID_CHARACTERS: re.Pattern = re.compile(
    "[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]"
)

# ############################################################################
# ########## Functions #############
# ##################################


def clean(text: str) -> str:
    """Replace the characters that XML does not allow."""
    return INVALID_CHARACTERS.sub("\N{REPLACEMENT CHARACTER}", text)


def add_options(element: ET.Element, options: dict[str, Any]) -> None:
    """Write the options of a connection.

    :param element: element of the connection
    :type element: ET.Element
    :param options: values by name. Nearly all are texts, but the HTTP headers.
    :type options: dict[str, Any]
    """
    for name, value in sorted(options.items()):
        is_text = isinstance(value, str)
        text = value if is_text else json.dumps(value, default=str)
        attribute = "value" if is_text else "json"
        ET.SubElement(element, "option", {"name": clean(name), attribute: clean(text)})


def get_options(element: ET.Element) -> dict[str, Any]:
    """Read the options written by add_options().

    :raises KeyError: if an attribute is missing
    :raises ValueError: if a value is not the expected one
    """
    return {
        option.attrib["name"]: (
            json.loads(option.attrib["json"])
            if "json" in option.attrib
            else option.attrib["value"]
        )
        for option in element.iter("option")
    }


def write_xml(path: Path, root: ET.Element, private: bool = True) -> None:
    """Write a file, in place of the previous one.

    :param path: XML file, in an existing folder
    :type path: Path
    :param root: content
    :type root: ET.Element
    :param private: only the current user can read the file, on Linux and macOS
    :type private: bool

    :raises OSError: if the file can't be written. The previous one is then kept.
    """
    ET.indent(root)
    # written beside then renamed: the previous file stays complete if the writing fails
    temporary_path = path.with_suffix(".tmp")
    try:
        if private:
            # access restricted before anything is written in it
            temporary_path.touch(mode=0o600)
            temporary_path.chmod(0o600)
        ET.ElementTree(root).write(
            temporary_path, encoding="utf-8", xml_declaration=True
        )
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def read_xml(path: Path, tag: str, versions: tuple[str, ...]) -> ET.Element | None:
    """Read a file.

    :param path: XML file
    :type path: Path
    :param tag: name of the root element
    :type tag: str
    :param versions: versions of the format that can be read
    :type versions: tuple[str, ...]

    :raises OSError: if the file exists but can't be read
    :raises ValueError: if its content is not the expected one

    :return: root element, None if there is no file
    :rtype: ET.Element | None
    """
    try:
        root = ET.parse(path).getroot()
    except FileNotFoundError:
        return None
    except ET.ParseError as err:
        raise ValueError(str(err)) from err
    if root.tag != tag or root.get("version") not in versions:
        raise ValueError(f"unknown format: {root.tag} {root.get('version')}")
    return root
