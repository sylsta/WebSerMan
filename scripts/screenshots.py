#! python3  # noqa: E265

"""Take the screenshots of the user documentation in QGIS.

QGIS is started once per language of the plugin, on a throw-away profile, with this
working tree and invented services. The profiles of the user are neither read nor shown.
The pictures are taken by screenshots_qgis.py, which runs inside QGIS: this script
prepares the profile, waits, and tells what was taken.

Usage from the repo root folder:

.. code-block:: bash

    # every language, into the "screenshots" folder
    python scripts/screenshots.py
    # in a virtual screen (Linux, needs xvfb)
    python scripts/screenshots.py --hidden
    # only some pictures
    python scripts/screenshots.py --lang fr --only catalog settings
    # copy those shown by the pages into docs/<language>/img
    python scripts/screenshots.py --docs

Only the standard library is used: the script runs with Python 3.10 or later, outside
QGIS. With pngquant installed, the pictures of the documentation are about three times
lighter.
"""

# standard
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# project: next to this file
from qgis_profile import REPOSITORY, find_plugin_package, make_profile

# ############################################################################
# ########## Globals ###############
# ##################################

DOCS: Path = REPOSITORY / "docs"
# language of the source texts: it has no translation file
SOURCE_LANGUAGE: str = "en"
# locales of QGIS, where the language is not enough: format of the dates
LOCALES: dict[str, str] = {"en": "en_US", "fr": "fr_FR"}
PROFILE: str = "screenshots"
# what is passed to screenshots_qgis.py, in JSON
VARIABLE: str = "WEBSERMAN_SCREENSHOTS"

# ############################################################################
# ########## Functions #############
# ##################################


def list_languages() -> list[str]:
    """List the languages of the plugin. A new translation is found by itself."""
    files = find_plugin_package().glob("resources/i18n/*.ts")
    return sorted({SOURCE_LANGUAGE, *(file.stem.rsplit("_", 1)[1] for file in files)})


def copy_to_docs(taken: Path, languages: list[str]) -> bool:
    """Copy the pictures shown by the pages of the documentation.

    :param taken: folder of the pictures, with one subfolder per language
    :type taken: Path
    :param languages: languages to copy
    :type languages: list[str]

    :return: False if a picture is missing: nothing is copied then
    :rtype: bool
    """
    names = sorted(
        {
            f"{language}/img/{name}"
            for language in languages
            for page in (DOCS / language).glob("*.md")
            for name in re.findall(r"\(img/([\w-]+\.png)\)", page.read_text("utf-8"))
        }
    )
    sources = {name: taken / name.replace("/img/", "/") for name in names}
    missing = [str(source) for source in sources.values() if not source.is_file()]
    if missing:
        print("Nothing copied, pictures to take first:", *missing, sep="\n  ")
        return False

    for name, source in sources.items():
        target = DOCS / name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(source, target)
    if shutil.which("pngquant"):
        # its exit code is not 0 if a picture can't be made lighter: it is left as is
        subprocess.run(
            ["pngquant", "--force", "--ext", ".png", "--skip-if-larger", "--strip"]
            + ["--", *(str(DOCS / name) for name in names)],
            check=False,
        )
    else:
        print("pngquant is not installed: the pictures are copied as they are.")
    weight = sum((DOCS / name).stat().st_size for name in names) / 1000
    print(f"{len(names)} pictures copied to {DOCS}: {weight:.0f} kB")
    return True


def take(args: argparse.Namespace, language: str) -> bool:
    """Take the pictures in a language.

    :param args: command line
    :type args: argparse.Namespace
    :param language: language of the plugin
    :type language: str

    :return: False if a picture is missing
    :rtype: bool
    """
    out = args.out.expanduser().resolve() / language
    out.mkdir(parents=True, exist_ok=True)
    report_file = out / "report.json"
    report_file.unlink(missing_ok=True)
    log_file = out / "qgis.log"

    with tempfile.TemporaryDirectory(
        prefix="webserman-", ignore_cleanup_errors=True
    ) as folder:
        profile = Path(folder).resolve() / "profiles" / PROFILE
        # copied, not linked: QGIS writes nothing into the working tree
        make_profile(profile, LOCALES.get(language, language), (3, 4), link=False)

        command = [args.qgis, "--nologo", "--noversioncheck"]
        command += ["--profiles-path", folder, "--profile", PROFILE]
        command += ["--code", str(Path(__file__).with_name("screenshots_qgis.py"))]
        if args.hidden:
            width, height = (round(value * args.scale) + 100 for value in args.size)
            screen = f"-screen 0 {width}x{height}x24"
            command = ["xvfb-run", "-a", "-s", screen, *command]

        order = {
            "profile": str(profile),
            "data": str(Path(folder).resolve() / "data"),
            "out": str(out),
            "report": str(report_file),
            "language": language,
            "only": args.only,
            "size": args.size,
            "scale": args.scale,
        }
        environment = {**os.environ, VARIABLE: json.dumps(order)}
        environment["QT_SCALE_FACTOR"] = str(args.scale)
        # they would replace the profile or the plugin prepared here, or the settings
        for name in list(environment):
            if name.startswith(("QGIS_WEBSERMAN_", "QGIS_CUSTOM_CONFIG", "QGIS_PLUGI")):
                del environment[name]

        print(f"[{language}] QGIS is starting, leave its window alone...", flush=True)
        try:
            with log_file.open("wb") as log:
                subprocess.run(
                    command,
                    env=environment,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=args.timeout,
                    check=False,
                )
        except FileNotFoundError as err:
            sys.exit(f"Program not found: {err.filename} (see --qgis and --hidden)")
        except subprocess.TimeoutExpired:
            print(f"[{language}] stopped after {args.timeout} s")

    if not report_file.is_file():
        print(f"[{language}] no picture taken, see {log_file}")
        return False
    report = json.loads(report_file.read_text(encoding="utf-8"))
    for name in report["taken"]:
        print(f"  ok     {name}")
    for name, reason in report["failed"]:
        print(f"  FAILED {name}: {reason}")
    if report["failed"] or not report["finished"]:
        print(f"[{language}] incomplete, see {log_file}")
        return False
    report_file.unlink()
    log_file.unlink()
    print(f"[{language}] {len(report['taken'])} pictures in {out}")
    return True


def parse_size(text: str) -> list[int]:
    """Read a size such as "1200x800"."""
    width, height = text.lower().split("x")
    return [int(width), int(height)]


def main() -> int:
    """Take the pictures described by the command line."""
    languages = list_languages()
    parser = argparse.ArgumentParser(
        description="Take the screenshots of WebSerMan in QGIS, on a throw-away "
        "profile with invented services."
    )
    parser.add_argument("--lang", nargs="+", choices=languages, default=languages)
    parser.add_argument(
        "--out",
        type=Path,
        default=REPOSITORY / "screenshots",
        help="folder of the pictures, with one subfolder per language",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        default=[],
        metavar="WORD",
        help="only the pictures whose name contains one of these words",
    )
    parser.add_argument("--qgis", default="qgis", help="QGIS program to start")
    parser.add_argument(
        "--size", type=parse_size, default=[1200, 800], help="QGIS window (1200x800)"
    )
    parser.add_argument(
        "--scale", type=int, default=2, help="2 (default) for high density screens"
    )
    parser.add_argument(
        "--hidden", action="store_true", help="in a virtual screen (Linux, xvfb)"
    )
    parser.add_argument("--timeout", type=int, default=180, help="seconds per language")
    parser.add_argument(
        "--docs",
        action="store_true",
        help="take nothing: copy the pictures already taken to the documentation",
    )
    args = parser.parse_args()

    if args.docs:
        return 0 if copy_to_docs(args.out.expanduser(), args.lang) else 1
    return 0 if all([take(args, language) for language in args.lang]) else 1


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    sys.exit(main())
