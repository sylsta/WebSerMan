# Catalogue des services web

Ouvrez et fermez le panneau avec le bouton WebSerMan de la barre d'outils **Extensions**, ou avec le menu **Extensions > WebSerMan > Catalogue des services web**. Le menu ouvre aussi les paramètres et cette aide en ligne.

![Menu Extensions > WebSerMan](img/menu.png){ width="700" }

La première fois, le panneau propose de scanner les profils QGIS. **Scanner et tester** envoie aussi une requête à chaque service trouvé, pour savoir s'il répond. **Scanner sans tester** ne fait que lire les fichiers de votre ordinateur. Le panneau affiche ensuite le résultat du dernier scan, avec sa date.

![Panneau avant le premier scan](img/first-scan.png){ width="480" }

![QGIS avec le panneau du catalogue, un service étant sélectionné](img/catalog.png){ width="900" }

Chaque service apparaît une seule fois : les connexions du même type vers la même adresse, dans plusieurs profils ou à la fois dans QGIS 3 et QGIS 4, sont fusionnées.

![Panneau avec la recherche geopf et un filtre sur le type, groupé par profil](img/filters.png){ width="480" }

| Élément | Rôle |
| :--- | :--- |
| Actualiser | Relit les profils, puis teste les services affichés dans la liste, voir [état des services](#etat-des-services). Sa flèche donne accès à chaque partie seule : **Relire les profils seulement**, sans utiliser le réseau, ou **Tester seulement**. |
| Recherche | Garde les services dont le nom, le serveur ou l'URL contient le texte. |
| Filtres | Affiche ou masque les listes de filtres ci-dessous. Le nombre de filtres actifs est affiché sur le bouton, et leurs valeurs dans son infobulle. Les filtres ne sont pas conservés à la fermeture de QGIS. |
| Réinitialiser | Affiché si une recherche ou un filtre est actif : les efface tous. |
| Type, Profil | Gardent les services d'un type ou d'un profil. **Profil actif** est celui que QGIS utilise en ce moment. |
| Source | Affiché si la recherche dans les [extensions](#services-des-extensions) ou dans les [projets](#services-utilises-dans-les-projets) est activée : garde les services des connexions, ceux des extensions, les URL des extensions à vérifier, ou les services présents seulement dans des projets. |
| Projets | Affiché si la [recherche dans les projets](#services-utilises-dans-les-projets) est activée : garde les services utilisés dans des projets, peut-être utilisés, ou présents dans aucun des projets lus. |
| État | Garde les services disponibles, en erreur, non testés... Actif une fois que des services ont été testés. Les services en cours de test restent dans la liste jusqu'à la fin du test. |
| Grouper par | Groupe la liste par serveur, type, profil, ou extension si la recherche dans les extensions est activée. **Aucun** affiche une seule liste, sans groupes. |
| Titres des colonnes | Un clic trie les services selon cette colonne, dans chaque groupe, un autre clic inverse l'ordre. Le bord d'un titre change la largeur de sa colonne, et **Service** prend la place restante. L'infobulle d'un service affiche son nom complet et son URL. |
| Nombre | Nombre de connexions vers le service, dans tous les profils, même si la liste est filtrée. Chaque version d'une extension qui contient le service compte aussi pour une. |
| Cases | Cochent des services, pour les [actions sur les services cochés](#services-coches). La case d'un groupe coche tous ses services. Ils restent cochés quand la liste est filtrée, triée ou groupée autrement, jusqu'à la fermeture de QGIS. |
| Détail | Affiche l'URL du service sélectionné et les profils où il se trouve, avec son nom dans chacun. |
| Copier l'URL | Copie l'URL telle qu'affichée. |
| Exporter | Enregistre les services cochés dans un fichier CSV ou Markdown, ou dans les [fichiers XML de QGIS](#importer-les-services-dans-un-autre-qgis), ou tous ceux affichés dans la liste si aucun n'est coché. |
| Dernière ligne | Nombre de services affichés et date du scan. Son infobulle affiche le nombre de connexions et de profils, et les fichiers qui n'ont pas pu être lus. |
| Paramètres (clé) | Ouvre les [paramètres](settings.md). |
| Aide (livre) | Ouvre cette aide en ligne. |

Les colonnes, le tri, le groupement et l'affichage des filtres sont conservés d'une session à l'autre, dans le profil actif.

![Service dont le mot de passe et la clé sont masqués dans l'URL](img/secrets.png){ width="480" }

!!! note
    Les mots de passe et clés sont remplacés par `***` dans le panneau, dans l'URL copiée et dans les exports, mais pas dans le [fichier du dernier scan](#fichier-du-dernier-scan). Pour obtenir les URL complètes, désactivez cette option dans les [paramètres](settings.md).

## État des services

**Actualiser** envoie une requête à chaque service affiché dans la liste, filtres compris. **Tester seulement**, dans sa flèche, teste les services cochés, ou tous ceux affichés si aucun n'est coché. La colonne **État** se remplit au fil des réponses des serveurs, et QGIS reste utilisable pendant ce temps. **Arrêter** interrompt le test. Rien n'est testé sans votre clic, et les états sont oubliés à la fermeture de QGIS.

| État | Signification |
| :--- | :--- |
| Disponible | Le service répond comme prévu. |
| Accès refusé | Le serveur répond, mais demande un identifiant, un mot de passe ou une clé, ou refuse celui de l'URL. |
| Tuile introuvable | Le serveur répond, mais n'a pas la tuile testée, au niveau de zoom 1. C'est normal pour un service qui ne couvre qu'une région. |
| Réponse inattendue | Le serveur répond autre chose que le service, par exemple une page web. |
| Erreur | Le serveur ou le service signale une erreur, avec son code : 404 si l'adresse n'existe plus. |
| Serveur introuvable, Connexion refusée, Erreur réseau | Le serveur n'est pas joignable. Vérifiez aussi votre propre connexion. |
| Pas de réponse | Le serveur est resté silencieux pendant 15 secondes. |
| Certificat invalide | La connexion sécurisée au serveur a échoué. |
| Non testable | Fichier local. |

!!! note
    Le test utilise les URL complètes, avec leurs mots de passe et clés, mais pas l'authentification enregistrée par QGIS à côté de l'URL : un service protégé qui fonctionne dans QGIS peut être affiché « Accès refusé ».

## Services cochés

![Panneau avec deux services cochés, en mode lecture/écriture](img/checked.png){ width="480" }

Les actions portent sur tous les services cochés, même ceux masqués par les filtres : leur nombre est affiché au-dessus de la liste, par exemple « Cochés : 5 (2 masqués) ». Les deux derniers boutons cochent tous les services affichés dans la liste et décochent tous les services, y compris les masqués.

### Ajouter à mon profil

**Ajouter à mon profil** copie les connexions dans le profil actif, avec leurs options, leur identifiant et leur mot de passe. Celles qu'il contient déjà sont ignorées, et aucune n'est remplacée : « Plan » devient « Plan (2) » si le nom est déjà pris.

!!! note
    Une authentification enregistrée par QGIS (configuration d'authentification) se trouve dans une base chiffrée propre à chaque profil : elle ne peut pas être copiée. La connexion est alors ajoutée sans elle, et un message liste les connexions à compléter.

### Supprimer

Les profils sont en lecture seule par défaut. Pour afficher le bouton **Supprimer...**, activez le mode lecture/écriture dans les [paramètres](settings.md).

![Confirmation d'une suppression](img/delete.png){ width="700" }

Une fenêtre liste chaque connexion avec son profil : décochez celles à garder, puis confirmez. Celles des services masqués par les filtres sont en italique. Avant toute suppression, le fichier de réglages de chaque profil concerné et le fichier du dernier scan sont copiés dans un dossier daté, dans `WebSerMan/backups` dans le dossier du profil actif. Si la sauvegarde échoue, rien n'est supprimé.

Si l'un de ces profils est ouvert dans une autre fenêtre QGIS, fermez d'abord cette fenêtre. Les profils des autres utilisateurs de l'ordinateur ne sont jamais modifiés.

Si la [recherche dans les projets](#services-utilises-dans-les-projets) est activée, la fenêtre nomme les projets qui utilisent les services. Un projet garde sa propre copie de l'adresse : supprimer la connexion ne le modifie pas.

Les connexions supprimées sont aussi ajoutées aux [archives](#archives), qui permettent de les remettre une par une. Pour restaurer un profil entier, fermez QGIS, puis remplacez son fichier de réglages par la copie. Le fichier `origins.txt` de la sauvegarde indique son emplacement.

!!! warning "Attention"
    Les sauvegardes contiennent des mots de passe et des clés, comme les fichiers d'origine. L'extension ne les supprime jamais : supprimez celles qui ne servent plus.

## Importer les services dans un autre QGIS

**Exporter > XML pour QGIS...** enregistre un fichier par type de service dans un dossier : `wms.xml`, `xyz.xml`, `vector-tile.xml`...

Dans l'autre QGIS, ouvrez le gestionnaire des sources de données (`Ctrl+L`), choisissez le type de service, puis le bouton **Charger** et le fichier. `metasearch.xml` se charge dans l'onglet **Services** de l'extension MetaSearch.

- Les mots de passe et clés suivent le [paramètre](settings.md) qui les masque. S'ils sont masqués, ils sont retirés des fichiers, et un message liste les connexions à compléter après l'import. S'ils sont affichés, les fichiers les contiennent : ne les diffusez pas.
- Les authentifications QGIS restent dans leur profil : le message liste les connexions concernées.
- QGIS perd le nom d'utilisateur et le mot de passe des connexions WMS et WCS pendant l'import : il faut les saisir de nouveau, même si le fichier les contient.

## Menu contextuel

Un clic droit agit sur la ligne cliquée, quels que soient les services cochés.

| Ligne | Actions |
| :--- | :--- |
| Service | Copier l'URL, tester, ajouter au projet, ajouter à mon profil, exporter, supprimer (en mode lecture/écriture). |
| Groupe | Cocher ou décocher tous ses services, les tester. |

![Menu contextuel d'un service](img/context-menu.png){ width="480" }

## Ajouter des couches au projet

Un service XYZ ou de tuiles vectorielles est une seule couche : **Ajouter au projet**, dans son [menu contextuel](#menu-contextuel), l'ajoute aussitôt. Pour les services WMS/WMTS, WFS/OGC API Features et ArcGIS REST, **Ajouter des couches au projet...** demande au serveur la liste de ses couches. Rien n'est ajouté à votre profil.

![Couches d'un service, dont deux sont cochées](img/layers.png){ width="620" }

Cochez les couches à ajouter, puis cliquez sur **Ajouter**. La recherche porte sur leur titre, leur nom et leur description. Les couches masquées par la recherche restent cochées. Les dossiers et services d'un serveur ArcGIS sont demandés quand vous les ouvrez : la recherche ne porte que sur ceux déjà ouverts.

| Option | Rôle |
| :--- | :--- |
| SCR | WMS/WMTS et WFS : SCR demandé au serveur. **Automatique** choisit celui du projet si le serveur le propose. Sinon, EPSG:3857, EPSG:4326 ou le premier pour les images, et le SCR des données pour le WFS. |
| Format d'image | WMS/WMTS : **Automatique** choisit celui de la connexion, sinon PNG si le serveur le propose. |
| Ouvrir comme | ArcGIS REST : entités, ou image dessinée par le serveur, pour les couches disponibles sous les deux formes. |
| Ne demander que les entités de l'emprise affichée | WFS/OGC API Features : évite de télécharger toute la couche. La valeur initiale est la dernière choisie dans la fenêtre de QGIS qui ajoute des couches WFS. |

Les services WCS, scènes 3D, SensorThings et STAC, ainsi que les catalogues, ne peuvent pas être ajoutés au projet depuis le panneau : ajoutez-les à votre profil, puis utilisez l'explorateur de QGIS.

!!! warning "Attention"
    Le projet contient l'URL complète et les options de la connexion. S'il y a parmi elles un mot de passe, une clé ou un en-tête HTTP, une confirmation est demandée : toute personne qui reçoit le fichier du projet pourra les lire.

!!! note
    Une authentification enregistrée par QGIS dans un autre profil n'est pas utilisable : la fenêtre le signale, et le serveur peut refuser l'accès. QGIS n'ouvre pas les entités d'un serveur ArcGIS dont l'URL contient une clé (`?token=...`).

## Profils scannés

Le scan porte sur tous les profils QGIS 3 et QGIS 4 de l'utilisateur courant de l'ordinateur, pas seulement sur le profil actif. Si QGIS a été lancé avec un autre dossier de profils, ce dossier est scanné aussi. Le scan ne fait que lire les profils.

Les profils des autres utilisateurs de l'ordinateur peuvent aussi être scannés : voir les [paramètres](settings.md). Le bas du panneau signale les dossiers que votre compte n'a pas le droit de lire.

## Services des extensions

Beaucoup d'extensions contiennent des adresses de services web. Pour les ajouter au catalogue, activez **Chercher aussi les services dans les extensions installées** dans les [paramètres](settings.md). L'option est désactivée par défaut.

![Services des extensions, groupés par extension](img/plugins.png){ width="480" }

Toutes les extensions des profils scannés sont lues, même celles qui sont désactivées. Leurs fichiers sont seulement lus : leur code n'est jamais exécuté, et rien n'y est modifié. La recherche se fait en arrière-plan, et **Arrêter** l'interrompt. Les extensions inchangées ne sont pas relues jusqu'à la fermeture de QGIS.

- Le détail d'un service indique l'extension, sa version, le fichier et la ligne.
- Ces services peuvent être testés, exportés et ajoutés à votre profil ou au projet, mais pas supprimés. Si un service a aussi des connexions, seules celles-ci peuvent être supprimées.
- Avant d'ajouter une URL qui contient un mot de passe ou une clé, une confirmation est demandée : la clé appartient probablement à l'auteur de l'extension.
- Le filtre **Source** affiche les **URL à vérifier**, masquées par défaut et non testées par **Actualiser** : adresses incomplètes que le code complète à l'exécution, serveurs locaux, ou adresses dont le type de service n'est pas certain.

!!! note
    La recherche reconnaît les formes habituelles d'adresses : `SERVICE=WMS`, `/wfs`, `{z}/{x}/{y}`, `/rest/services`... Elle ne voit ni les adresses téléchargées par une extension à l'exécution, ni la plupart de celles construites par son code. Les commentaires, la documentation, les tests et les fichiers de plus de 5 Mo sont ignorés.

## Services utilisés dans les projets

Pour savoir quels projets utilisent chaque service, activez **Rechercher les projets qui utilisent les services** dans les [paramètres](settings.md#services-utilises-dans-les-projets). L'option est désactivée par défaut.

![Services utilisés dans les projets, avec les projets du service sélectionné](img/projects.png){ width="620" }

Les projets lus sont les projets récents de chacun de vos profils QGIS, 20 par profil au plus par défaut dans QGIS, et ceux des dossiers que vous choisissez. Pour ajouter un dossier, utilisez les paramètres, ou **Ajouter un dossier de projets...** dans la flèche d'**Actualiser**. Les fichiers `.qgs` et `.qgz` sont seulement lus : ils ne sont ni ouverts dans QGIS, ni modifiés. La recherche se fait en arrière-plan, **Arrêter** l'interrompt, et les projets inchangés ne sont pas relus.

- La colonne **Projets** donne le nombre de projets qui utilisent le service. **1 ?** signifie peut-être utilisé : un projet utilise le même serveur et le même chemin, mais avec une autre clé, un autre paramètre `map`, ou `http` au lieu de `https`. Un tiret est affiché pour les catalogues (STAC, OGC CSW, OGC API - Records), car un projet ne dit pas de quel catalogue viennent ses couches.
- Le détail d'un service liste les projets, avec les couches concernées. Un **double-clic** sur un projet l'ouvre, après que QGIS a proposé d'enregistrer le projet en cours si nécessaire.
- Un service présent dans un projet mais dans aucune connexion est affiché aussi, avec un nombre de 0. Il peut être testé, exporté et ajouté à votre profil, mais pas supprimé.
- Si un dossier est indisponible, par exemple sur un disque débranché, le dernier contenu connu de ses projets est conservé, avec sa date.
- Rien n'est ajouté aux [archives](#archives) quand un projet est supprimé ou qu'un dossier est retiré des paramètres.

!!! warning "Attention"
    « Dans aucun des projets lus » ne veut pas dire « inutilisé » : le service peut servir dans un projet qui n'a pas été lu. Les projets enregistrés dans PostgreSQL ou dans un GeoPackage ne sont pas lus, ni les couches d'un projet intégrées dans un autre, ni les fichiers que Nextcloud, OneDrive ou iCloud n'ont pas téléchargés sur l'ordinateur. L'infobulle de la dernière ligne du panneau donne le nombre de projets lus et ignorés.

## Archives

Les services qui disparaissent sont conservés dans l'onglet **Archives** : ceux d'un profil supprimé, d'une extension supprimée ou mise à jour, ou d'une connexion supprimée. Le titre de l'onglet donne leur nombre.

![Onglet des archives, avec le détail d'un service](img/archive.png){ width="480" }

Chaque scan est comparé au précédent. Ce qui apparaît et disparaît entre deux scans n'est donc jamais vu : **actualisez** le catalogue de temps en temps. Les services supprimés avec WebSerMan sont archivés tout de suite.

Un service que le catalogue contient encore, dans un autre profil par exemple, est masqué : **Afficher aussi les services encore au catalogue** l'affiche. Un profil qui n'a pas pu être lu, ou une option que vous avez désactivée, n'archive rien. Les profils des autres utilisateurs de l'ordinateur, les URL à vérifier des extensions et les services présents seulement dans des projets ne sont pas archivés non plus.

| Action | Rôle |
| :--- | :--- |
| Exporter | Enregistre les services cochés, ou tous ceux affichés si aucun n'est coché, dans les [mêmes formats que le catalogue](#importer-les-services-dans-un-autre-qgis). |
| Effacer... | Efface définitivement les services cochés, après une confirmation. Rien d'autre ne les retire : les archives n'ont pas de limite de durée. |
| Ajouter à mon profil | Copie les services cochés dans le profil actif, avec leurs options. |
| Remettre en place | En mode lecture/écriture : remet les connexions cochées dans leur profil d'origine, s'il existe encore sur cet ordinateur, après une confirmation et une sauvegarde. Aucune n'est remplacée : « Plan » devient « Plan (2) » si le nom est déjà pris. |

Un clic droit applique les mêmes actions à la ligne cliquée.

!!! note
    Les authentifications de QGIS sont dans une base chiffrée de chaque profil : elles disparaissent avec lui.

### Dossier des archives

Par défaut, les archives sont dans le dossier `QGIS/WebSerMan`, à côté des dossiers `QGIS3` et `QGIS4` qui contiennent les profils. Elles sont communes à tous vos profils et ne sont pas supprimées avec eux. Un autre dossier peut être choisi dans les [paramètres](settings.md#archives), par exemple un dossier synchronisé par Nextcloud. Les archives sont alors déplacées, après une confirmation.

- **Plusieurs ordinateurs** : chacun écrit son propre fichier, et l'onglet les affiche tous ensemble. Saisissez le même nom d'utilisateur dans les paramètres de chaque ordinateur : vous pouvez alors effacer ce que chacun a archivé. Le service est masqué dès que le dossier est synchronisé, et ses données sont retirées du fichier de l'autre ordinateur à la prochaine ouverture du panneau sur celui-ci.
- **Plusieurs personnes** : chacun voit les services des autres et peut les copier, mais n'efface que les siens. Chaque personne doit avoir un nom d'utilisateur différent. Cela évite les erreurs, mais n'est pas une protection : toute personne qui peut écrire dans le dossier peut supprimer un fichier.
- **Dossier indisponible** : les nouveaux services attendent sur l'ordinateur, puis rejoignent le dossier à son retour.

!!! warning
    Dans le dossier par défaut, les archives contiennent les mots de passe et les clés, et seul votre compte peut les lire sous Linux et macOS. Dans un autre dossier, ils sont retirés, sauf si vous demandez à les conserver : un service dont le profil a été supprimé est alors à compléter, et un message liste ceux qui sont concernés.

## Fichier du dernier scan

Le résultat du scan est enregistré dans le dossier du profil actif (**Préférences > Profils utilisateurs > Ouvrir le dossier du profil actif**), dans le fichier `WebSerMan/scan.xml`. Il est conservé quand l'extension est mise à jour ou désinstallée.

!!! warning "Attention"
    Ce fichier contient les URL complètes, avec leurs mots de passe et clés, y compris celles des projets lus. Sous Linux et macOS, seul votre compte peut le lire. Sous Windows, il a les droits d'accès du dossier du profil. Ne le partagez pas.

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
