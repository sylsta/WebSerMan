# Catalogue des services web

Ouvrez le panneau avec le menu **Extensions > WebSerMan > Catalogue des services web**. Le menu ouvre aussi les paramètres et cette aide en ligne.

![Menu Extensions > WebSerMan](img/menu.png){ width="700" }

La première fois, le panneau propose de scanner les profils QGIS. Il affiche ensuite le résultat du dernier scan, avec sa date. **Scanner** relit les profils.

![Panneau avant le premier scan](img/first-scan.png){ width="480" }

![QGIS avec le panneau du catalogue, un service étant sélectionné](img/catalog.png){ width="900" }

Chaque service apparaît une seule fois : les connexions du même type vers la même adresse, dans plusieurs profils ou à la fois dans QGIS 3 et QGIS 4, sont fusionnées.

![Panneau avec la recherche geopf, groupé par profil](img/filters.png){ width="480" }

| Élément | Rôle |
| :--- | :--- |
| Recherche | Garde les services dont le nom, le serveur ou l'URL contient le texte. |
| Type, Profil | Gardent les services d'un type ou d'un profil. |
| Grouper par | Groupe la liste par serveur, type ou profil. |
| Détail | Affiche l'URL du service sélectionné et les profils où il se trouve, avec son nom dans chacun. |
| Copier l'URL | Copie l'URL telle qu'affichée. |
| Exporter | Enregistre les services affichés dans la liste, filtres compris, dans un fichier CSV ou Markdown. |
| Paramètres (clé) | Ouvre les [paramètres](settings.md). |

![Service dont le mot de passe et la clé sont masqués dans l'URL](img/secrets.png){ width="480" }

!!! note
    Les mots de passe et clés sont remplacés par `***` dans le panneau, dans l'URL copiée et dans les exports, mais pas dans le [fichier du dernier scan](#fichier-du-dernier-scan). Pour obtenir les URL complètes, désactivez cette option dans les [paramètres](settings.md).

## Profils scannés

Le scan porte sur tous les profils QGIS 3 et QGIS 4 de l'utilisateur courant de l'ordinateur, pas seulement sur le profil actif. Si QGIS a été lancé avec un autre dossier de profils, ce dossier est scanné aussi. Les connexions des profils sont seulement lues, jamais modifiées.

Les profils des autres utilisateurs de l'ordinateur peuvent aussi être scannés : voir les [paramètres](settings.md). Le bas du panneau signale les dossiers que votre compte n'a pas le droit de lire.

## Fichier du dernier scan

Le résultat du scan est enregistré dans le dossier du profil actif (**Préférences > Profils utilisateurs > Ouvrir le dossier du profil actif**), dans le fichier `WebSerMan/scan.xml`. Il est conservé quand l'extension est mise à jour ou désinstallée.

!!! warning "Attention"
    Ce fichier contient les URL complètes, avec leurs mots de passe et clés. Sous Linux et macOS, seul votre compte peut le lire. Sous Windows, il a les droits d'accès du dossier du profil. Ne le partagez pas.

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
