# Roadmap

What remains to be done, without dates. What is done is in the [CHANGELOG](CHANGELOG.md).

## Before the first version (0.1.0)

Decided:

- [ ] Check the plugin on Windows and macOS: it has only been tested on Linux
- [ ] Try the archive in a real folder synchronized by Nextcloud, between two computers: it has only been tested with simulated ones
- [ ] Check on Windows and macOS that the projects that a cloud service did not download are ignored, without starting their download
- [ ] Create the `dev` branch, for the version that follows the one of `main`

To confirm:

- [ ] Check the test of the services with real servers: it has only been tested with simulated ones
- [ ] Add layers to the project from real servers: it has only been tested with a simulated one, and with recorded replies of real ones
- [ ] Try the search in the plugins on the most used ones of plugins.qgis.org, such as QuickMapServices

## Later

Decided:

- [ ] GitLab mirror of the repository
- [ ] Add the layers of the WCS and SensorThings services to the project, and the 3D scenes

## Ideas to validate

Nothing here is decided.

- Common list of services, shared with a team: the archive only shares what disappeared
- Replace a URL everywhere, when a server changes its address, with a preview and a backup
- Compare two profiles, and copy the missing connections
- Dedicated readers for the plugins that contain a catalog, such as QuickMapServices: exact names, fewer omissions
- Test of the services with the authentication saved by QGIS, only for the active profile
- `changelog` and `upload` commands in the Makefile: their scripts have to be provided
- Replacement of the Material for MkDocs theme, before the end of its maintenance
- Report to QGIS that the import of WMS and WCS connections loses the user name and the password
