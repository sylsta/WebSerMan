# Web services catalog

Open the panel with the **Plugins > WebSerMan > Web services catalog** menu. The QGIS profiles are read the first time it is opened. **Scan** reads them again.

The panel lists the services of all the profiles covered by the [scan](scan.md). Each service appears once: the connections of the same type to the same address, in several profiles or in both QGIS 3 and QGIS 4, are merged.

| Item | Purpose |
| :--- | :--- |
| Search | Keeps the services whose name, server or URL contains the text. |
| Type, Profile | Keep the services of one type, or of one profile. |
| Group by | Groups the list by server, type or profile. |
| Details | Displays the URL of the selected service, and the profiles where it is, with its name in each one. |
| Copy URL | Copies the URL as displayed. |
| Export | Saves the services displayed in the list, with the filters applied, to a CSV or Markdown file. |
| Settings (wrench) | Opens the [settings](settings.md). |

!!! note
    Passwords and keys are replaced with `***` in the panel, the copied URL and the exports. To get the full URLs, disable this option in the [settings](settings.md).

The profiles are only read, never modified.
