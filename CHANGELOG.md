# CHANGELOG

The format is based on [Keep a Changelog](https://keepachangelog.com/).

## Unreleased

- Plugin skeleton: settings page, menus and French translation
- Web services catalog: panel listing the services (OGC, XYZ, vector tiles, ArcGIS REST, STAC, 3D scenes) of all QGIS 3 and QGIS 4 profiles, with search, filters, grouping, details and CSV or Markdown export
- Refresh button that reads the profiles and tests the services, or only one of the two
- Test of the services on demand, with their state in the list: available, access denied, error, no reply...
- Number of connections to each service, in the list
- Services sorted by a click on the column titles, with a box to check each one
- Grouping of the services can be disabled
- Filters on the active profile and on the state of the services, folded under a button that counts the active ones, with a button to clear them
- Names of the services displayed on all the width available
- Columns, sorting and grouping kept from one session to the next
- Boxes on the groups, button to check all the services displayed, and number of checked services hidden by the filters
- Context menu on the services and the groups, to add an XYZ or vector tiles service to the project for example
- Layers of a WMS/WMTS, WFS/OGC API Features or ArcGIS REST service added to the project, from a list requested from the server
- Export to the XML files that QGIS imports, one per type of service
- Button in the panel that opens the online help
- Icon of the plugin, and button in the Plugins toolbar that opens and closes the panel
- Archive tab: the services that disappear with a profile, a plugin or a connection are kept, and can be added to the active profile, put back in their profile, exported or erased
- Folder of the archive in the settings: it can be shared between several computers or people, without the passwords and keys by default
- Search for the web services contained in the installed plugins (setting, disabled by default), without running their code
- Actions on the checked services: export, copy to the active profile, and deletion from the profiles in read/write mode (setting), after a backup
- Services used in the projects: number and list of the projects that use each service, among the recent projects and the folders chosen (setting, disabled by default)
- The last scan is saved in the folder of the active profile
- Passwords and keys contained in the URLs are hidden by default (setting)
- Setting to also scan the profiles of the other users of the computer
- Online help opened from the plugin menu, in the language of QGIS
- The plugin menu is now in the Plugins menu, with its icon
