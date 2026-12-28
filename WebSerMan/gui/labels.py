#! python3  # noqa: E265

"""Texts shared by several parts of the user interface."""

# PyQGIS
from qgis.PyQt.QtCore import QCoreApplication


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
