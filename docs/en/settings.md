# Settings

Open the settings with the menu **Plugins > WebSerMan > Settings**. They are also a page of the QGIS options (**Settings > Options...**).

| Item | Role |
| :--- | :--- |
| Also scan the QGIS profiles of the other users of this computer | Extends the [scan](scan.md) to the other user accounts, as far as your account is allowed to read their files. Disabled by default. |
| Help | Opens this documentation. |
| Report an issue | Opens a bug report form, prefilled with your system, QGIS and plugin versions. |
| Debug mode | Writes detailed messages to the QGIS log. Disabled by default. |
| Reset settings to factory defaults | Restores the default values. |

## Environment variables

An administrator can force a setting with an environment variable, which takes precedence over the settings page:

| Setting | Variable | Default value |
| :--- | :--- | :--- |
| Scan of the other users | `QGIS_WEBSERMAN_SCAN_OTHER_USERS` | `false` |
| Debug mode | `QGIS_WEBSERMAN_DEBUG_MODE` | `false` |
