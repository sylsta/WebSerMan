# Roadmap

What remains to be done, without dates. What is done is in the [CHANGELOG](CHANGELOG.md).

## Before the first version (0.1.0)

Decided:

- [ ] Check the plugin on Windows and macOS: it has only been tested on Linux
- [ ] Create the `dev` branch, for the version that follows the one of `main`

To confirm:

- [ ] Try the archive in a real folder synchronized by Nextcloud, between two computers: it has only been tested with simulated ones
- [ ] Check the test of the services with real servers: it has only been tested with simulated ones
- [ ] Try the search in the plugins on the most used ones of plugins.qgis.org, such as QuickMapServices
- [ ] Choose the compatibility badge of the README: QGIS 3.0, or 3.44 which is the real minimum version

## Later

Decided:

- [ ] GitLab mirror of the repository

## Ideas to validate

Nothing here is decided.

- Common list of services, shared with a team: the archive only shares what disappeared
- Services used in the projects: read the `.qgz` and `.qgs` files of a folder, to know which services are really used and which projects a broken service affects
- Replace a URL everywhere, when a server changes its address, with a preview and a backup
- Compare two profiles, and copy the missing connections
- Display the layers of a service (WMS, WFS...), then add the ones chosen to the project
- Dedicated readers for the plugins that contain a catalog, such as QuickMapServices: exact names, fewer omissions
- Test of the services with the authentication saved by QGIS, only for the active profile
- `changelog` and `upload` commands in the Makefile: their scripts have to be provided
- Replacement of the Material for MkDocs theme, before the end of its maintenance
- Report to QGIS that the import of WMS and WCS connections loses the user name and the password
