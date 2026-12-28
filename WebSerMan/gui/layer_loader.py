#! python3  # noqa: E265

"""Download of the list of the layers of a service, without blocking QGIS."""

# standard
from base64 import b64encode
from dataclasses import dataclass, field
from typing import Any

# PyQGIS
from qgis.core import QgsApplication, QgsNetworkAccessManager
from qgis.PyQt.QtCore import QObject, QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

# project
from WebSerMan.core import availability, service_layers
from WebSerMan.core.availability import Availability
from WebSerMan.core.layer_uris import http_headers, usable_authentication
from WebSerMan.core.service_layers import (
    Content,
    LayersError,
    Request,
    first_requests,
    json_url,
    read_content,
)
from WebSerMan.gui.labels import availability_label
from WebSerMan.gui.service_tester import NETWORK_STATES

# ############################################################################
# ########## Globals ###############
# ##################################

# silence of a server, in milliseconds: some of them build their capabilities on demand
TIMEOUT_MS: int = 60000
# the biggest capabilities weigh a few dozen MB
MAX_CONTENT: int = 100 * 1024 * 1024
# pages of a list: nothing prevents a server from sending an endless one
MAX_PAGES: int = 200
# longest explanation of a server that is displayed
MAX_TEXT: int = 300

# ############################################################################
# ########## Classes ###############
# ##################################


@dataclass
class Loading:
    """List being downloaded."""

    key: object
    # requests to try if this one fails
    others: list[Request] = field(default_factory=list)
    content: Content = field(default_factory=Content)
    pages: int = 0
    # explanation of the first failure
    error: str = ""


class LayerLoader(QObject):
    """Requests the layers of a service, with the authentication of its connection."""

    # key given to the request, then its Content
    loaded = pyqtSignal(object, object)
    # key given to the request, then a text for the user
    failed = pyqtSignal(object, str)

    def __init__(self, options: dict[str, Any], parent: QObject | None = None) -> None:
        """Constructor.

        :param options: options of the connection, see find_source()
        :type options: dict[str, Any]
        :param parent: object that owns this one
        :type parent: QObject | None
        """
        super().__init__(parent)
        self.options = options
        # not the shared manager of QGIS: see ServiceTester
        self.network = QgsNetworkAccessManager(self)
        self.running: dict[QNetworkReply, tuple[Loading, Request]] = {}

    def start(self, service: str) -> None:
        """Request the layers of the service, with None as the key.

        :param service: type of service
        :type service: str
        """
        requests = first_requests(
            service, self.options["url"], str(self.options.get("version") or "")
        )
        self._send(Loading(None, requests[1:]), requests[0])

    def open_folder(self, key: object, url: str) -> None:
        """Request the content of a folder of an ArcGIS server.

        :param key: object given back with the result
        :type key: object
        :param url: URL of the folder
        :type url: str
        """
        self._send(Loading(key), Request(json_url(url), service_layers.ARCGIS))

    def stop(self) -> None:
        """Give up the requests in progress. Nothing is emitted for them."""
        replies = list(self.running)
        self.running.clear()
        for reply in replies:
            reply.abort()
            reply.deleteLater()

    def _send(self, loading: Loading, request: Request) -> None:
        """Send a request."""
        url = request.url
        if prefix := self.options.get("urlprefix"):
            # proxy of an ArcGIS server
            url = f"{prefix}{url}"
        network_request = QNetworkRequest(QUrl(url))
        network_request.setTransferTimeout(TIMEOUT_MS)
        network_request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            # as QGIS does, but never from HTTPS to HTTP: there may be a password
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        if hasattr(network_request, "setDecompressedSafetyCheckThreshold"):
            # Qt6 refuses the big capabilities, which are well compressed. MAX_CONTENT
            # limits them here.
            network_request.setDecompressedSafetyCheckThreshold(-1)
        if request.kind != service_layers.CAPABILITIES:
            # some servers reply with a web page by default
            network_request.setRawHeader(b"Accept", b"application/json, */*;q=0.1")
        for name, value in http_headers(self.options).items():
            if value:
                network_request.setRawHeader(str(name).encode(), str(value).encode())
        authentication = usable_authentication(self.options)
        if authentication:
            # may ask for the master password of QGIS
            manager = QgsApplication.authManager()
            done, network_request = manager.updateNetworkRequest(
                network_request, authentication
            )
            if not done:
                self._on_failure(
                    loading, self.tr("The authentication of QGIS could not be used.")
                )
                return
        elif username := self.options.get("username"):
            password = self.options.get("password") or ""
            network_request.setRawHeader(
                b"Authorization",
                b"Basic " + b64encode(f"{username}:{password}".encode()),
            )

        reply = self.network.get(network_request)
        if authentication:
            QgsApplication.authManager().updateNetworkReply(reply, authentication)
        # an invalid certificate makes the request fail: see ServiceTester
        reply.sslErrors.disconnect()
        self.running[reply] = (loading, request)
        reply.readyRead.connect(lambda: self._on_data(reply))
        reply.finished.connect(lambda: self._on_finished(reply))

    def _on_data(self, reply: QNetworkReply) -> None:
        """Stop a download that is too large."""
        if reply in self.running and reply.bytesAvailable() > MAX_CONTENT:
            loading, _ = self.running.pop(reply)
            reply.abort()
            reply.deleteLater()
            self._on_failure(loading, self.tr("The list of the layers is too large."))

    def _on_finished(self, reply: QNetworkReply) -> None:
        """Read a reply, then go on with the next request."""
        if reply not in self.running:
            # too large, or stopped
            return
        loading, request = self.running.pop(reply)
        code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        content = bytes(reply.readAll())
        error = reply.error()
        reply.deleteLater()

        if code is None or error in NETWORK_STATES:
            state = NETWORK_STATES.get(error, availability.NETWORK_ERROR)
            self._on_failure(loading, availability_label(Availability(state)))
            return
        code = int(code)
        if not 200 <= code < 300:
            denied = code in availability.AUTHENTICATION_CODES
            state = availability.AUTHENTICATION if denied else availability.ERROR
            self._on_failure(loading, availability_label(Availability(state, code)))
            return
        try:
            page = read_content(request, content)
        except LayersError as err:
            text = str(err)
            if len(text) > MAX_TEXT:
                text = f"{text[:MAX_TEXT]}..."
            self._on_failure(
                loading,
                text or availability_label(Availability(availability.UNEXPECTED)),
            )
            return

        loading.content.layers += page.layers
        loading.content.folders += page.folders
        loading.pages += 1
        if page.following is not None and loading.pages < MAX_PAGES:
            self._send(loading, page.following)
        else:
            self.loaded.emit(loading.key, loading.content)

    def _on_failure(self, loading: Loading, text: str) -> None:
        """Try the next request, or give up."""
        loading.error = loading.error or text
        if loading.others:
            self._send(loading, loading.others.pop(0))
        else:
            self.failed.emit(loading.key, loading.error)
