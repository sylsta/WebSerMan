#! python3  # noqa: E265

"""Availability test of the web services, without blocking QGIS."""

# standard
from collections import deque
from dataclasses import dataclass, field

# PyQGIS
from qgis.core import QgsNetworkAccessManager
from qgis.PyQt.QtCore import QObject, QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

# project
from WebSerMan.core import availability
from WebSerMan.core.availability import Availability, Check, list_checks, read_reply

# ############################################################################
# ########## Globals ###############
# ##################################

# services tested at the same time
MAX_RUNNING: int = 6
# silence of a server, in milliseconds, after which the test is given up
TIMEOUT_MS: int = 15000
# the beginning of a reply is enough: the capabilities of some servers weigh several MB
MAX_CONTENT: int = 65536

NETWORK_STATES: dict = {
    QNetworkReply.NetworkError.HostNotFoundError: availability.SERVER_NOT_FOUND,
    QNetworkReply.NetworkError.ConnectionRefusedError: availability.REFUSED,
    QNetworkReply.NetworkError.SslHandshakeFailedError: availability.CERTIFICATE,
    QNetworkReply.NetworkError.TimeoutError: availability.TIMEOUT,
    # a request that exceeds its time is aborted by Qt
    QNetworkReply.NetworkError.OperationCanceledError: availability.TIMEOUT,
}

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass
class Test:
    """Test of a service, in progress."""

    key: tuple[str, str]
    checks: list[Check]  # remaining requests
    # result of the first request, displayed if the next ones fail too
    result: Availability | None = field(default=None)


class ServiceTester(QObject):
    """Sends one request to each service, a few at a time.

    The passwords saved by QGIS beside the URLs are not used.
    """

    # type and URL of the service, then its Availability
    tested = pyqtSignal(object, object)
    # after the last service, or once stopped
    finished = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        """Constructor.

        :param parent: object that owns this one
        :type parent: QObject | None
        """
        super().__init__(parent)
        # Not the shared manager of QGIS: it opens a dialog if a server asks for a password
        # or has an invalid certificate. This class still applies the proxy, the user agent
        # and the certificates of the QGIS settings.
        self.network = QgsNetworkAccessManager(self)
        self.waiting: deque[Test] = deque()
        self.running: dict[QNetworkReply, tuple[Test, Check]] = {}

    @property
    def is_running(self) -> bool:
        """Tell if a test is in progress."""
        return bool(self.waiting or self.running)

    def start(self, keys: list[tuple[str, str]]) -> None:
        """Test services, in place of the ones being tested.

        :param keys: type and complete URL of each service
        :type keys: list[tuple[str, str]]
        """
        self.stop()
        for key in keys:
            if checks := list_checks(*key):
                self.waiting.append(Test(key, checks))
            else:
                self.tested.emit(key, Availability(availability.NOT_TESTABLE))
        self._next()

    def stop(self) -> None:
        """Give up the tests in progress. Nothing is emitted for these services."""
        was_running = self.is_running
        replies = list(self.running)
        self.waiting.clear()
        self.running.clear()
        for reply in replies:
            reply.abort()
            reply.deleteLater()
        if was_running:
            self.finished.emit()

    def _next(self) -> None:
        """Send the next requests, up to the maximum."""
        while self.waiting and len(self.running) < MAX_RUNNING:
            self._send(self.waiting.popleft())
        if not self.is_running:
            self.finished.emit()

    def _send(self, test: Test) -> None:
        """Send the next request of a test."""
        check = test.checks.pop(0)
        request = QNetworkRequest(QUrl(check.url))
        request.setTransferTimeout(TIMEOUT_MS)
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        # the current state is wanted, not the one of the last use
        request.setAttribute(
            QNetworkRequest.Attribute.CacheLoadControlAttribute,
            QNetworkRequest.CacheLoadControl.AlwaysNetwork,
        )
        request.setAttribute(QNetworkRequest.Attribute.CacheSaveControlAttribute, False)
        if check.expected == availability.JSON:
            # some servers reply with a web page by default
            request.setRawHeader(b"Accept", b"application/json, */*;q=0.1")

        reply = self.network.get(request)
        # QgsNetworkAccessManager waits for an answer of the user about an invalid
        # certificate, and only the shared one can ask for it: QGIS would freeze. Without
        # this connection, the request simply fails.
        reply.sslErrors.disconnect()
        self.running[reply] = (test, check)
        reply.readyRead.connect(lambda: self._on_data(reply))
        reply.finished.connect(lambda: self._on_finished(reply))

    def _on_data(self, reply: QNetworkReply) -> None:
        """Stop a download once there is enough to conclude."""
        if reply in self.running and reply.bytesAvailable() >= MAX_CONTENT:
            self._on_finished(reply)
            reply.abort()

    def _on_finished(self, reply: QNetworkReply) -> None:
        """Interpret a reply, then go on with the next request."""
        if reply not in self.running:
            # already interpreted, or stopped
            return
        test, check = self.running.pop(reply)
        code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        # no code: the server did not reply. A code with one of these errors: the reply
        # was interrupted.
        if code is None or reply.error() in NETWORK_STATES:
            result = Availability(
                NETWORK_STATES.get(reply.error(), availability.NETWORK_ERROR)
            )
        else:
            # None if the reply is empty
            content = bytes(reply.read(MAX_CONTENT) or b"")
            result = read_reply(check.expected, int(code), content)
        reply.deleteLater()

        if result.state == availability.AVAILABLE or test.result is None:
            test.result = result
        if test.checks and result.state in (
            availability.ERROR,
            availability.UNEXPECTED,
        ):
            self._send(test)
        else:
            self.tested.emit(test.key, test.result)
            self._next()
