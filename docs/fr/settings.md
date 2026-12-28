# Paramètres

Ouvrez les paramètres avec le menu **Extensions > WebSerMan > Paramètres**. Ils sont aussi une page des options de QGIS (**Préférences > Options...**).

| Élément | Rôle |
| :--- | :--- |
| Scanner aussi les profils QGIS des autres utilisateurs de cet ordinateur | Étend le [scan](scan.md) aux autres comptes utilisateurs, dans la limite des fichiers que votre compte a le droit de lire. Désactivé par défaut. |
| Aide | Ouvre cette documentation. |
| Signaler un problème | Ouvre un formulaire de rapport de bug, prérempli avec les versions du système, de QGIS et de l'extension. |
| Mode débogage | Écrit des messages détaillés dans le journal de QGIS. Désactivé par défaut. |
| Rétablir les paramètres par défaut | Restaure les valeurs par défaut. |

## Variables d'environnement

Un administrateur peut imposer un paramètre avec une variable d'environnement, prioritaire sur la page de paramètres :

| Paramètre | Variable | Valeur par défaut |
| :--- | :--- | :--- |
| Scan des autres utilisateurs | `QGIS_WEBSERMAN_SCAN_OTHER_USERS` | `false` |
| Mode débogage | `QGIS_WEBSERMAN_DEBUG_MODE` | `false` |
