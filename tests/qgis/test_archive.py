#! python3  # noqa E265

"""Archive of the services that disappeared, in temporary folders.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_archive
"""

# standard library
import shutil
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# PyQGIS
from qgis.testing import unittest

# project
from WebSerMan.core import archive as module
from WebSerMan.core import archive_record as reasons
from WebSerMan.core.archive import (
    Archive,
    ArchiveError,
    ArchiveSettings,
    read_archive_settings,
    write_archive_settings,
)
from WebSerMan.core.archive_compare import (
    compare_connections,
    compare_sources,
    known_connections,
    known_sources,
)
from WebSerMan.core.archive_record import (
    ArchivedService,
    build_archive_entries,
    is_present,
    strip_secrets,
)
from WebSerMan.core.catalog import PluginSource, build_catalog
from WebSerMan.core.catalog_file import Catalog
from WebSerMan.core.plugin_scanner import PluginScan
from WebSerMan.core.profile_scanner import ScannedProfile, ScanResult, WebService

SEEN = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
URL = "https://bob:word@a.org/wms?apikey=abc"

# ############################################################################
# ########## Classes #############
# ################################


class ArchiveCase(unittest.TestCase):
    """Temporary folders, and several computers."""

    def setUp(self) -> None:
        """Create the default folder of a computer, and a shared one."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.shared = self.root / "shared"
        self.shared.mkdir()
        self.use("first")

    def use(self, computer: str) -> None:
        """Continue on another computer."""
        for name, value in (
            ("default_folder", self.root / computer),
            ("_machine", computer.encode()),
        ):
            patcher = patch.object(module, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def archive(self, owner: str = "Sy", keep: bool = True, shared: bool = True):
        """Archive of the current computer."""
        return Archive(ArchiveSettings(self.shared if shared else None, owner, keep))

    @staticmethod
    def record(name: str = "Ortho", seen: datetime = SEEN) -> ArchivedService:
        """Connection that disappeared."""
        return ArchivedService(
            "WMS/WMTS",
            name,
            URL,
            "QGIS3/work",
            "/p/work",
            seen,
            {
                "username": "bob",
                "password": "word",
                "dpi-mode": "7",
                "http-header": {"referer": "https://me.org", "X": "hidden!"},
            },
            reason=reasons.PROFILE_DELETED,
        )

    def names(self, archive: Archive) -> list[str]:
        """Names of the services displayed."""
        return sorted(record.name for record in archive.read().records)


class TestArchive(ArchiveCase):
    """Test the files of the archive."""

    def test_add(self) -> None:
        """Everything is kept, and a disappearance is only archived once."""
        archive = self.archive(shared=False)
        self.assertEqual(archive.add([self.record()]), 1)
        self.assertEqual(archive.path.stat().st_mode & 0o077, 0)
        (record,) = archive.read().records
        self.assertEqual(record.url, URL)
        self.assertEqual(record.options, self.record().options)
        self.assertEqual(record.reason, reasons.PROFILE_DELETED)
        self.assertEqual(record.owner, "Sy")
        # another profile notices it later, with an older or a newer scan
        self.assertEqual(archive.add([self.record()]), 0)
        # it came back, then disappeared again
        later = record.date + timedelta(days=1)
        self.assertEqual(archive.add([self.record(seen=later)]), 1)
        self.assertEqual(len(archive.read().records), 1)

    def test_erase(self) -> None:
        """What is erased does not come back because of an old scan."""
        archive = self.archive()
        archive.add([self.record(), self.record("Plan")])
        archive.erase([r for r in archive.read().records if r.name == "Ortho"])
        self.assertEqual(self.names(archive), ["Plan"])
        self.assertNotIn("Ortho", archive.path.read_text(encoding="utf-8"))
        self.assertEqual(archive.add([self.record()]), 0)
        self.assertEqual(self.names(archive), ["Plan"])
        later = datetime.now(timezone.utc) + timedelta(days=1)
        archive.add([self.record(seen=later)])
        # disappeared again: archived now, before the date of the last scan of this test
        self.assertIn("Ortho", archive.path.read_text(encoding="utf-8"))

    def test_without_secrets(self) -> None:
        """No password, key nor header is written, even if they were kept before."""
        self.archive().add([self.record()])
        archive = self.archive(keep=False)
        archive.synchronize()
        text = archive.path.read_text(encoding="utf-8")
        for secret in ("word", "abc", "hidden!"):
            self.assertNotIn(secret, text)
        (record,) = archive.read().records
        self.assertTrue(record.without_secrets)
        self.assertEqual(record.url, "https://bob@a.org/wms?apikey=")
        self.assertEqual(
            record.options,
            {
                "username": "bob",
                "dpi-mode": "7",
                "http-header": {"referer": "https://me.org"},
            },
        )
        # the disappearance is still recognized, and nothing more is removed
        self.assertEqual(archive.add([self.record()]), 0)
        archive.synchronize()
        self.assertEqual(archive.read().records, [record])
        # nothing to remove
        plain = ArchivedService("XYZ", "o", "https://o.org", "a", "b", SEEN)
        self.assertIs(strip_secrets(plain), plain)

    def test_unavailable_folder(self) -> None:
        """The changes wait in the default folder, then join the other one."""
        archive = self.archive()
        archive.add([self.record("before")])
        (before,) = archive.read().records
        hidden = self.root / "hidden"
        self.shared.rename(hidden)
        archive.add([self.record("during")])
        archive.erase([before])
        content = archive.read()
        self.assertFalse(content.available)
        self.assertEqual(self.names(archive), ["during"])
        # not created: the disk is not connected
        self.assertFalse(self.shared.exists())
        hidden.rename(self.shared)
        self.assertEqual(self.names(archive), ["during"])
        archive.synchronize()
        self.assertFalse(archive.pending_path.exists())
        self.assertEqual(self.names(archive), ["during"])

    def test_incomplete_file(self) -> None:
        """A file being synchronized is never overwritten."""
        archive = self.archive()
        archive.add([self.record("first")])
        content = archive.path.read_bytes()
        archive.path.write_bytes(content[:-20])
        archive.add([self.record("second")])
        self.assertEqual(archive.path.read_bytes(), content[:-20])
        self.assertEqual(archive.read().unread, [archive.path])
        self.assertEqual(self.names(archive), ["second"])
        archive.path.write_bytes(content)
        archive.synchronize()
        self.assertEqual(self.names(archive), ["first", "second"])

    def test_several_computers(self) -> None:
        """Each computer writes its file, and the owner erases from any of them."""
        first = self.archive()
        first.add([self.record(), self.record("Plan")])
        late_copy = first.path.read_bytes()
        self.use("second")
        second = self.archive(owner=" sy ")
        second.add([self.record()])
        self.assertEqual(self.names(second), ["Ortho", "Ortho", "Plan"])
        target = next(r for r in second.read().records if r.name == "Plan")
        self.assertEqual(second.erase([target]), 1)
        # the file of the other computer is not changed, but the service is hidden
        self.assertEqual(first.path.read_bytes(), late_copy)
        self.assertEqual(self.names(second), ["Ortho", "Ortho"])
        # really removed by the computer that archived it
        first.synchronize()
        self.assertNotIn("Plan", first.path.read_text(encoding="utf-8"))
        # an old copy of its file does not bring it back
        first.path.write_bytes(late_copy)
        self.assertEqual(self.names(first), ["Ortho", "Ortho"])
        # not even without the file of the computer that erased it
        first.synchronize()
        second.path.unlink()
        self.assertEqual(self.names(first), ["Ortho"])

    def test_other_owner(self) -> None:
        """The services of somebody else can be read, but not erased."""
        self.archive().add([self.record()])
        self.use("second")
        alex = self.archive("Alex")
        (record,) = alex.read().records
        self.assertFalse(alex.is_mine(record))
        self.assertEqual(alex.erase([record]), 0)
        # not even by a file made on purpose
        alex.add([self.record("mine")])
        path = alex.path
        erased = (
            f'<erased computer="{record.computer}" key="{record.key}" '
            'date="2099-01-01T00:00:00+00:00"/></archive>'
        )
        path.write_text(
            path.read_text(encoding="utf-8").replace("</archive>", erased),
            encoding="utf-8",
        )
        self.assertEqual(self.names(alex), ["Ortho", "mine"])

    def test_conflicted_copy(self) -> None:
        """The copies made by the synchronization are merged, then removed."""
        archive = self.archive()
        archive.add([self.record("first")])
        copy = self.shared / f"{archive.path.stem} (conflicted copy).xml"
        shutil.copy(archive.path, copy)
        archive.erase(archive.read().records)
        archive.add([self.record("second")])
        self.assertFalse(copy.exists())
        self.assertEqual(self.names(archive), ["second"])

    def test_move(self) -> None:
        """The archive follows the change of folder, without its keys if asked."""
        old = self.archive(shared=False)
        old.add([self.record(), self.record("Plan")])
        old.erase([r for r in old.read().records if r.name == "Plan"])
        new = self.archive(keep=False)
        self.assertTrue(new.move_from(old))
        self.assertFalse(old.path.exists())
        self.assertEqual(self.names(new), ["Ortho"])
        self.assertNotIn("hidden!", new.path.read_text(encoding="utf-8"))
        self.assertEqual(new.add([self.record("Plan")]), 0)

        # nothing is lost if the new folder is not available
        missing = Archive(ArchiveSettings(self.root / "missing", "Sy", True))
        with self.assertRaises(ArchiveError):
            missing.move_from(new)
        self.assertEqual(self.names(new), ["Ortho"])
        # the old one is not available
        self.assertFalse(new.move_from(missing))

    def test_computer(self) -> None:
        """The identifier of a computer does not change, even with its settings."""
        patch.stopall()
        with patch.object(module, "default_folder", return_value=self.root / "third"):
            computer = module.computer_id()
            write_archive_settings(ArchiveSettings(None, "Sy", True))
            self.assertEqual(module.computer_id(), computer)
        with patch.object(module, "default_folder", return_value=self.root / "fourth"):
            self.assertNotEqual(module.computer_id(), computer)

    def test_settings(self) -> None:
        """The settings are common to all the profiles."""
        settings = read_archive_settings()
        self.assertTrue(settings.is_default_folder and settings.keep_secrets)
        self.assertTrue(settings.owner)
        settings = ArchiveSettings(self.root / "é, è", "Zoé", False)
        write_archive_settings(settings)
        self.assertEqual(read_archive_settings(), settings)


class TestComparison(ArchiveCase):
    """Test what is considered as lost."""

    def setUp(self) -> None:
        """Create the folder of a profile."""
        super().setUp()
        self.profiles = self.root / "QGIS3" / "profiles"
        self.path = self.profiles / "work"
        self.path.mkdir(parents=True)

    def scan(self, *services: WebService, unreadable: bool = False) -> ScanResult:
        """Result of a scan of the profile."""
        files = [self.path / "QGIS3.ini"] if unreadable else []
        profile = ScannedProfile(
            "QGIS3",
            self.path,
            list(services),
            {service: {"url": service.url, "zmax": "9"} for service in services},
            files,
        )
        return ScanResult([profile])

    def compare(self, result: ScanResult):
        """Compare a scan with the one that contained two services."""
        before = self.scan(
            WebService("WMS/WMTS", "Ortho", URL),
            WebService("XYZ", "OSM", "https://b.org/{z}"),
        )
        catalog = Catalog(SEEN, build_catalog(before.profiles), 1)
        return compare_connections(known_connections(catalog), result)

    def test_connections(self) -> None:
        """Deleted, changed and renamed connections."""
        comparison = self.compare(
            self.scan(
                # the same URL under another name
                WebService("WMS/WMTS", "Photos", URL + "&service=WMS"),
                WebService("XYZ", "OSM", "https://c.org/{z}"),
            )
        )
        self.assertEqual(comparison.waiting, [])
        (lost,) = comparison.lost
        self.assertEqual((lost.name, lost.reason), ("OSM", reasons.CONNECTION_CHANGED))
        self.assertEqual((lost.options, lost.seen), ({"zmax": "9"}, SEEN))
        lost = self.compare(self.scan()).lost
        self.assertEqual({r.reason for r in lost}, {reasons.CONNECTION_DELETED})

    def test_uncertain(self) -> None:
        """Nothing is lost if the profile could not be read."""
        comparison = self.compare(self.scan(unreadable=True))
        self.assertEqual((comparison.lost, len(comparison.waiting)), ([], 2))
        # not scanned, but still there
        comparison = self.compare(ScanResult())
        self.assertEqual((comparison.lost, len(comparison.waiting)), ([], 2))
        # its disk is not connected
        shutil.rmtree(self.root / "QGIS3")
        comparison = self.compare(ScanResult())
        self.assertEqual((comparison.lost, len(comparison.waiting)), ([], 2))
        # compared again by the next scan
        self.path.mkdir(parents=True)
        catalog = Catalog(SEEN + timedelta(1), [], 1, waiting=comparison.waiting)
        lost = compare_connections(known_connections(catalog), self.scan()).lost
        self.assertEqual([record.seen for record in lost], [SEEN, SEEN])

    def test_deleted_profile(self) -> None:
        """The folder of the profile disappeared, but not the ones around it."""
        self.path.rmdir()
        lost = self.compare(ScanResult()).lost
        self.assertEqual({r.reason for r in lost}, {reasons.PROFILE_DELETED})
        denied = ScanResult(denied_paths=[self.profiles])
        self.assertEqual(self.compare(denied).lost, [])

    def test_plugins(self) -> None:
        """Deleted and updated plugins."""

        def source(plugin: str, certain: bool = True, line: int = 1) -> PluginSource:
            return PluginSource(
                "WMS/WMTS",
                "",
                "https://p.org/wms",
                certain,
                plugin.title(),
                "1.0",
                True,
                f"{plugin}/main.py",
                line,
                "QGIS3/work",
                self.path,
            )

        names = ("same", "updated", "deleted", "unread", "copying")
        folder = self.path / "python" / "plugins"
        for name in names:
            if name != "deleted":
                (folder / name).mkdir(parents=True)
            if name not in ("deleted", "copying"):
                (folder / name / "metadata.txt").touch()
        sources = [source(name) for name in names] + [source("doubt", False)]
        catalog = Catalog(
            SEEN + timedelta(1), build_catalog([], sources), 1, plugins_date=SEEN
        )
        result = PluginScan([source("same", line=7)], 1, [str(folder / "unread/a.py")])
        comparison = compare_sources(
            known_sources(catalog), self.scan().profiles, [], result
        )
        self.assertEqual(
            {record.plugin: record.reason for record in comparison.lost},
            {
                "Updated": reasons.PLUGIN_CHANGED,
                "Deleted": reasons.PLUGIN_DELETED,
            },
        )
        self.assertEqual({r.seen for r in comparison.lost}, {SEEN})
        self.assertEqual({r.plugin for r in comparison.waiting}, {"Unread", "Copying"})

    def test_entries(self) -> None:
        """Services merged by owner, and compared to the catalog."""
        records = [
            replace(self.record(), owner="Sy", date=SEEN),
            replace(self.record("Photos"), owner="sy", date=SEEN + timedelta(1)),
            replace(self.record(), owner="Alex", date=SEEN),
        ]
        entries = build_archive_entries(records)
        self.assertEqual(
            [entry.names for entry in entries], [["Photos", "Ortho"], ["Ortho"]]
        )
        catalog = build_catalog(self.scan(WebService("WMS/WMTS", "x", URL)).profiles)
        other = build_catalog(
            self.scan(WebService("WMS/WMTS", "x", URL.replace("abc", "d"))).profiles
        )
        self.assertTrue(is_present(entries[0], catalog))
        self.assertFalse(is_present(entries[0], other))
        # without its key, another key can't be distinguished
        (stripped,) = build_archive_entries([strip_secrets(records[0])])
        self.assertTrue(is_present(stripped, catalog) and is_present(stripped, other))


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
