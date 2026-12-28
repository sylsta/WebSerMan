# Web services catalog

Open the panel with the **Plugins > WebSerMan > Web services catalog** menu. The menu also opens the settings and this online help.

![Plugins > WebSerMan menu](img/menu.png){ width="700" }

The first time, the panel proposes to scan the QGIS profiles. It then displays the result of the last scan, with its date. **Scan** reads the profiles again.

![Panel before the first scan](img/first-scan.png){ width="480" }

![QGIS with the catalog panel, a service being selected](img/catalog.png){ width="900" }

Each service appears once: the connections of the same type to the same address, in several profiles or in both QGIS 3 and QGIS 4, are merged.

![Panel with the search geopf, grouped by profile](img/filters.png){ width="480" }

| Item | Purpose |
| :--- | :--- |
| Search | Keeps the services whose name, server or URL contains the text. |
| Type, Profile | Keep the services of one type, or of one profile. |
| Group by | Groups the list by server, type or profile. |
| Column titles | A click sorts the services of each group by this column, another click reverses the order. |
| Count | Number of connections to the service, in all the profiles, even if the list is filtered. |
| Boxes | Check services. They stay checked when the list is filtered, sorted or grouped differently, until QGIS is closed. They have no effect yet. |
| Details | Displays the URL of the selected service, and the profiles where it is, with its name in each one. |
| Test | Tests the services displayed in the list, see [state of the services](#state-of-the-services). |
| Copy URL | Copies the URL as displayed. |
| Export | Saves the services displayed in the list, with the filters applied, to a CSV or Markdown file. |
| Settings (wrench) | Opens the [settings](settings.md). |

![Service whose URL has a hidden password and key](img/secrets.png){ width="480" }

!!! note
    Passwords and keys are replaced with `***` in the panel, the copied URL and the exports, but not in the [file of the last scan](#file-of-the-last-scan). To get the full URLs, disable this option in the [settings](settings.md).

## State of the services

**Test** sends a request to each service displayed in the list, filters applied. The **State** column is filled in as the servers reply, and QGIS stays usable meanwhile. **Stop** interrupts the test. Nothing is tested without this button, and the states are forgotten when QGIS is closed.

| State | Meaning |
| :--- | :--- |
| Available | The service replies as expected. |
| Access denied | The server replies, but asks for a user name, a password or a key, or refuses the one of the URL. |
| Tile not found | The server replies, but does not have the tile tested, at zoom level 1. This is normal for a service that only covers a region. |
| Unexpected reply | The server replies something else than the service, such as a web page. |
| Error | The server or the service reports an error, with its code: 404 if the address no longer exists. |
| Server not found, Connection refused, Network error | The server can't be reached. Also check your own connection. |
| No reply | The server has been silent for 15 seconds. |
| Invalid certificate | The secure connection to the server failed. |
| Not testable | Local file. |

!!! note
    The test uses the complete URLs, with their passwords and keys, but not the authentication saved by QGIS beside the URL: a protected service that works in QGIS may be displayed as "Access denied".

## Scanned profiles

The scan covers all the QGIS 3 and QGIS 4 profiles of the current user of the computer, not only the active profile. If QGIS was started with another profiles folder, this folder is scanned too. The connections of the profiles are only read, never changed.

The profiles of the other users of the computer can be scanned too: see the [settings](settings.md). The bottom of the panel reports the folders that your account is not allowed to read.

## File of the last scan

The result of the scan is saved in the folder of the active profile (**Settings > User Profiles > Open Active Profile Folder**), in the file `WebSerMan/scan.xml`. It is kept when the plugin is updated or uninstalled.

!!! warning
    This file contains the complete URLs, with their passwords and keys. On Linux and macOS, only your account can read it. On Windows, it has the access rights of the profile folder. Do not share it.

## Services listed

| Type | Source in QGIS |
| :--- | :--- |
| WMS/WMTS | WMS/WMTS connections |
| WFS/OGC API Features | WFS / OGC API - Features connections |
| WCS | WCS connections |
| SensorThings | SensorThings connections |
| OGC CSW, OGC API - Records | Catalogs of the MetaSearch plugin |
| XYZ | XYZ Tiles connections |
| Vector tiles | Vector Tiles connections |
| ArcGIS REST | ArcGIS REST Servers connections |
| STAC | STAC connections |
| 3D scenes | Scene connections (3D Tiles...) |
