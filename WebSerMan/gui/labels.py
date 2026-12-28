#! python3  # noqa: E265

"""Texts shared by several parts of the user interface."""

# PyQGIS
from qgis.PyQt.QtCore import QCoreApplication

# project
from WebSerMan.core import availability
from WebSerMan.core.availability import Availability


def service_label(service: str) -> str:
    """Translate the type of a web service.

    :param service: type given by the scan of the profiles
    :type service: str

    :return: translated type. Most types are proper names, the same in every language.
    :rtype: str
    """
    if service == "3D scenes":
        return QCoreApplication.translate("ServiceType", "3D scenes")
    if service == "Vector tiles":
        return QCoreApplication.translate("ServiceType", "Vector tiles")
    return service


def availability_label(result: Availability) -> str:
    """Describe the state of a web service.

    :param result: result of the test of the service
    :type result: Availability

    :return: translated state, with the code of the error
    :rtype: str
    """
    # written in full, otherwise pylupdate does not find the texts
    translate = QCoreApplication.translate
    text = {
        availability.AVAILABLE: translate("ServiceState", "Available"),
        availability.AUTHENTICATION: translate("ServiceState", "Access denied"),
        availability.NO_TILE: translate("ServiceState", "Tile not found"),
        availability.UNEXPECTED: translate("ServiceState", "Unexpected reply"),
        availability.ERROR: translate("ServiceState", "Error"),
        availability.SERVER_NOT_FOUND: translate("ServiceState", "Server not found"),
        availability.REFUSED: translate("ServiceState", "Connection refused"),
        availability.CERTIFICATE: translate("ServiceState", "Invalid certificate"),
        availability.TIMEOUT: translate("ServiceState", "No reply"),
        availability.NETWORK_ERROR: translate("ServiceState", "Network error"),
        availability.NOT_TESTABLE: translate("ServiceState", "Not testable"),
    }[result.state]
    if result.code is None or result.state in (
        availability.AVAILABLE,
        availability.UNEXPECTED,
    ):
        return text
    return f"{text} ({result.code})"


def availability_icon(result: Availability) -> str:
    """Get the name of the QGIS icon that shows the state of a web service.

    :param result: result of the test of the service
    :type result: Availability

    :return: file name of the icon, empty if there is nothing to report
    :rtype: str
    """
    if result.state == availability.NOT_TESTABLE:
        return ""
    if result.state == availability.AVAILABLE:
        return "mIconSuccess.svg"
    if result.state == availability.AUTHENTICATION:
        return "locked.svg"
    if result.state in (availability.NO_TILE, availability.UNEXPECTED):
        return "mIconWarning.svg"
    return "mIconDelete.svg"
