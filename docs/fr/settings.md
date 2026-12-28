# Paramètres

Ouvrez les paramètres avec le menu **Extensions > WebSerMan > Paramètres**. Ils sont aussi une page des options de QGIS (**Préférences > Options...**).

![Page WebSerMan dans les options de QGIS](img/settings.png){ width="700" }

| Élément | Rôle |
| :--- | :--- |
| Scanner aussi les profils QGIS des autres utilisateurs de cet ordinateur | Étend le [scan](catalog.md) aux autres comptes utilisateurs, dans la limite des fichiers que votre compte a le droit de lire. Désactivé par défaut. |
| Chercher aussi les services dans les extensions installées | Ajoute les [services des extensions](catalog.md#services-des-extensions) au catalogue. Désactivé par défaut. |
| Mode lecture/écriture : permettre de supprimer des connexions des profils et de les remettre | Ajoute le bouton [Supprimer...](catalog.md#supprimer) au catalogue, et le bouton **Remettre en place** aux [archives](catalog.md#archives). Désactivé par défaut : les profils sont alors en lecture seule, sauf pour les services que vous ajoutez au vôtre. |
| Masquer les mots de passe et clés contenus dans les URL | Remplace par `***` ce qui ressemble à un mot de passe ou à une clé : identifiants placés avant le nom du serveur, paramètres comme `apikey` ou `token`, et dossiers du chemin qui ressemblent à une clé. Des identifiants qui ne sont pas secrets peuvent aussi être masqués. Activé par défaut. |
| Archives des services disparus | Dossier, nom d'utilisateur et mots de passe des [archives](#archives). |
| Aide | Ouvre cette documentation. |
| Signaler un problème | Ouvre un formulaire de rapport de bug, prérempli avec les versions du système, de QGIS et de l'extension. |
| Mode débogage | Écrit des messages détaillés dans le journal de QGIS. Désactivé par défaut. |
| Rétablir les paramètres par défaut | Restaure les valeurs par défaut, sauf celles des archives. |

## Archives

Ces paramètres sont communs à tous les profils QGIS de l'ordinateur, comme les [archives](catalog.md#archives) elles-mêmes.

| Élément | Rôle |
| :--- | :--- |
| Dossier | Dossier des archives, qui peut être [synchronisé ou partagé](catalog.md#dossier-des-archives). Il doit exister. Vide pour le dossier par défaut. S'il change, les archives de cet ordinateur sont déplacées, après une confirmation. |
| Nom d'utilisateur | Nom sous lequel les services sont archivés, par défaut celui de votre compte utilisateur. Saisissez le même sur tous vos ordinateurs, et un nom différent de celui des autres personnes qui partagent le dossier. |
| Conserver les mots de passe, clés et en-têtes HTTP dans les archives | Activé dans le dossier par défaut, et désactivé dès qu'un autre dossier est choisi : vous pouvez le réactiver. Si vous le désactivez, ceux que les archives contiennent déjà sont retirés définitivement, après une confirmation. |

## Variables d'environnement

Un administrateur peut imposer un paramètre avec une variable d'environnement, prioritaire sur la page de paramètres :

| Paramètre | Variable | Valeur par défaut |
| :--- | :--- | :--- |
| Scan des autres utilisateurs | `QGIS_WEBSERMAN_SCAN_OTHER_USERS` | `false` |
| Recherche dans les extensions | `QGIS_WEBSERMAN_SCAN_PLUGINS` | `false` |
| Mode lecture/écriture | `QGIS_WEBSERMAN_ALLOW_DELETION` | `false` |
| Masquage des mots de passe et clés | `QGIS_WEBSERMAN_MASK_SECRETS` | `true` |
| Mode débogage | `QGIS_WEBSERMAN_DEBUG_MODE` | `false` |
