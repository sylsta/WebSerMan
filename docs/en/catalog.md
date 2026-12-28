# Web services catalog

Open and close the panel with the WebSerMan button of the **Plugins** toolbar, or with the **Plugins > WebSerMan > Web services catalog** menu. The menu also opens the settings and this online help.

![Plugins > WebSerMan menu](img/menu.png){ width="700" }

The first time, the panel proposes to scan the QGIS profiles. **Scan and test** also sends a request to each service found, to know if it replies. **Scan without testing** only reads the files of your computer. The panel then displays the result of the last scan, with its date.

![Panel before the first scan](img/first-scan.png){ width="480" }

![QGIS with the catalog panel, a service being selected](img/catalog.png){ width="900" }

Each service appears once: the connections of the same type to the same address, in several profiles or in both QGIS 3 and QGIS 4, are merged.

![Panel with the search geopf and a filter on the type, grouped by profile](img/filters.png){ width="480" }

| Item | Purpose |
| :--- | :--- |
| Refresh | Reads the profiles again, then tests the services displayed in the list, see [state of the services](#state-of-the-services). Its arrow gives access to each part alone: **Read the profiles only**, without using the network, or **Test only**. |
| Search | Keeps the services whose name, server or URL contains the text. |
| Filters | Displays or hides the lists of filters below. The number of active filters is displayed on the button, and their values in its tooltip. The filters are not kept when QGIS is closed. |
| Reset | Displayed if a search or a filter is active: clears all of them. |
| Type, Profile | Keep the services of one type, or of one profile. **Active profile** is the one that QGIS is using. |
| Source | Displayed if the search in the [plugins](#services-of-the-plugins) or in the [projects](#services-used-in-the-projects) is enabled: keeps the services of the connections, of the plugins, the URLs of the plugins to check, or the services that are only in projects. |
| Projects | Displayed if the [search in the projects](#services-used-in-the-projects) is enabled: keeps the services used in projects, perhaps used, or in none of the projects read. |
| State | Keeps the services available, in error, not tested... Active once services have been tested. The services being tested stay in the list until the end of the test. |
| Group by | Groups the list by server, type, profile, or plugin if the search in the plugins is enabled. **None** displays a single list, without groups. |
| Column titles | A click sorts the services by this column, in each group, another click reverses the order. The edge of a title changes the width of its column, and **Service** takes the remaining space. The tooltip of a service displays its full name and its URL. |
| Count | Number of connections to the service, in all the profiles, even if the list is filtered. Each version of a plugin that contains the service also counts once. |
| Boxes | Check services, for the [actions on the checked services](#checked-services). The box of a group checks all its services. They stay checked when the list is filtered, sorted or grouped differently, until QGIS is closed. |
| Details | Displays the URL of the selected service, and the profiles where it is, with its name in each one. |
| Copy URL | Copies the URL as displayed. |
| Export | Saves the checked services to a CSV or Markdown file, or to the [XML files of QGIS](#import-the-services-in-another-qgis), or all the ones displayed in the list if none is checked. |
| Last line | Number of services displayed and date of the scan. Its tooltip displays the number of connections and profiles, and the files that could not be read. |
| Settings (wrench) | Opens the [settings](settings.md). |
| Help (book) | Opens this online help. |

The columns, the sorting, the grouping and the display of the filters are kept from one session to the next, in the active profile.

![Service whose URL has a hidden password and key](img/secrets.png){ width="480" }

!!! note
    Passwords and keys are replaced with `***` in the panel, the copied URL and the exports, but not in the [file of the last scan](#file-of-the-last-scan). To get the full URLs, disable this option in the [settings](settings.md).

## State of the services

**Refresh** sends a request to each service displayed in the list, filters applied. **Test only**, in its arrow, tests the checked services, or all the ones displayed if none is checked. The **State** column is filled in as the servers reply, and QGIS stays usable meanwhile. **Stop** interrupts the test. Nothing is tested without your click, and the states are forgotten when QGIS is closed.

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

## Checked services

![Panel with two checked services, in read/write mode](img/checked.png){ width="480" }

The actions apply to all the checked services, even the ones hidden by the filters: their number is displayed above the list, for example "Checked: 5 (2 hidden)". The last two buttons check all the services displayed in the list, and uncheck all the services, hidden ones included.

### Add to my profile

**Add to my profile** copies the connections to the active profile, with their options, user name and password. The ones that it already contains are ignored, and none is replaced: "Plan" becomes "Plan (2)" if the name is already used.

!!! note
    An authentication saved by QGIS (authentication configuration) is in an encrypted database of each profile: it can't be copied. The connection is then added without it, and a message lists the connections to complete.

### Delete

The profiles are read-only by default. To display the **Delete...** button, enable the read/write mode in the [settings](settings.md).

![Confirmation of a deletion](img/delete.png){ width="700" }

A window lists each connection with its profile: uncheck the ones to keep, then confirm. The ones of services hidden by the filters are in italics. Before any deletion, the settings file of each profile concerned and the file of the last scan are copied to a dated folder, in `WebSerMan/backups` in the folder of the active profile. If the backup fails, nothing is deleted.

If one of these profiles is open in another QGIS window, close that window first. The profiles of the other users of the computer are never changed.

If the [search in the projects](#services-used-in-the-projects) is enabled, the window names the projects that use the services. A project keeps its own copy of the address: deleting the connection does not change it.

The deleted connections are also added to the [archive](#archive), which can put them back one by one. To restore a whole profile, close QGIS, then replace its settings file with the copy. The file `origins.txt` of the backup gives its location.

!!! warning
    The backups contain passwords and keys, like the original files. The plugin never deletes them: delete the ones you no longer need.

## Import the services in another QGIS

**Export > XML for QGIS...** writes one file per type of service in a folder: `wms.xml`, `xyz.xml`, `vector-tile.xml`...

In the other QGIS, open the data source manager (`Ctrl+L`), choose the type of service, then the **Load** button and the file. `metasearch.xml` is loaded in the **Services** tab of the MetaSearch plugin.

- Passwords and keys follow the [setting](settings.md) that hides them. If they are hidden, they are removed from the files, and a message lists the connections to complete after the import. If they are displayed, the files contain them: do not share these files.
- The QGIS authentications stay in their profile: the message lists the connections concerned.
- QGIS loses the user name and password of the WMS and WCS connections during the import: they have to be typed again, even if the file contains them.

## Context menu

A right click applies to the line clicked, whatever the checked services.

| Line | Actions |
| :--- | :--- |
| Service | Copy the URL, test, add to the project, add to my profile, export, delete (in read/write mode). |
| Group | Check or uncheck all its services, test them. |

![Context menu of a service](img/context-menu.png){ width="480" }

## Add layers to the project

An XYZ or vector tiles service is a single layer: **Add to the project** in its [context menu](#context-menu) adds it at once. For the WMS/WMTS, WFS/OGC API Features and ArcGIS REST services, **Add layers to the project...** requests the list of the layers from the server. Nothing is added to your profile.

![Layers of a service, two of them being checked](img/layers.png){ width="620" }

Check the layers to add, then click on **Add**. The search applies to their title, name and description. The layers hidden by the search stay checked. The folders and services of an ArcGIS server are requested when you open them: the search only covers the ones already open.

| Option | Purpose |
| :--- | :--- |
| CRS | WMS/WMTS and WFS: CRS requested from the server. **Automatic** chooses the one of the project if the server offers it. Otherwise, EPSG:3857, EPSG:4326 or the first one for the images, and the CRS of the data for the WFS. |
| Image format | WMS/WMTS: **Automatic** chooses the one of the connection, otherwise PNG if the server offers it. |
| Open as | ArcGIS REST: features, or image drawn by the server, for the layers available in both forms. |
| Only request the features of the displayed extent | WFS/OGC API Features: avoids downloading the whole layer. The initial value is the last one chosen in the QGIS window that adds WFS layers. |

The WCS, 3D scenes, SensorThings and STAC services, and the catalogs, can't be added to the project from the panel: add them to your profile, then use the QGIS browser.

!!! warning
    The project contains the complete URL and the options of the connection. If there is a password, a key or an HTTP header among them, a confirmation is requested: anyone who receives the project file will be able to read them.

!!! note
    An authentication saved by QGIS in another profile can't be used: the window says so, and the server may refuse the access. QGIS does not open the features of an ArcGIS server whose URL contains a key (`?token=...`).

## Scanned profiles

The scan covers all the QGIS 3 and QGIS 4 profiles of the current user of the computer, not only the active profile. If QGIS was started with another profiles folder, this folder is scanned too. The scan only reads the profiles.

The profiles of the other users of the computer can be scanned too: see the [settings](settings.md). The bottom of the panel reports the folders that your account is not allowed to read.

## Services of the plugins

Many plugins contain addresses of web services. To add them to the catalog, enable **Also search for the services in the installed plugins** in the [settings](settings.md). It is disabled by default.

![Services of the plugins, grouped by plugin](img/plugins.png){ width="480" }

All the plugins of the scanned profiles are read, even the disabled ones. Their files are only read: their code is never run, and nothing is changed in them. The search is done in the background, and **Stop** interrupts it. The plugins that did not change are not read again until QGIS is closed.

- The details of a service give the plugin, its version, the file and the line.
- These services can be tested, exported and added to your profile or to the project, but not deleted. If a service also has connections, only these can be deleted.
- Before adding a URL that contains a password or a key, the plugin asks for a confirmation: the key probably belongs to the author of the plugin.
- The **Source** filter displays the **URLs to check**, hidden by default and not tested by **Refresh**: incomplete addresses that the code completes when it runs, local servers, or addresses whose type of service is not certain.

!!! note
    The search recognizes the usual forms of addresses: `SERVICE=WMS`, `/wfs`, `{z}/{x}/{y}`, `/rest/services`... It does not see the addresses downloaded by a plugin when it runs, nor most of the ones built by its code. Comments, documentation, tests and files over 5 MB are ignored.

## Services used in the projects

To know which projects use each service, enable **Find the projects that use the services** in the [settings](settings.md#services-used-in-the-projects). It is disabled by default.

![Services used in the projects, with the projects of the selected service](img/projects.png){ width="620" }

The projects read are the recent ones of each of your QGIS profiles, up to 20 per profile by default in QGIS, and the ones of the folders that you choose. To add a folder, use the settings, or **Add a folder of projects...** in the arrow of **Refresh**. The `.qgs` and `.qgz` files are only read: they are neither opened in QGIS nor changed. The search is done in the background, **Stop** interrupts it, and the projects that did not change are not read again.

- The **Projects** column gives the number of projects that use the service. **1 ?** means perhaps used: a project uses the same server and the same path, but with another key, another `map` parameter, or `http` instead of `https`. A dash is displayed for the catalogs (STAC, OGC CSW, OGC API - Records), because a project does not tell which catalog its layers come from.
- The details of a service list the projects, with the layers concerned. A **double-click** on a project opens it, after QGIS asked to save the current one if needed.
- A service that is in a project but in no connection is also displayed, with a count of 0. It can be tested, exported and added to your profile, but not deleted.
- If a folder is not available, such as a disk that is not plugged in, the last known content of its projects is kept, with its date.
- Nothing is added to the [archive](#archive) when a project is deleted or a folder removed from the settings.

!!! warning
    "In none of the projects read" does not mean "unused": the service may be used in a project that was not read. The projects saved in PostgreSQL or in a GeoPackage are not read, nor the layers of a project embedded in another one, nor the files that Nextcloud, OneDrive or iCloud did not download on the computer. The tooltip of the last line of the panel gives the number of projects read and ignored.

## Archive

The services that disappear are kept in the **Archive** tab: the ones of a deleted profile, of a deleted or updated plugin, or of a deleted connection. The title of the tab gives their number.

![Archive tab, with the details of a service](img/archive.png){ width="480" }

Each scan is compared with the previous one. What appears and disappears between two scans is therefore never seen: **Refresh** the catalog from time to time. The services deleted with WebSerMan are archived at once.

A service that the catalog still contains, in another profile for example, is hidden: **Also display the services still in the catalog** displays it. A profile that could not be read, or an option that you disabled, archives nothing. Neither are the profiles of the other users of the computer, the URLs to check of the plugins, nor the services that are only in projects.

| Action | Purpose |
| :--- | :--- |
| Export | Saves the checked services, or all the ones displayed if none is checked, in the [same formats as the catalog](#import-the-services-in-another-qgis). |
| Erase... | Erases the checked services for good, after a confirmation. Nothing else removes them: the archive has no time limit. |
| Add to my profile | Copies the checked services to the active profile, with their options. |
| Put back | In read/write mode: puts the checked connections back in the profile where they were, if it still exists on this computer, after a confirmation and a backup. None is replaced: "Plan" becomes "Plan (2)" if the name is already used. |

A right click applies the same actions to the line clicked.

!!! note
    The QGIS authentications are in an encrypted database of each profile: they disappear with it.

### Folder of the archive

By default, the archive is in the folder `QGIS/WebSerMan`, beside the folders `QGIS3` and `QGIS4` that contain the profiles. It is common to all your profiles, and is not deleted with them. Another folder can be chosen in the [settings](settings.md#archive), for example a folder synchronized by Nextcloud. The archive is then moved, after a confirmation.

- **Several computers**: each one writes its own file, and the tab displays all of them together. Type the same user name in the settings of each computer: you can then erase what any of them archived. The service is hidden as soon as the folder is synchronized, and its data is removed from the file of the other computer the next time that the panel is opened there.
- **Several people**: everybody sees the services of the others and can copy them, but only erases their own ones. Each person needs a different user name. This avoids mistakes, but it is not a protection: anybody who can write in the folder can delete a file.
- **Folder not available**: the new services wait on the computer, and join the folder when it is back.

!!! warning
    In the default folder, the archive contains the passwords and keys, and only your account can read it on Linux and macOS. In another folder, they are removed unless you ask to keep them: a service whose profile was deleted then has to be completed, and a message lists the ones concerned.

## File of the last scan

The result of the scan is saved in the folder of the active profile (**Settings > User Profiles > Open Active Profile Folder**), in the file `WebSerMan/scan.xml`. It is kept when the plugin is updated or uninstalled.

!!! warning
    This file contains the complete URLs, with their passwords and keys, including the ones of the projects read. On Linux and macOS, only your account can read it. On Windows, it has the access rights of the profile folder. Do not share it.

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
