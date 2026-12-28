#! python3  # noqa: E265

"""Texts shared by several parts of the user interface."""

# PyQGIS
from qgis.PyQt.QtCore import QCoreApplication

# project
from WebSerMan.core import archive_record, availability
from WebSerMan.core.availability import Availability

# groups of states, each one with its icon
STATE_AVAILABLE: str = "available"
STATE_DENIED: str = "denied"
# the server replied, but not as expected: this may be normal
STATE_WARNING: str = "warning"
STATE_ERROR: str = "error"
STATE_NOT_TESTED: str = "not_tested"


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


def availability_group(result: Availability | None) -> str:
    """Gather the states of the web services in a few groups, to filter them.

    :param result: result of the test of the service, None if it was not tested
    :type result: Availability | None

    :return: one of the STATE_ constants
    :rtype: str
    """
    if result is None or result.state == availability.NOT_TESTABLE:
        return STATE_NOT_TESTED
    if result.state == availability.AVAILABLE:
        return STATE_AVAILABLE
    if result.state == availability.AUTHENTICATION:
        return STATE_DENIED
    if result.state in (availability.NO_TILE, availability.UNEXPECTED):
        return STATE_WARNING
    return STATE_ERROR


def availability_icon(result: Availability) -> str:
    """Get the name of the QGIS icon that shows the state of a web service.

    :param result: result of the test of the service
    :type result: Availability

    :return: file name of the icon, empty if there is nothing to report
    :rtype: str
    """
    return {
        STATE_NOT_TESTED: "",
        STATE_AVAILABLE: "mIconSuccess.svg",
        STATE_DENIED: "locked.svg",
        STATE_WARNING: "mIconWarning.svg",
        STATE_ERROR: "mIconDelete.svg",
    }[availability_group(result)]


def reason_label(reason: str) -> str:
    """Explain why a service is in the archive.

    :param reason: see archive_record.py
    :type reason: str

    :return: translated text, empty if the reason comes from a newer version of the plugin
    :rtype: str
    """
    translate = QCoreApplication.translate
    return {
        archive_record.PROFILE_DELETED: translate("ArchiveReason", "Profile deleted"),
        archive_record.CONNECTION_DELETED: translate(
            "ArchiveReason", "Connection deleted"
        ),
        archive_record.CONNECTION_CHANGED: translate(
            "ArchiveReason", "Connection changed"
        ),
        archive_record.PLUGIN_DELETED: translate("ArchiveReason", "Plugin deleted"),
        archive_record.PLUGIN_CHANGED: translate("ArchiveReason", "Plugin updated"),
        archive_record.DELETED_HERE: translate(
            "ArchiveReason", "Deleted with WebSerMan"
        ),
    }.get(reason, "")
