# Settings

Open the settings with the menu **Plugins > WebSerMan > Settings**. They are also a page of the QGIS options (**Settings > Options...**).

![WebSerMan page in the QGIS options](img/settings.png){ width="700" }

| Item | Role |
| :--- | :--- |
| Also scan the QGIS profiles of the other users of this computer | Extends the [scan](catalog.md) to the other user accounts, as far as your account is allowed to read their files. Disabled by default. |
| Also search for the services in the installed plugins | Adds the [services of the plugins](catalog.md#services-of-the-plugins) to the catalog. Disabled by default. |
| Read/write mode: allow deleting connections from the profiles, and putting them back | Adds the [Delete...](catalog.md#delete) button to the catalog, and the **Put back** button to the [archive](catalog.md#archive). Disabled by default: the profiles are then read-only, except for the services that you add to yours. |
| Hide the passwords and keys contained in the URLs | Replaces what looks like a password or a key by `***`: user information before the server name, parameters such as `apikey` or `token`, and folders of the path that look like a key. Some identifiers that are not secret can be hidden too. Enabled by default. |
| Services used in the projects | [Projects to read](#services-used-in-the-projects), to know which ones use each service. Disabled by default. |
| Archive of the services that disappeared | Folder, user name and passwords of the [archive](#archive). |
| Help | Opens this documentation. |
| Report an issue | Opens a bug report form, prefilled with your system, QGIS and plugin versions. |
| Debug mode | Writes detailed messages to the QGIS log. Disabled by default. |
| Reset settings to factory defaults | Restores the default values, except the ones of the projects and of the archive. |

## Services used in the projects

These settings are common to all the QGIS profiles of the computer. They stay on this computer, even if the folder of the archive is shared. See [Services used in the projects](catalog.md#services-used-in-the-projects).

| Item | Role |
| :--- | :--- |
| Find the projects that use the services | Enables the search. Disabled by default. |
| Read the recent projects of each QGIS profile | Adds the projects of the list of recent projects of QGIS. |
| Folders | Folders where the projects are searched. Uncheck a folder to ignore it without removing it from the list, or its **Subfolders** box to only read its own files. **Last scan** gives the number of projects found, or reports a folder that is not available. |
| Add..., Remove | Change the list. No file is deleted. |
| Ignored folders | Names of the subfolders that are not read, separated by commas. `*` replaces any text: `.*` is any hidden folder, `old*` any folder whose name starts with "old". |

## Archive

These settings are common to all the QGIS profiles of the computer, as the [archive](catalog.md#archive) is.

| Item | Role |
| :--- | :--- |
| Folder | Folder of the archive, which can be [synchronized or shared](catalog.md#folder-of-the-archive). It has to exist. Empty for the default folder. If it changes, the archive of this computer is moved, after a confirmation. |
| User name | Name under which the services are archived, by default the one of your user account. Type the same one on all your computers, and a different one from the other people who share the folder. |
| Keep the passwords, keys and HTTP headers in the archive | Enabled in the default folder, and disabled as soon as another folder is chosen: you can enable it again. If you disable it, the ones that the archive already contains are removed for good, after a confirmation. |

## Environment variables

An administrator can force a setting with an environment variable, which takes precedence over the settings page:

| Setting | Variable | Default value |
| :--- | :--- | :--- |
| Scan of the other users | `QGIS_WEBSERMAN_SCAN_OTHER_USERS` | `false` |
| Search in the plugins | `QGIS_WEBSERMAN_SCAN_PLUGINS` | `false` |
| Read/write mode | `QGIS_WEBSERMAN_ALLOW_DELETION` | `false` |
| Hidden passwords and keys | `QGIS_WEBSERMAN_MASK_SECRETS` | `true` |
| Debug mode | `QGIS_WEBSERMAN_DEBUG_MODE` | `false` |
