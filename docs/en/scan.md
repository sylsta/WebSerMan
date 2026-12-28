# Scan the profiles

Use the menu **Plugins > WebSerMan > Scan Profiles**. The QGIS Python console opens and lists, for each profile, the type, name and URL of the web services saved in it.

The scan covers all the QGIS 3 and QGIS 4 profiles of the current user of the computer, not only the active profile. If QGIS was started with another profiles folder, this folder is scanned too. Profiles are only read, never changed.

The profiles of the other users of the computer can be scanned too: see the [settings](settings.md). The console lists the folders that your account is not allowed to read.

The passwords and keys contained in the URLs are replaced by `***`, unless you disable this option in the [settings](settings.md).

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
