#! python3  # noqa: E265

"""WebSerMan - Web Services Manager for QGIS profiles.

Copyright (C) 2026 Sylvain Théry

This program is free software: you can redistribute it and/or modify it under the terms
of the GNU General Public License as published by the Free Software Foundation, either
version 3 of the License, or (at your option) any later version.
"""


def classFactory(iface):  # noqa: N802
    """Entry point called by QGIS to load the plugin.

    The import is done here, and not at module level, so that the package metadata can be
    read (unit tests, packaging) on a computer where PyQGIS is not available.

    :param iface: QGIS interface instance.
    :type iface: QgisInterface

    :return: plugin instance
    :rtype: WebSerManPlugin
    """
    from .WebSerMan_main import WebSerManPlugin

    return WebSerManPlugin(iface)
