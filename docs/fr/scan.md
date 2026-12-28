# Scanner les profils

Utilisez le menu **Extensions > WebSerMan > Scanner les profils**. La console Python de QGIS s'ouvre et liste, pour chaque profil, le type, le nom et l'URL des services web qui y sont enregistrés.

Le scan porte sur tous les profils QGIS 3 et QGIS 4 de l'utilisateur courant de l'ordinateur, pas seulement sur le profil actif. Si QGIS a été lancé avec un autre dossier de profils, ce dossier est scanné aussi. Les profils sont seulement lus, jamais modifiés.

Les profils des autres utilisateurs de l'ordinateur peuvent aussi être scannés : voir les [paramètres](settings.md). La console liste les dossiers que votre compte n'a pas le droit de lire.

Les mots de passe et clés contenus dans les URL sont remplacés par `***`, sauf si vous désactivez cette option dans les [paramètres](settings.md).

## Services listés

| Type | Origine dans QGIS |
| :--- | :--- |
| WMS/WMTS | Connexions WMS/WMTS |
| WFS/OGC API Features | Connexions WFS / OGC API - Features |
| WCS | Connexions WCS |
| SensorThings | Connexions SensorThings |
| OGC CSW, OGC API - Records | Catalogues de l'extension MetaSearch |
| XYZ | Connexions tuiles XYZ |
| Tuiles vectorielles | Connexions tuiles vectorielles |
| ArcGIS REST | Connexions serveurs ArcGIS REST |
| STAC | Connexions STAC |
| Scènes 3D | Connexions scènes (3D Tiles...) |
