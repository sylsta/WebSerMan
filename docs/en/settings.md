# Settings

Open the settings with the menu **Plugins > WebSerMan > Settings**. They are also a page of the QGIS options (**Settings > Options...**).

![WebSerMan page in the QGIS options](img/settings.png){ width="700" }

| Item | Role |
| :--- | :--- |
| Also scan the QGIS profiles of the other users of this computer | Extends the [scan](catalog.md) to the other user accounts, as far as your account is allowed to read their files. Disabled by default. |
| Also search for the services in the installed plugins | Adds the [services of the plugins](catalog.md#services-of-the-plugins) to the catalog. Disabled by default. |
| Read/write mode: allow deleting connections from the profiles | Adds the [Delete...](catalog.md#delete) button to the catalog. Disabled by default: the profiles are then read-only, except for the services that you add to yours. |
| Hide the passwords and keys contained in the URLs | Replaces what looks like a password or a key by `***`: user information before the server name, parameters such as `apikey` or `token`, and folders of the path that look like a key. Some identifiers that are not secret can be hidden too. Enabled by default. |
| Help | Opens this documentation. |
| Report an issue | Opens a bug report form, prefilled with your system, QGIS and plugin versions. |
| Debug mode | Writes detailed messages to the QGIS log. Disabled by default. |
| Reset settings to factory defaults | Restores the default values. |

## Environment variables

An administrator can force a setting with an environment variable, which takes precedence over the settings page:

| Setting | Variable | Default value |
| :--- | :--- | :--- |
| Scan of the other users | `QGIS_WEBSERMAN_SCAN_OTHER_USERS` | `false` |
| Search in the plugins | `QGIS_WEBSERMAN_SCAN_PLUGINS` | `false` |
| Read/write mode | `QGIS_WEBSERMAN_ALLOW_DELETION` | `false` |
| Hidden passwords and keys | `QGIS_WEBSERMAN_MASK_SECRETS` | `true` |
| Debug mode | `QGIS_WEBSERMAN_DEBUG_MODE` | `false` |
