# Paramètres

Ouvrez les paramètres avec le menu **Extensions > WebSerMan > Paramètres**. Ils sont aussi une page des options de QGIS (**Préférences > Options...**).

![Page WebSerMan dans les options de QGIS](img/settings.png){ width="700" }

| Élément | Rôle |
| :--- | :--- |
| Scanner aussi les profils QGIS des autres utilisateurs de cet ordinateur | Étend le [scan](catalog.md) aux autres comptes utilisateurs, dans la limite des fichiers que votre compte a le droit de lire. Désactivé par défaut. |
| Chercher aussi les services dans les extensions installées | Ajoute les [services des extensions](catalog.md#services-des-extensions) au catalogue. Désactivé par défaut. |
| Mode lecture/écriture : permettre de supprimer des connexions des profils | Ajoute le bouton [Supprimer...](catalog.md#supprimer) au catalogue. Désactivé par défaut : les profils sont alors en lecture seule, sauf pour les services que vous ajoutez au vôtre. |
| Masquer les mots de passe et clés contenus dans les URL | Remplace par `***` ce qui ressemble à un mot de passe ou à une clé : identifiants placés avant le nom du serveur, paramètres comme `apikey` ou `token`, et dossiers du chemin qui ressemblent à une clé. Des identifiants qui ne sont pas secrets peuvent aussi être masqués. Activé par défaut. |
| Aide | Ouvre cette documentation. |
| Signaler un problème | Ouvre un formulaire de rapport de bug, prérempli avec les versions du système, de QGIS et de l'extension. |
| Mode débogage | Écrit des messages détaillés dans le journal de QGIS. Désactivé par défaut. |
| Rétablir les paramètres par défaut | Restaure les valeurs par défaut. |

## Variables d'environnement

Un administrateur peut imposer un paramètre avec une variable d'environnement, prioritaire sur la page de paramètres :

| Paramètre | Variable | Valeur par défaut |
| :--- | :--- | :--- |
| Scan des autres utilisateurs | `QGIS_WEBSERMAN_SCAN_OTHER_USERS` | `false` |
| Recherche dans les extensions | `QGIS_WEBSERMAN_SCAN_PLUGINS` | `false` |
| Mode lecture/écriture | `QGIS_WEBSERMAN_ALLOW_DELETION` | `false` |
| Masquage des mots de passe et clés | `QGIS_WEBSERMAN_MASK_SECRETS` | `true` |
| Mode débogage | `QGIS_WEBSERMAN_DEBUG_MODE` | `false` |
