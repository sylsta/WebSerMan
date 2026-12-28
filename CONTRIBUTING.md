# Contributing

## Branches and versions

- `main`: version published or about to be published. Bug fixes only.
- `dev`: next version. New features.
- Version numbers are `X.Y.Z`: `Y` changes for new features, `Z` for bug fixes. On `dev`, the version in `metadata.txt` is `X.Y.dev`.
- After each fix on `main`, merge `main` into `dev`.
- `dev` is merged into `main` only once the version of `main` is published.

## Rules

- The plugin must work from QGIS 3.44 (Qt5) to QGIS 4.99 (Qt6): import Qt from `qgis.PyQt` and write enumerations in full (`Qgis.MessageLevel.Info`).
- The plugin must work on Linux, macOS and Windows: build the paths with `pathlib`, and check what differs between systems in the sources of QGIS and Qt.
- Comment the code in detail, in English.
- User interface texts are written in English and translated into French in the same change.
- `metadata.txt` contains keys and values only, no comments.
- User documentation is updated in every language of the plugin.
- Never display or export a URL without `mask_secrets()`, unless the user disabled it in the settings.
- `CHANGELOG.md`: one short line per change visible to the user.
- `ROADMAP.md`: updated in the same change. It only lists what remains to be done, without dates, and separates what is decided from the ideas to validate.

## Structure

| Path | Content |
| :--- | :--- |
| `WebSerMan/` | The plugin, as installed in QGIS |
| `WebSerMan/WebSerMan_main.py` | Main class: menus, translation, load and unload |
| `WebSerMan/core/` | Search for the web services in the QGIS profiles, masking of the secrets, catalog and exports |
| `WebSerMan/gui/` | Panel, dialogs and forms |
| `WebSerMan/toolbelt/` | Log and settings helpers |
| `WebSerMan/resources/` | Icon and translations |
| `tests/unit/` | Tests that do not need QGIS |
| `tests/qgis/` | Tests that need QGIS |
| `docs/en/`, `docs/fr/` | User documentation |
| `Makefile` | Shortcuts for the development commands |
| `scripts/` | Translation profile, QGIS test profile, screenshots |

## Development environment

On Linux and macOS, the commands below also exist as `make` targets: `make help` lists them.

On Ubuntu, with QGIS installed:

```sh
python3 -m venv .venv --system-site-packages
source .venv/bin/activate
python -m pip install -U -r requirements/development.txt -r requirements/testing.txt
pre-commit install
```

Use a dedicated QGIS profile, where the plugin is linked to the repository and enabled:

```sh
# --qgis 4 for QGIS 4
python scripts/qgis_profile.py
qgis --profile WebSerMan
```

## Tests

```sh
# without QGIS
python -m pytest -p no:qgis tests/unit
# with QGIS
python -m pytest tests/qgis
```

## Translations

Requirements on Ubuntu: `sudo apt install pyqt5-dev-tools qttools5-dev-tools`.

```sh
# list the files to translate
python scripts/generate_translation_profile.py
# update the .ts files
pylupdate5 -noobsolete WebSerMan/resources/i18n/plugin_translation.pro
# translate by hand, with Qt Linguist or a text editor
linguist WebSerMan/resources/i18n/webserman_fr.ts
# compile
lrelease WebSerMan/resources/i18n/webserman_fr.ts
```

The `.ts` and `.qm` files are both tracked by git. To add a language, create an empty `webserman_xx.ts` first.

## Documentation

```sh
python -m pip install -U -r requirements/documentation.txt
mkdocs serve
```

If the documentation is translated into another language, add it to `mkdocs.yml` and to `TRANSLATIONS` in `WebSerMan/gui/online_help.py`.

### Screenshots

The screenshots are taken by a script, in every language of the plugin, on a throw-away QGIS profile with invented services. Take them again when the interface changes:

```sh
# into the "screenshots" folder. Add --hidden to use a virtual screen (Linux, needs xvfb)
python scripts/screenshots.py
# once checked: copy those shown by the pages, made lighter if pngquant is installed
python scripts/screenshots.py --docs
```

Or `make screenshots`, then `make screenshots-docs`.

To add one, add a method registered with `@shot` in `scripts/screenshots_qgis.py`, then show it in a page as `img/<name>.png`.
