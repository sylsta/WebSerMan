# Settings

Open the settings with the menu **Web > WebSerMan > Settings**. They are also a page of the QGIS options (**Settings > Options...**).

| Item | Role |
| :--- | :--- |
| Help | Opens this documentation. |
| Report an issue | Opens a bug report form, prefilled with your system, QGIS and plugin versions. |
| Debug mode | Writes detailed messages to the QGIS log. Disabled by default. |
| Reset settings to factory defaults | Restores the default values. |

## Environment variable

An administrator can force the debug mode with an environment variable, which takes precedence over the settings page:

| Setting | Variable | Default value |
| :--- | :--- | :--- |
| Debug mode | `QGIS_WEBSERMAN_DEBUG_MODE` | `false` |
