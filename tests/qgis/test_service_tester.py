#! python3  # noqa E265

"""Availability test, with a local server.

Usage from the repo root folder:

.. code-block:: bash

    python -m unittest tests.qgis.test_service_tester
"""

# standard library
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

# PyQGIS
from qgis.PyQt.QtCore import QCoreApplication
from qgis.testing import start_app, unittest

# project
from WebSerMan.core import availability as av
from WebSerMan.gui.service_tester import ServiceTester

# ############################################################################
# ########## Classes #############
# ################################


class Handler(BaseHTTPRequestHandler):
    """Fake services: the path tells how to reply."""

    def do_GET(self) -> None:  # noqa: N802
        """Reply to a request."""
        path = self.path.partition("?")[0]
        code, content = {
            "/wms": (200, b"<WMS_Capabilities/>"),
            "/big": (200, b"<WMS_Capabilities>" + b" " * 5_000_000),
            "/missing": (404, b"Not found"),
            "/private": (401, b""),
            "/slow": (200, b""),
        }.get(path, (200, b'{"links": []}') if path == self.path else (400, b""))
        if path == "/slow":
            time.sleep(1.5)
        self.server.requests.append(self.path)
        try:
            self.send_response(code)
            if code == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="test"')
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except OSError:
            # the plugin closes the connection once it has read enough
            pass

    def log_message(self, *args) -> None:
        """Write nothing into the results of the tests."""


class TestServiceTester(unittest.TestCase):
    """Test real requests."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start a QGIS application and a web server."""
        super().setUpClass()
        start_app()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.requests = []
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        """Stop the web server."""
        cls.server.shutdown()
        cls.server.server_close()
        super().tearDownClass()

    def setUp(self) -> None:
        """Record what the tester emits."""
        self.results: dict = {}
        self.finished: list[bool] = []
        self.tester = ServiceTester()
        self.tester.tested.connect(self.results.__setitem__)
        self.tester.finished.connect(lambda: self.finished.append(True))

    def wait(self) -> None:
        """Let Qt work until the end of the tests."""
        end = time.monotonic() + 20
        while not self.finished and time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.005)
        self.assertEqual(self.finished, [True])

    def test_states(self) -> None:
        """Every kind of reply, more services than requests at the same time."""
        # port without server: freed just after having been reserved
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            closed_port = free.getsockname()[1]
        expected = {
            ("WMS/WMTS", f"{self.url}/wms"): av.AVAILABLE,
            ("WMS/WMTS", f"{self.url}/big"): av.AVAILABLE,
            ("WMS/WMTS", f"{self.url}/missing"): av.ERROR,
            ("WMS/WMTS", f"{self.url}/private"): av.AUTHENTICATION,
            ("WFS/OGC API Features", f"{self.url}/api"): av.AVAILABLE,
            ("WFS/OGC API Features", f"{self.url}/missing"): av.ERROR,
            ("STAC", f"{self.url}/stac"): av.AVAILABLE,
            ("XYZ", self.url + "/{z}/{x}/{y}.png"): av.AVAILABLE,
            ("WMS/WMTS", f"http://127.0.0.1:{closed_port}/wms"): av.REFUSED,
            ("3D scenes", "file:///tileset.json"): av.NOT_TESTABLE,
        }
        self.tester.start(list(expected))
        self.wait()
        self.assertEqual({key: r.state for key, r in self.results.items()}, expected)
        self.assertIn("/1/1/0.png", self.server.requests)
        self.assertFalse(self.tester.is_running)

    def test_timeout(self) -> None:
        """A silent server does not block the test."""
        with patch("WebSerMan.gui.service_tester.TIMEOUT_MS", 300):
            self.tester.start([("STAC", f"{self.url}/slow")])
            self.wait()
        (result,) = self.results.values()
        self.assertEqual(result.state, av.TIMEOUT)

    def test_stop(self) -> None:
        """A stopped test gives no result."""
        self.tester.start([("STAC", f"{self.url}/slow")] * 10)
        self.tester.stop()
        self.wait()
        QCoreApplication.processEvents()
        self.assertEqual(self.results, {})
        self.assertFalse(self.tester.is_running)


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
