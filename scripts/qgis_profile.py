#! python3  # noqa: E265

"""Create a QGIS user profile that contains only WebSerMan, to test it.

The plugin is linked to this working tree: QGIS runs the code being edited. Where
symbolic links are refused, as on Windows without the developer mode, it is copied.

An existing profile is never changed unless --force is given, and the "default" one never
is. Only the standard library is used: the script runs with Python 3.10 or later, outside
QGIS.

Usage from the repo root folder:

.. code-block:: bash

    # beside the profiles of the user
    python scripts/qgis_profile.py
    qgis --profile WebSerMan

    # in a throw-away folder, for QGIS 4, in French
    python scripts/qgis_profile.py --qgis 4 --root /tmp/qgis-test --locale fr_FR
    qgis --profiles-path /tmp/qgis-test --profile WebSerMan
"""

# standard
import argparse
import os
import platform
import shutil
import sys
from pathlib import Path

# ############################################################################
# ########## Globals ###############
# ##################################

REPOSITORY: Path = Path(__file__).resolve().parent.parent

# never copied from the working tree
COPY_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")

# ############################################################################
# ########## Functions #############
# ##################################


def default_base(qgis_major: int) -> Path:
    """Get the folder that contains "profiles", as expected by ``--profiles-path``.

    :param qgis_major: 3 or 4
    :type qgis_major: int
    """
    folder = Path("QGIS") / f"QGIS{qgis_major}"
    if platform.system() == "Windows":
        return Path(os.environ["APPDATA"]) / folder
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Application Support" / folder
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home) / folder


def settings_file(profile: Path, qgis_major: int) -> Path:
    """Get the settings file of a profile.

    Qt names its folder after the domain of the organization on macOS.
    """
    folder = "qgis.org" if platform.system() == "Darwin" else "QGIS"
    return profile / folder / f"QGIS{qgis_major}.ini"


def find_plugin_package(path: Path = REPOSITORY) -> Path:
    """Get the folder of the plugin, which contains metadata.txt.

    :param path: root of the repository
    :type path: Path
    """
    packages = [metadata.parent for metadata in path.glob("*/metadata.txt")]
    if len(packages) != 1:
        sys.exit(f"One plugin expected in {path}, {len(packages)} found.")
    return packages[0]


def build_settings(locale: str | None, enabled: list[str]) -> str:
    """Write the settings read by QGIS when it starts. It adds the other ones itself.

    :param locale: language of the interface, such as "fr_FR", None for the system one
    :type locale: str | None
    :param enabled: folder names of the plugins to enable
    :type enabled: list[str]

    :return: content of the settings file
    :rtype: str
    """
    lines = []
    if locale:
        # the second one is used for the dates and numbers
        lines += ["[locale]", "overrideFlag=true"]
        lines += [f"userLocale={locale}", f"globalLocale={locale}", ""]
    lines += ["[PythonPlugins]", *(f"{name}=true" for name in enabled)]
    return "\n".join(lines) + "\n"


def install_plugin(profile: Path, link: bool) -> str:
    """Link or copy the plugin into a profile.

    :param profile: folder of the profile
    :type profile: Path
    :param link: link the working tree instead of copying it, if the system allows it
    :type link: bool

    :return: folder name of the plugin
    :rtype: str
    """
    package = find_plugin_package()
    target = profile / "python" / "plugins" / package.name
    target.parent.mkdir(parents=True)
    if link:
        try:
            target.symlink_to(package, target_is_directory=True)
            return package.name
        except OSError as err:
            print(f"Copied, since it can't be linked: {err}")
    shutil.copytree(package, target, ignore=COPY_IGNORE)
    return package.name


def make_profile(
    profile: Path, locale: str | None, versions: tuple[int, ...], link: bool
) -> None:
    """Create a profile with the plugin enabled.

    :param profile: folder of the profile, which must not exist
    :type profile: Path
    :param locale: language of the interface, None for the system one
    :type locale: str | None
    :param versions: major versions of QGIS that will open it: each has its own settings
    :type versions: tuple[int, ...]
    :param link: see install_plugin()
    :type link: bool
    """
    settings = build_settings(locale, [install_plugin(profile, link)])
    for version in versions:
        file = settings_file(profile, version)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(settings, encoding="utf-8")


def main() -> None:
    """Create the profile described by the command line."""
    parser = argparse.ArgumentParser(
        description="Create a QGIS profile that contains only WebSerMan."
    )
    parser.add_argument("--name", default="WebSerMan", help="name of the profile")
    parser.add_argument("--qgis", type=int, choices=(3, 4), default=3)
    parser.add_argument(
        "--root",
        type=Path,
        help="folder for --profiles-path (default: the usual one of QGIS)",
    )
    parser.add_argument("--locale", help='language, such as "fr_FR" (default: system)')
    parser.add_argument("--copy", action="store_true", help="copy instead of linking")
    parser.add_argument("--force", action="store_true", help="replace the profile")
    args = parser.parse_args()

    if args.name == "default":
        sys.exit('The "default" profile is never changed.')
    base = args.root.expanduser().resolve() if args.root else default_base(args.qgis)
    profile = base / "profiles" / args.name
    if profile.exists():
        if not args.force:
            sys.exit(f"This profile already exists, see --force: {profile}")
        # the link to the working tree is removed, not followed
        shutil.rmtree(profile)
    make_profile(profile, args.locale, (args.qgis,), link=not args.copy)

    print(f"Profile created: {profile}")
    paths = f'--profiles-path "{base}" ' if args.root else ""
    print(f"Start QGIS with: {paths}--profile {args.name}")


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    main()
