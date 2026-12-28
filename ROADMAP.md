# Roadmap

What remains to be done, without dates. What is done is in the [CHANGELOG](CHANGELOG.md).

## Before the first version (0.1.0)

Decided:

- [ ] Check the plugin on Windows and macOS: it has only been tested on Linux
- [ ] Create the `dev` branch, for the version that follows the one of `main`

To confirm:

- [ ] Check the test of the services with real servers: it has only been tested with simulated ones
- [ ] Try the search in the plugins on the most used ones of plugins.qgis.org, such as QuickMapServices
- [ ] Choose the compatibility badge of the README: QGIS 3.0, or 3.44 which is the real minimum version

## Later

Decided:

- [ ] GitLab mirror of the repository

## Ideas to validate

Nothing here is decided.

- "Add to the project" for the types that contain several layers (WMS, WFS...), after choosing one
- Dedicated readers for the plugins that contain a catalog, such as QuickMapServices: exact names, fewer omissions
- Test of the services with the authentication saved by QGIS, only for the active profile
- `changelog` and `upload` commands in the Makefile: their scripts have to be provided
- Replacement of the Material for MkDocs theme, before the end of its maintenance
- Report to QGIS that the import of WMS and WCS connections loses the user name and the password
