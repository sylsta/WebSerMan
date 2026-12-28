#! python3  # noqa E265

"""Addition and deletion of connections, in temporary profiles.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_connections
"""

# standard library
import os
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# PyQGIS
from qgis.core import (
    QgsDataSourceUri,
    QgsRasterLayer,
    QgsSettings,
    QgsVectorTileLayer,
)
from qgis.PyQt.QtCore import QLockFile
from qgis.testing import start_app, unittest

# project
from WebSerMan.core import connections as module
from WebSerMan.core.archive_record import (
    build_archive_entries,
    connection_record,
    strip_secrets,
)
from WebSerMan.core.catalog import Connection, build_catalog
from WebSerMan.core.connections import (
    BackupError,
    add_connections,
    can_be_restored,
    delete_connections,
    layer_uri,
    remove_lines,
    restore_connections,
)
from WebSerMan.core.profile_scanner import read_services, scan_profile

# file of a QGIS 3 profile: the raw "é" of the second section is in Latin-1, as Qt5 writes
CONTENT = (
    b"[General]\nfirst=1\n\n"
    b"[connections]\n"
    b"ows\\items\\wms\\connections\\items\\G%E9o%20%26%20co\\url=https://a.org/wms?x=1\n"
    b"ows\\items\\wms\\connections\\items\\G%E9o%20%26%20co\\username=me\n"
    b"ows\\items\\wms\\connections\\items\\G%E9o%20%26%20co\\authcfg=abc1234\n"
    b"ows\\items\\wms\\connections\\items\\G%E9o%20%26%20co\\http-header="
    b"@Variant(\\0\\0\\0\\b\\0\\0\\0\\x1\\0\\0\\0\\xe\\0r\\0\\x65\\0\\x66\\0\\x65\\0r"
    b"\\0\\x65\\0r\\0\\0\\0\\n\\0\\0\\0\\x2\\0x)\n"
    b"xyz\\items\\osm\\url=https://b.org/{z}\n"
    b"xyz\\items\\osm\\hidden=true\n"
    b"xyz\\items\\osm\\zmax=19\n"
    b"xyz\\items\\osm%202\\url=https://c.org/{z}\n"
    b"xyz\\items\\%UD83D%UDE00\\url=https://d.org/{z}\n\n"
    b"[qgis]\n"
    b"connections-wms\\old\\url=https://old.org/wms\n"
    b"connections-wms\\old\\ignoreGetMapURI=true\n"
    b"connections-wms\\old\\http-header\\referer=https://me.org\n"
    b"WMS\\old\\username=bob\n"
    b"WMS\\other\\username=eve\n"
    b"title=caf\xe9\n\n"
    b"[MetaSearch]\ncat\\url=https://e.org/csw\ncat\\catalog-type=OGC API - Records\n"
    b"timeout=10\n"
)

# ############################################################################
# ########## Classes #############
# ################################


class TestConnections(unittest.TestCase):
    """Test the changes in the profiles, on throw-away files only."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application, with its own temporary profile."""
        super().setUpClass()
        start_app()

    def setUp(self) -> None:
        """Write a profile, and empty the active one."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.profile = self.root / "QGIS3" / "profiles" / "work"
        self.file = self.profile / "QGIS" / "QGIS3.ini"
        self.file.parent.mkdir(parents=True)
        self.file.write_bytes(CONTENT)
        self.scan_file = self.root / "scan.xml"
        self.scan_file.write_text("<catalog/>", encoding="utf-8")
        self.backups = self.root / "backups"
        self.clear_active()
        self.addCleanup(self.clear_active)

    @staticmethod
    def clear_active() -> None:
        """Remove the connections of the active profile, which is a temporary one."""
        settings = QgsSettings()
        for group in ("connections", "MetaSearch"):
            settings.remove(group)
        settings.sync()

    def entries(self) -> dict:
        """Services of the profile, by name."""
        catalog = build_catalog([scan_profile("QGIS3", self.profile)])
        return {entry.names[0]: entry for entry in catalog}

    def delete(self, *names: str):
        """Delete connections of the profile."""
        entries = self.entries()
        targets = [(entries[n].service, entries[n].connections[0]) for n in names]
        return delete_connections(targets, self.scan_file, self.backups)

    # -- Deletion ------------------------------------------------------------

    def test_delete(self) -> None:
        """Only the lines of the connections are removed, to the nearest byte."""
        result = self.delete("Géo & co", "osm", "\U0001f600", "old", "cat")
        self.assertEqual((result.deleted, result.missing, result.failures), (5, [], []))
        self.assertEqual(
            self.file.read_bytes(),
            b"[General]\nfirst=1\n\n[connections]\n"
            b"xyz\\items\\osm%202\\url=https://c.org/{z}\n\n"
            b"[qgis]\nWMS\\other\\username=eve\ntitle=caf\xe9\n\n"
            b"[MetaSearch]\ntimeout=10\n",
        )
        self.assertEqual([s.name for s in read_services(self.file)], ["osm 2"])
        # no temporary file or lock left
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_backup(self) -> None:
        """The scan and the settings are copied, for the current user only."""
        folder = self.delete("osm").backup
        copy = folder / "QGIS3_work.ini"
        self.assertEqual(copy.read_bytes(), CONTENT)
        self.assertEqual((folder / "scan.xml").read_text(), "<catalog/>")
        self.assertIn(str(self.file), (folder / "origins.txt").read_text())
        if sys.platform != "win32":
            self.assertEqual(copy.stat().st_mode & 0o777, 0o600)
        # another deletion has its own folder
        self.assertNotEqual(self.delete("osm 2").backup, folder)

    def test_failed_backup(self) -> None:
        """Without a complete backup, nothing is deleted."""
        self.scan_file.unlink()
        with self.assertRaises(BackupError):
            self.delete("osm")
        self.assertEqual(self.file.read_bytes(), CONTENT)

        self.scan_file.write_text("<catalog/>")
        self.backups = self.scan_file / "backups"
        with self.assertRaises(BackupError):
            self.delete("osm")
        self.assertEqual(self.file.read_bytes(), CONTENT)

    def test_unsafe_file(self) -> None:
        """A file that is not as expected is left as it was."""
        # value on two lines, written by hand
        content = CONTENT.replace(b"https://b.org/{z}", b'"https://b.org/\\\nx=1"')
        self.file.write_bytes(content)
        result = self.delete("osm")
        self.assertEqual((result.deleted, len(result.failures)), (0, 1))
        self.assertEqual(self.file.read_bytes(), content)

        # changed by another program between the backup and the deletion
        self.file.write_bytes(CONTENT)
        back_up = module.back_up

        def change(*args) -> dict:
            contents = back_up(*args)
            self.file.write_bytes(CONTENT + b"new=1\n")
            return contents

        with patch.object(module, "back_up", change):
            self.assertEqual(self.delete("osm").deleted, 0)
        self.assertEqual(self.file.read_bytes(), CONTENT + b"new=1\n")

        # locked by another program
        lock = QLockFile(f"{self.file}.lock")
        self.assertTrue(lock.lock())
        with patch.object(module, "LOCK_TIMEOUT", 10):
            self.assertEqual(len(self.delete("osm").failures), 1)
        lock.unlock()

    def test_missing(self) -> None:
        """A connection changed since the scan is not deleted."""
        entry = self.entries()["osm"]
        content = CONTENT.replace(b"https://b.org", b"https://new.org")
        self.file.write_bytes(content)
        result = delete_connections(
            [("XYZ", entry.connections[0])], self.scan_file, self.backups
        )
        self.assertEqual(result.missing, entry.connections)
        self.assertIsNone(result.backup)
        self.assertEqual(self.file.read_bytes(), content)

    def test_windows_lines(self) -> None:
        """The ends of lines are kept."""
        content = b"[a]\r\nb\\c=1\r\nd=2\r\n"
        self.assertEqual(remove_lines(content, {"a/b/c"}), b"[a]\r\nd=2\r\n")

    def test_delete_from_active(self) -> None:
        """The settings of the running QGIS are changed, not only its file."""
        add_connections([self.entries()["osm"]])
        path = Path(QgsSettings().fileName())
        # the active profile of the tests has unusual names
        connection = Connection(
            "osm", "https://b.org/{z}", f"{path.stem}/test", path.parent.parent
        )
        with patch.object(module, "SETTINGS_FOLDERS", (path.parent.name,)):
            result = delete_connections(
                [("XYZ", connection)], self.scan_file, self.backups
            )
        self.assertEqual(result.deleted, 1)
        self.assertFalse(QgsSettings().contains("connections/xyz/items/osm/url"))
        self.assertNotIn("osm", [s.name for s in read_services(path)])

    # -- Restoration ---------------------------------------------------------

    def archived(self, *names: str) -> list:
        """Delete connections, as the archive keeps them."""
        now = datetime.now()
        return [
            replace(connection_record(service, connection, now), date=now)
            for service, connection in self.delete(*names).connections
        ]

    def restore(self, records: list):
        """Put connections back in the profile."""
        return restore_connections(records, self.scan_file, self.backups)

    def test_restore(self) -> None:
        """The connections come back with all their options, and nothing else changes."""
        before = scan_profile("QGIS3", self.profile).options
        records = self.archived("Géo & co", "osm", "\U0001f600", "old", "cat")
        # accents, commas and digits after an accent
        records[0].options["username"] = "é1a, ñ\U0001f600b;\\"
        after_deletion = self.file.read_bytes()
        self.assertTrue(all(map(can_be_restored, records)))
        result = self.restore(records)
        self.assertEqual((len(result.restored), result.failures), (5, []))
        after = scan_profile("QGIS3", self.profile).options
        self.assertEqual(after.keys(), before.keys())
        for service, options in after.items():
            if service.name == "Géo & co":
                self.assertEqual(
                    options.pop("username"), records[0].options["username"]
                )
                before[service].pop("username")
            self.assertEqual(options, before[service])
        # the other lines did not change, and the new ones can be read by QGIS 3
        content = self.file.read_bytes()
        old_lines = after_deletion.splitlines()
        lines = content.splitlines()
        self.assertEqual([line for line in lines if line in old_lines], old_lines)
        self.assertTrue(all(ln.isascii() for ln in lines if ln not in old_lines))
        copy = result.backup / "QGIS3_work.ini"
        self.assertEqual(copy.read_bytes(), after_deletion)
        # already there
        self.assertEqual(len(self.restore(records).existing), 5)

    def test_restore_name(self) -> None:
        """A connection that took the name is not replaced, and a section is created."""
        records = self.archived("osm")
        self.file.write_bytes(
            b"[a]\r\nb=1\r\n[connections]\r\nxyz\\items\\osm\\url=https://new.org"
        )
        self.assertEqual(self.restore(records).restored, ["osm (2)"])
        names = {s.name: s.url for s in read_services(self.file)}
        self.assertEqual(
            names, {"osm": "https://new.org", "osm (2)": "https://b.org/{z}"}
        )
        self.assertNotIn(b"\n", self.file.read_bytes().replace(b"\r\n", b""))
        self.file.write_bytes(b"[a]\nb=1\n")
        self.assertEqual(self.restore(records).restored, ["osm"])
        # its profile was deleted
        self.file.unlink()
        self.assertFalse(can_be_restored(records[0]))

    def test_restore_to_active(self) -> None:
        """The settings of the running QGIS are changed, not only its file."""
        (record,) = self.archived("osm")
        path = Path(QgsSettings().fileName())
        record = replace(
            record, profile=f"{path.stem}/test", profile_path=str(path.parent.parent)
        )
        with patch.object(module, "SETTINGS_FOLDERS", (path.parent.name,)):
            self.assertEqual(self.restore([record]).restored, ["osm"])
        self.assertEqual(QgsSettings().value("connections/xyz/items/osm/zmax"), "19")

    def test_add_archived(self) -> None:
        """An archived service is copied from the archive, not from its profile."""
        (entry,) = build_archive_entries(self.archived("Géo & co"))
        result = add_connections([entry])
        self.assertEqual((result.added, result.without_secrets), (["Géo & co"], []))
        key = "connections/ows/items/wms/connections/items/Géo & co"
        self.assertEqual(QgsSettings().value(f"{key}/username"), "me")
        self.assertEqual(QgsSettings().value(f"{key}/http-header"), {"referer": "x"})
        # the user is told that something is missing
        self.clear_active()
        record = replace(entry.archived[0], options={"password": "word"})
        (entry,) = build_archive_entries([strip_secrets(record)])
        self.assertEqual(add_connections([entry]).without_secrets, ["Géo & co"])

    # -- Addition ------------------------------------------------------------

    def test_add(self) -> None:
        """The services are copied with their options, once."""
        entries = self.entries()
        chosen = [entries[name] for name in ("Géo & co", "osm", "old", "cat")]
        result = add_connections(chosen)
        self.assertEqual(result.added, ["Géo & co", "osm", "old", "cat"])
        settings = QgsSettings()
        wms = "connections/ows/items/wms/connections/items"
        for key, value in {
            f"{wms}/Géo & co/url": "https://a.org/wms?x=1",
            f"{wms}/Géo & co/username": "me",
            f"{wms}/Géo & co/http-header": {"referer": "x"},
            f"{wms}/old/username": "bob",
            f"{wms}/old/ignore-get-map-uri": "true",
            f"{wms}/old/http-header": {"referer": "https://me.org"},
            "connections/xyz/items/osm/zmax": "19",
            "MetaSearch/cat/catalog-type": "OGC API - Records",
        }.items():
            self.assertEqual(settings.value(key), value, key)
        self.assertFalse(settings.contains("connections/xyz/items/osm/hidden"))
        # the profile it comes from does not change
        self.assertEqual(self.file.read_bytes(), CONTENT)

        result = add_connections(chosen)
        self.assertEqual((result.added, len(result.existing)), ([], 4))

    def test_layer(self) -> None:
        """The layers have the options of the connection."""
        name, uri = layer_uri(self.entries()["osm"])
        self.assertEqual(name, "osm")
        source = QgsDataSourceUri()
        source.setEncodedUri(uri)
        self.assertEqual(source.param("url"), "https://b.org/{z}")
        self.assertEqual(source.param("zmax"), "19")
        self.assertFalse(source.hasParam("zmin"))
        self.assertTrue(QgsRasterLayer(uri, name, "wms").isValid())

        self.file.write_bytes(
            b"[connections]\n"
            b"vector-tile\\items\\vt\\url=https://v.org/{z}/{x}/{y}.pbf?key=ab\n"
            b"vector-tile\\items\\vt\\username=me\n"
            b"vector-tile\\items\\vt\\authcfg=zzz9999\n"
        )
        entry = self.entries()["vt"]
        name, uri = layer_uri(entry)
        source.setEncodedUri(uri)
        self.assertEqual(source.param("url"), entry.url)
        self.assertEqual((source.username(), source.authConfigId()), ("me", ""))
        self.assertTrue(QgsVectorTileLayer(uri, name).isValid())

        self.file.unlink()
        self.assertIsNone(layer_uri(entry))

    def test_add_authentication(self) -> None:
        """An authentication is only kept if the active profile has it."""
        entry = self.entries()["Géo & co"]
        key = "connections/ows/items/wms/connections/items/Géo & co/authcfg"
        self.assertEqual(add_connections([entry]).without_authentication, ["Géo & co"])
        self.assertFalse(QgsSettings().contains(key))

        self.clear_active()
        with patch.object(module, "QgsApplication") as application:
            application.authManager().configIds.return_value = ["abc1234"]
            self.assertEqual(add_connections([entry]).without_authentication, [])
        self.assertEqual(QgsSettings().value(key), "abc1234")

    def test_add_same_name(self) -> None:
        """A connection of the active profile is never replaced."""
        QgsSettings().setValue("connections/xyz/items/OSM/url", "https://mine.org")
        self.assertEqual(add_connections([self.entries()["osm"]]).added, ["osm (2)"])
        self.assertEqual(
            QgsSettings().value("connections/xyz/items/OSM/url"), "https://mine.org"
        )

    @unittest.skipIf(
        sys.platform == "win32" or os.geteuid() == 0, "no effect for this account"
    )
    def test_read_only_folder(self) -> None:
        """A profile without write access is reported."""
        self.file.parent.chmod(0o500)
        self.addCleanup(self.file.parent.chmod, 0o700)
        with patch.object(module, "LOCK_TIMEOUT", 10):
            self.assertEqual(len(self.delete("osm").failures), 1)
        self.assertEqual(self.file.read_bytes(), CONTENT)


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
