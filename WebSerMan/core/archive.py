#! python3  # noqa: E265

"""Archive of the services that disappeared, common to all the profiles.

It is a folder, chosen by the user: it may be shared between several computers, or with
other people, by Nextcloud for example. Such a folder is synchronized late, and in any
order. So that nothing is lost and no conflict happens, each computer only writes its own
file, ``archive_<computer>.xml``, which contains:

- the services that disappeared from the profiles of this computer;
- the services that its user erased, from this computer or from their other ones. They are
  hidden at once, then really removed by the computer that archived them.

If the folder is not available, the changes wait in the default folder of this computer.
"""

# standard
import getpass
import hashlib
import hmac
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

# PyQGIS
from qgis.PyQt.QtCore import QCoreApplication, QLockFile, QSettings, QSysInfo

# project
from WebSerMan.__about__ import __title__
from WebSerMan.core.archive_record import (
    ArchivedService,
    from_element,
    strip_secrets,
    to_element,
)
from WebSerMan.core.profile_scanner import list_data_folders, open_settings
from WebSerMan.core.xml_file import clean, read_xml, write_xml

# ############################################################################
# ########## Globals ###############
# ##################################

FORMAT_VERSION: str = "1"
# how long to wait for another QGIS which is writing in the archive, in milliseconds
LOCK_TIMEOUT: int = 5000

# ############################################################################
# ########## Classes ###############
# ##################################


class ArchiveError(Exception):
    """The archive could not be changed: its content is as it was."""


@dataclass
class ArchiveSettings:
    """Settings of the archive, common to all the profiles as the archive is."""

    # None for the default folder
    folder: Path | None = None
    # the user can erase what was archived under this name, from any computer
    owner: str = ""
    keep_secrets: bool = True

    @property
    def is_default_folder(self) -> bool:
        """Tell if the archive is in its default folder."""
        return self.folder is None or self.folder == default_folder()


@dataclass
class ArchiveContent:
    """What the user can see of the archive."""

    records: list[ArchivedService] = field(default_factory=list)
    # files that could not be read
    unread: list[Path] = field(default_factory=list)
    # False if the folder can't be reached: only the changes that wait are known
    available: bool = True


@dataclass
class _File:
    """Content of the file of a computer."""

    computer: str
    computer_name: str
    owner: str
    records: dict[str, ArchivedService] = field(default_factory=dict)
    # date by computer and key: a service that disappears again afterwards is displayed
    erased: dict[tuple[str, str], datetime] = field(default_factory=dict)

    def put(self, record: ArchivedService) -> bool:
        """Add a service, unless this disappearance is already known.

        Several profiles notice the same one, each time that their catalog is refreshed.
        """
        erased = self.erased.get((self.computer, record.key))
        known = self.records.get(record.key)
        dates = [erased, known.date if known else None]
        if any(date is not None and record.seen <= date for date in dates):
            return False
        self.records[record.key] = record
        return True

    def erase(self, computer: str, key: str, date: datetime) -> None:
        """Erase a service, archived by this computer or by another one."""
        previous = self.erased.get((computer, key))
        self.erased[computer, key] = max(date, previous or date)
        if computer == self.computer and key in self.records:
            if self.records[key].date <= self.erased[computer, key]:
                del self.records[key]

    def merge(self, other: "_File") -> None:
        """Add the content of another file of the same computer."""
        for (computer, key), date in other.erased.items():
            self.erase(computer, key, date)
        for record in other.records.values():
            self.put(record)


class Archive:
    """Archive, as seen from this computer."""

    def __init__(self, settings: ArchiveSettings) -> None:
        """Constructor. The archive is neither read nor written here.

        :param settings: folder, owner, and what to do with the keys
        :type settings: ArchiveSettings
        """
        self.settings = settings
        self.local_folder = default_folder()
        self.folder = settings.folder or self.local_folder
        self.computer = computer_id()
        self.owner = settings.owner or default_owner()

    @property
    def path(self) -> Path:
        """File of this computer."""
        return self.folder / f"archive_{self.computer}.xml"

    @property
    def pending_path(self) -> Path:
        """File that keeps the changes as long as the folder is not available."""
        return self.local_folder / f"pending_{self.computer}.xml"

    def is_available(self) -> bool:
        """Tell if the folder can be reached.

        Only the default folder is created. Another one that does not exist is probably on
        a disk that is not connected.
        """
        try:
            if self.settings.is_default_folder:
                self.folder.mkdir(parents=True, exist_ok=True)
            return self.folder.is_dir()
        except OSError:
            return False

    def is_mine(self, record: ArchivedService) -> bool:
        """Tell if the user can erase a service."""
        return record.computer == self.computer or _same_owner(record.owner, self.owner)

    def has_records(self) -> bool:
        """Tell if this computer archived something, available or not."""
        return any(record.computer == self.computer for record in self.read().records)

    # -- Reading -------------------------------------------------------------

    def _files(self) -> tuple[list[tuple[Path, _File]], list[Path]]:
        """Read the files of all the computers, and list the ones that can't be read."""
        files: list[tuple[Path, _File]] = []
        unread: list[Path] = []
        # "archive_1234 (conflicted copy).xml" too: nothing must be lost
        for path in sorted(self.folder.glob("archive_*.xml")):
            try:
                if (content := _read_file(path)) is not None:
                    files.append((path, content))
            except (OSError, ValueError):
                # it may be incomplete, during a synchronization
                unread.append(path)
        return files, unread

    def read(self) -> ArchiveContent:
        """Read the archive of all the computers, without what was erased."""
        result = ArchiveContent(available=self.is_available())
        files: list[_File] = []
        if result.available:
            read, result.unread = self._files()
            files = [content for _, content in read]
        try:
            if pending := _read_file(self.pending_path):
                files.append(pending)
        except (OSError, ValueError):
            result.unread.append(self.pending_path)

        records: dict[tuple[str, str], ArchivedService] = {}
        for content in files:
            for key, record in content.records.items():
                known = records.get((content.computer, key))
                if known is None or known.date < record.date:
                    records[content.computer, key] = record
        result.records = [
            record
            for (computer, key), record in records.items()
            if not _is_erased(files, record, computer, key)
        ]
        return result

    # -- Changes -------------------------------------------------------------

    def add(self, records: Iterable[ArchivedService]) -> int:
        """Archive services of this computer.

        :param records: services that disappeared
        :type records: Iterable[ArchivedService]

        :raises ArchiveError: if nothing could be written

        :return: number of services that were not in the archive yet
        :rtype: int
        """
        now = datetime.now().astimezone().replace(microsecond=0)
        prepared = [
            replace(record, key=_key(record), date=now, without_secrets=False)
            for record in records
        ]
        return self._update(lambda content: sum(map(content.put, prepared)))

    def erase(self, records: Iterable[ArchivedService]) -> int:
        """Erase services for good. The ones of the other users are left as they are.

        :param records: services to erase
        :type records: Iterable[ArchivedService]

        :raises ArchiveError: if nothing could be written

        :return: number of services erased
        :rtype: int
        """
        now = datetime.now().astimezone().replace(microsecond=0)
        mine = [record for record in records if self.is_mine(record)]

        def change(content: _File) -> int:
            for record in mine:
                # the clock of the other computer may be ahead of this one
                content.erase(record.computer, record.key, max(now, record.date))
            return len(mine)

        return self._update(change)

    def synchronize(self) -> None:
        """Write what waited, and remove what was erased from another computer.

        :raises ArchiveError: if nothing could be written
        """
        self._update(lambda content: 0)

    def _new_file(self) -> _File:
        return _File(self.computer, QSysInfo.machineHostName(), self.owner)

    def _update(self, change: Callable[[_File], int]) -> int:
        """Change the file of this computer, or the changes that wait."""
        try:
            with _lock(self.local_folder):
                if self.is_available():
                    try:
                        return self._update_folder(change)
                    except (OSError, ValueError):
                        # read-only, or incomplete file: nothing must be overwritten
                        pass
                content = _read_file(self.pending_path) or self._new_file()
                before = _snapshot(content)
                result = change(content)
                self._write(self.pending_path, content, before)
                return result
        except (OSError, ValueError) as err:
            raise ArchiveError(str(err)) from err

    def _update_folder(self, change: Callable[[_File], int]) -> int:
        """Change the file of this computer in the folder."""
        content = _read_file(self.path)
        before = _snapshot(content)
        content = content or self._new_file()
        files, _ = self._files()
        # copies made by the synchronization, when it finds a conflict
        copies = [
            (path, other)
            for path, other in files
            if other.computer == self.computer and path != self.path
        ]
        pending = _read_file(self.pending_path)
        for other in (*(other for _, other in copies), pending):
            if other is not None:
                content.merge(other)
        # erased from the other computers of the user
        for _, other in files:
            if other.computer != self.computer and _same_owner(other.owner, self.owner):
                for (computer, key), date in other.erased.items():
                    if computer == self.computer and key in content.records:
                        content.erase(computer, key, date)
        result = change(content)
        self._write(self.path, content, before)
        for path, _ in copies:
            path.unlink(missing_ok=True)
        self.pending_path.unlink(missing_ok=True)
        return result

    def _write(self, path: Path, content: _File, before: bytes | None) -> None:
        """Write a file, if its content changed."""
        content.owner = self.owner
        content.computer_name = QSysInfo.machineHostName()
        if not self.settings.keep_secrets:
            content.records = {
                key: strip_secrets(record) for key, record in content.records.items()
            }
        if not content.records and not content.erased and before is None:
            return
        if _snapshot(content) != before:
            # the other users of a shared folder have to read the file
            private = path.parent == self.local_folder
            write_xml(path, _to_xml(content), private)

    def move_from(self, old: "Archive") -> bool:
        """Bring the file of this computer from another folder.

        The files of the other computers stay where they are: each computer moves its own
        one, when its settings are changed.

        :param old: archive before the change of settings
        :type old: Archive

        :raises ArchiveError: if the file could not be moved. It is then where it was.

        :return: False if the old folder is not available
        :rtype: bool
        """
        if not old.is_available():
            return False
        old.synchronize()
        try:
            content = _read_file(old.path)
            if content is None:
                return True
            if not self.is_available():
                raise OSError(str(self.folder))
            with _lock(self.local_folder):

                def change(new: _File) -> int:
                    new.merge(content)
                    return 0

                self._update_folder(change)
                # read again before deleting anything
                moved = _read_file(self.path)
                if moved is None or not content.records.keys() <= (
                    moved.records.keys() | {key for _, key in moved.erased}
                ):
                    raise OSError(str(self.path))
                old.path.unlink()
        except (OSError, ValueError) as err:
            raise ArchiveError(str(err)) from err
        return True


# ############################################################################
# ########## Functions #############
# ##################################

# -- This computer -----------------------------------------------------------


def default_folder() -> Path:
    """Folder common to QGIS 3 and QGIS 4: a deleted profile does not take it away."""
    return list_data_folders()[0] / __title__


def default_owner() -> str:
    """Name of the user account."""
    try:
        return getpass.getuser()
    except (ImportError, KeyError, OSError):
        return Path.home().name


def _machine() -> bytes:
    """Text that identifies this account of this computer. It is never shared.

    It is drawn at random the first time. The identifiers of the system are not used: the
    Python of QGIS 3 can't read them as the one of QGIS 4 does. If a new computer receives
    the copy of a user account, both write a file with the same name: the conflicts are
    then merged, see Archive._update_folder().
    """
    try:
        if identifier := open_settings(common_settings_file()).value(
            "archive/computer"
        ):
            return identifier.encode()
        with _lock(default_folder()):
            settings = open_settings(common_settings_file())
            # another QGIS may have written it in the meantime
            identifier = settings.value("archive/computer") or uuid.uuid4().hex
            settings.setValue("archive/computer", identifier)
            settings.sync()
            if settings.status() == QSettings.Status.NoError:
                return identifier.encode()
    except OSError:
        pass
    # nothing can be saved on this computer: at least, always the same text
    return f"{QSysInfo.machineHostName()}\n{Path.home()}".encode(
        errors="surrogateescape"
    )


def computer_id() -> str:
    """Identifier of this account of this computer, which can be shared."""
    return hashlib.sha256(_machine()).hexdigest()[:12]


def _key(record: ArchivedService) -> str:
    """Identifier of a service in the archive.

    It is a keyed hash: it does not help to guess a password contained in the URL.
    """
    text = "\n".join(record.identity).encode(errors="surrogateescape")
    return hmac.new(_machine(), text, hashlib.sha256).hexdigest()[:16]


# -- Settings ----------------------------------------------------------------


def common_settings_file() -> Path:
    """Settings common to all the profiles of this computer."""
    return default_folder() / "settings.ini"


def read_archive_settings() -> ArchiveSettings:
    """Read the settings of the archive."""
    settings = open_settings(common_settings_file())
    folder = settings.value("archive/folder") or ""
    return ArchiveSettings(
        folder=Path(folder) if folder else None,
        owner=settings.value("archive/owner") or default_owner(),
        keep_secrets=str(settings.value("archive/keep_secrets", "true")) == "true",
    )


def write_archive_settings(archive_settings: ArchiveSettings) -> None:
    """Save the settings of the archive.

    :raises OSError: if they could not be saved
    """
    common_settings_file().parent.mkdir(parents=True, exist_ok=True)
    settings = open_settings(common_settings_file())
    folder = "" if archive_settings.is_default_folder else str(archive_settings.folder)
    settings.setValue("archive/folder", folder)
    settings.setValue("archive/owner", archive_settings.owner)
    settings.setValue(
        "archive/keep_secrets", str(archive_settings.keep_secrets).lower()
    )
    settings.sync()
    if settings.status() != QSettings.Status.NoError:
        raise OSError(str(common_settings_file()))


# -- Files -------------------------------------------------------------------


@contextmanager
def _lock(folder: Path) -> Iterator[None]:
    """Prevent another QGIS of this computer from writing at the same time."""
    folder.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(folder / "archive.lock"))
    if not lock.tryLock(LOCK_TIMEOUT):
        raise OSError(
            QCoreApplication.translate(
                "Archive", "the archive is locked by another program"
            )
        )
    try:
        yield
    finally:
        lock.unlock()


def _same_owner(first: str, second: str) -> bool:
    return first.strip().casefold() == second.strip().casefold()


def _is_erased(
    files: Iterable[_File], record: ArchivedService, computer: str, key: str
) -> bool:
    """Tell if the owner of a service erased it, from any of their computers."""
    return any(
        (computer, key) in content.erased
        and record.date <= content.erased[computer, key]
        and (content.computer == computer or _same_owner(content.owner, record.owner))
        for content in files
    )


def _to_xml(content: _File) -> ET.Element:
    """Convert the content of a file to XML."""
    root = ET.Element(
        "archive",
        {
            "version": FORMAT_VERSION,
            "computer": content.computer,
            "computer_name": clean(content.computer_name),
            "owner": clean(content.owner),
        },
    )
    for _, record in sorted(content.records.items()):
        to_element(root, "service", record)
    for (computer, key), date in sorted(content.erased.items()):
        ET.SubElement(
            root,
            "erased",
            {
                "computer": computer,
                "key": key,
                "date": date.isoformat(timespec="seconds"),
            },
        )
    return root


def _snapshot(content: _File | None) -> bytes | None:
    """Content of a file, to know if it changed."""
    return None if content is None else ET.tostring(_to_xml(content))


def _read_file(path: Path) -> _File | None:
    """Read the file of a computer.

    :raises OSError: if the file exists but can't be read
    :raises ValueError: if its content is not the expected one

    :return: None if there is no file
    """
    root = read_xml(path, "archive", (FORMAT_VERSION,))
    if root is None:
        return None
    try:
        origin = {
            name: root.attrib[name] for name in ("computer", "computer_name", "owner")
        }
        content = _File(**origin)
        for element in root.iter("service"):
            record = from_element(element, **origin)
            if not record.key or record.date is None:
                raise ValueError("incomplete service")
            content.records[record.key] = record
        for element in root.iter("erased"):
            identifier = element.attrib["computer"], element.attrib["key"]
            content.erased[identifier] = datetime.fromisoformat(element.attrib["date"])
    except (KeyError, TypeError) as err:
        raise ValueError(f"unexpected content: {err}") from err
    return content
