#! python3  # noqa: E265

"""Online help: user documentation published on Read the Docs."""

# PyQGIS
from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QLocale, QUrl
from qgis.PyQt.QtGui import QDesktopServices

# project
from WebSerMan.__about__ import __uri_homepage__

# languages of the documentation, besides English: folders of "docs"
TRANSLATIONS: tuple[str, ...] = ("fr",)


def help_url() -> str:
    """Get the address of the documentation in the language of QGIS.

    English is used if the documentation is not translated into this language.

    :return: URL of the home page
    :rtype: str
    """
    language = QgsSettings().value("locale/userLocale", QLocale().name())[0:2]
    if language in TRANSLATIONS:
        # Read the Docs redirects "/page/..." to the default version
        return f"{__uri_homepage__}page/{language}/"
    return __uri_homepage__


def open_help() -> None:
    """Open the documentation in the web browser."""
    QDesktopServices.openUrl(QUrl(help_url()))
