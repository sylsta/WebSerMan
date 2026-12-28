# Catalogue des services web

Ouvrez le panneau avec le menu **Extensions > WebSerMan > Catalogue des services web**. Les profils QGIS sont lus à la première ouverture. **Scanner** les relit.

Le panneau liste les services de tous les profils concernés par le [scan](scan.md). Chaque service apparaît une seule fois : les connexions du même type vers la même adresse, dans plusieurs profils ou à la fois dans QGIS 3 et QGIS 4, sont fusionnées.

| Élément | Rôle |
| :--- | :--- |
| Recherche | Garde les services dont le nom, le serveur ou l'URL contient le texte. |
| Type, Profil | Gardent les services d'un type ou d'un profil. |
| Grouper par | Groupe la liste par serveur, type ou profil. |
| Détail | Affiche l'URL du service sélectionné et les profils où il se trouve, avec son nom dans chacun. |
| Copier l'URL | Copie l'URL telle qu'affichée. |
| Exporter | Enregistre les services affichés dans la liste, filtres compris, dans un fichier CSV ou Markdown. |
| Paramètres (clé) | Ouvre les [paramètres](settings.md). |

!!! note
    Les mots de passe et clés sont remplacés par `***` dans le panneau, dans l'URL copiée et dans les exports. Pour obtenir les URL complètes, désactivez cette option dans les [paramètres](settings.md).

Les profils sont seulement lus, jamais modifiés.
