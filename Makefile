# WebSerMan - development tasks, on Linux and macOS.
# Run "make help" for the list of targets.

PLUGIN       := WebSerMan
PYTHON       ?= python3
# On Debian and Ubuntu: packages pyqt5-dev-tools and qttools5-dev-tools. The .qm files are
# the same for Qt5 and Qt6.
PYLUPDATE    ?= pylupdate5
LRELEASE     ?= lrelease
I18N         := $(PLUGIN)/resources/i18n
VERSION      := $(shell sed -n 's/^version=//p' $(PLUGIN)/metadata.txt)
ZIP          := dist/$(PLUGIN)-$(VERSION).zip

# Major version of QGIS, for "deploy", "dev" and "profile": make dev QGIS=4
QGIS         ?= 3
ifeq ($(shell uname),Darwin)
QGIS_DATA    := $(HOME)/Library/Application Support/QGIS
else
QGIS_DATA    := $(HOME)/.local/share/QGIS
endif
# Plugins folder used by "deploy" and "dev": the one of the default profile
QGIS_PLUGINS ?= $(QGIS_DATA)/QGIS$(QGIS)/profiles/default/python/plugins

.PHONY: help install-dev lint format test test-qgis i18n-update i18n-compile i18n-reset \
        docs docs-serve zip deploy dev profile screenshots screenshots-docs clean

help:
	@echo "install-dev       install the development tools and the pre-commit hooks"
	@echo "lint              check the code (black, isort, flake8)"
	@echo "format            format the code (isort, black)"
	@echo "test              unit tests (QGIS not needed)"
	@echo "test-qgis         QGIS tests (with the Python of QGIS)"
	@echo "i18n-update       update the .ts files from the code ($(PYLUPDATE))"
	@echo "i18n-compile      compile the .ts files into .qm ($(LRELEASE))"
	@echo "i18n-reset        put the translations back as committed"
	@echo "docs              build the documentation into site/"
	@echo "docs-serve        preview the documentation"
	@echo "zip               zip the working tree into dist/, to test it"
	@echo "deploy            install this zip into QGIS_PLUGINS"
	@echo "dev               link the working tree into QGIS_PLUGINS"
	@echo "profile           create the QGIS profile \"WebSerMan\", linked to the working tree"
	@echo "screenshots       take the screenshots in QGIS, into screenshots/"
	@echo "screenshots-docs  copy these screenshots to the documentation"
	@echo "clean             delete the generated files"
	@echo
	@echo "QGIS=$(QGIS)"
	@echo "QGIS_PLUGINS=$(QGIS_PLUGINS)"

install-dev:
	$(PYTHON) -m pip install -U -r requirements/development.txt \
		-r requirements/testing.txt -r requirements/documentation.txt
	pre-commit install

# -- Code --------------------------------------------------------------------

# same rules as .pre-commit-config.yaml
lint:
	$(PYTHON) -m black --check --target-version py310 .
	$(PYTHON) -m isort --check-only --profile black .
	$(PYTHON) -m flake8 $(PLUGIN) \
		--select=E9,F63,F7,F82,QGS101,QGS102,QGS103,QGS104,QGS106

format:
	$(PYTHON) -m isort --profile black .
	$(PYTHON) -m black --target-version py310 .

test:
	$(PYTHON) -m pytest -p no:qgis tests/unit

test-qgis:
	QT_QPA_PLATFORM=offscreen $(PYTHON) -m pytest tests/qgis

# -- Translations: the .ts and .qm files are both tracked by git --------------

i18n-update:
	$(PYTHON) scripts/generate_translation_profile.py
	$(PYLUPDATE) -noobsolete $(I18N)/plugin_translation.pro
	@echo "Translate the new texts in $(I18N), then run: make i18n-compile"

i18n-compile:
	$(LRELEASE) $(I18N)/*.ts

# "git am" refuses the patches that change a modified file. The changes that are not
# committed are lost.
i18n-reset:
	git checkout -- $(I18N)

# -- Documentation -------------------------------------------------------------

docs:
	mkdocs build --strict

docs-serve:
	mkdocs serve

# QGIS starts once per language, on a throw-away profile with invented services. Examples:
#   make screenshots SCREENSHOTS_ARGS="--hidden"
#   make screenshots SCREENSHOTS_ARGS="--lang fr --only catalog --qgis /usr/bin/qgis4"
SCREENSHOTS_ARGS ?=
screenshots:
	$(PYTHON) scripts/screenshots.py $(SCREENSHOTS_ARGS)

# once checked
screenshots-docs:
	$(PYTHON) scripts/screenshots.py --docs

# -- Installation in QGIS ------------------------------------------------------

# For tests only: the published zip is built by GitHub from a tag, see PUBLISHING.md
zip:
	rm -rf build
	mkdir -p build dist
	cp -R $(PLUGIN) build/
	cp LICENSE build/$(PLUGIN)/
	find build -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -f build/$(PLUGIN)/resources/i18n/*.ts build/$(PLUGIN)/resources/i18n/*.pro
	rm -f $(ZIP)
	cd build && zip -qr ../$(ZIP) $(PLUGIN)
	@echo "$(ZIP)"

# replaces the installed plugin, or the link created by "dev"
deploy: zip
	mkdir -p "$(QGIS_PLUGINS)"
	rm -rf "$(QGIS_PLUGINS)/$(PLUGIN)"
	unzip -q $(ZIP) -d "$(QGIS_PLUGINS)"

# QGIS runs the working tree: reload the plugin after a change
dev:
	mkdir -p "$(QGIS_PLUGINS)"
	@if [ -e "$(QGIS_PLUGINS)/$(PLUGIN)" ] && [ ! -L "$(QGIS_PLUGINS)/$(PLUGIN)" ]; then \
		echo "The plugin is already installed, uninstall it first:"; \
		echo "$(QGIS_PLUGINS)/$(PLUGIN)"; \
		exit 1; \
	fi
	ln -sfn "$(CURDIR)/$(PLUGIN)" "$(QGIS_PLUGINS)/$(PLUGIN)"

# Example: make profile QGIS=4 PROFILE_ARGS="--locale fr_FR --force"
PROFILE_ARGS ?=
profile:
	$(PYTHON) scripts/qgis_profile.py --qgis $(QGIS) $(PROFILE_ARGS)

# ------------------------------------------------------------------------------

# screenshots/ is kept
clean:
	rm -rf build dist site junit htmlcov .pytest_cache .ruff_cache
	rm -f .coverage coverage.xml dev_flake8_report.txt
	find $(PLUGIN) scripts tests -name __pycache__ -type d -prune -exec rm -rf {} +
