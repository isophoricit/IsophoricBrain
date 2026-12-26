"""The measuring screen: a web page served to this computer only.

``isophoricbrain screen`` starts a small web server on 127.0.0.1 and opens the
page in a web browser. The user opens a picture, a video frame or a slice of
a DICOM or NIfTI scan file in the page, clicks the landmark points and lines
onto it, and the page shows the measurements, their comparison with the
reference table and the leads for the clinician.

The page does no arithmetic of its own. It sends the points to this server,
which runs the same code as ``isophoricbrain measure`` and sends the report
back. The picture is held in this program's memory for the gap measurements.
It is never written to disk and never sent anywhere else: the server only
listens on 127.0.0.1 and turns away requests that come from another site.

Only the standard library is used.
"""

from __future__ import annotations

import base64
import json
import math
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

from . import __version__, bern, document, finder, geometry, leads, measure, practice, profile, references, report, titles, volume

DEFAULT_PORT = 8733
MAX_PIXELS = 40_000_000
MAX_JSON_BYTES = 2_000_000
MAX_SLICES = 4096  # of one scan, for the midline search

GAP_KEYS = ("suprasellar_cistern_mm", "prepontine_cistern_mm")

LANDMARK_LABELS = titles.POINTS
title_for = titles.measurement_title

GAP_DESCRIPTION = (
    "Draw a line straight across the fluid space, starting and ending well inside the "
    "tissue on either side. The width is measured on the picture between the two "
    "half-height edges along that line."
)

RULER_DESCRIPTION = (
    "Draw a straight line. Where its two ends belong follows the source of the "
    "reference value."
)

_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/screen.js": ("screen.js", "text/javascript; charset=utf-8"),
    "/savename.js": ("savename.js", "text/javascript; charset=utf-8"),
    "/contrast.js": ("contrast.js", "text/javascript; charset=utf-8"),
    "/screen.css": ("screen.css", "text/css; charset=utf-8"),
}

# The reader for DICOM and NIfTI files: files built from the ``viewer`` folder
# of the source tree and shipped in ``screen/viewer``. The page fetches them
# from ``/viewer/<name>`` the first time scan files are opened.
VIEWER_FOLDER = "viewer"
_VIEWER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_VIEWER_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".wasm": "application/wasm",
    ".txt": "text/plain; charset=utf-8",
}

# 'wasm-unsafe-eval' lets the page compile the image decoders of the scan
# reader, which are WebAssembly files served by this program. It does not
# allow eval of text. The decoders run in a worker loaded from this program.
_SECURITY_HEADERS = (
    ("Cache-Control", "no-store"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    (
        "Content-Security-Policy",
        "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; "
        "style-src 'self'; img-src 'self' blob: data:; "
        "media-src blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'",
    ),
)


def viewer_file(name: str) -> Optional[Tuple[bytes, str]]:
    """Bytes and content type of one file of the scan reader, or None.

    Only a plain file name with a known ending is served, and only when a
    file of that name is in the ``screen/viewer`` folder of the package.
    """
    if not _VIEWER_NAME.match(name) or ".." in name:
        return None
    ending = name[name.rfind(".") :] if "." in name else ""
    content_type = _VIEWER_TYPES.get(ending)
    if content_type is None:
        return None
    folder = resources.files("isophoricbrain") / "screen" / VIEWER_FOLDER
    for entry in folder.iterdir() if folder.is_dir() else ():
        if entry.name == name and entry.is_file():
            return entry.read_bytes(), content_type
    return None


def ruler_keys() -> List[str]:
    """Measurement keys that the screen offers as plain straight lines.

    These are the lengths in the reference table that have neither a landmark
    definition nor a gap line, followed by the denominators of the derived
    ratios.
    """
    taken = {definition.key for definition in measure.MEASUREMENTS} | set(GAP_KEYS)
    keys = [
        key
        for key in references.measurement_keys()
        if key not in taken and references.unit_for(key) == "mm"
    ]
    for _ratio, numerator, denominator in measure.DERIVED_RATIOS:
        for key in (numerator, denominator):
            if key not in keys and key not in taken:
                keys.append(key)
    return keys


def _sources(key: str) -> List[Dict[str, str]]:
    sources: List[Dict[str, str]] = []
    for row in references.find(key):
        source = {"citation": row.citation, "url": row.url, "evidence": row.evidence}
        if source not in sources:
            sources.append(source)
    return sources


def schema() -> Dict[str, object]:
    """Everything the page needs to lay out its list of points and lines."""
    groups: List[Dict[str, object]] = []
    for definition in measure.MEASUREMENTS:
        items = []
        for slot in definition.landmarks:
            name = slot[0]
            item = {"id": name, "label": LANDMARK_LABELS.get(name, name.replace("_", " "))}
            if len(slot) > 1:
                item["fallback"] = slot[1]
            items.append(item)
        groups.append(
            {
                "key": definition.key,
                "kind": "points",
                "geometry": definition.kind,
                "title": title_for(definition.key),
                "unit": references.unit_for(definition.key),
                "description": definition.description,
                "items": items,
                "sources": _sources(definition.key),
            }
        )
    for key in GAP_KEYS:
        groups.append(
            {
                "key": key,
                "kind": "gap",
                "title": title_for(key),
                "unit": references.unit_for(key),
                "description": GAP_DESCRIPTION,
                "items": [],
                "sources": _sources(key),
            }
        )
    for key in ruler_keys():
        groups.append(
            {
                "key": key,
                "kind": "ruler",
                "title": title_for(key),
                "unit": references.unit_for(key),
                "description": RULER_DESCRIPTION,
                "items": [],
                "sources": _sources(key),
            }
        )
    ratios = [
        {
            "key": key,
            "title": title_for(key),
            "numerator": numerator,
            "denominator": denominator,
            "sources": _sources(key),
        }
        for key, numerator, denominator in measure.DERIVED_RATIOS
    ]
    findings = [
        {"key": item.key, "label": item.label}
        for item in bern.bern_score().items
        if item.cutoff_mm is None
    ]
    return {
        "software": report.SOFTWARE,
        "version": __version__,
        "notice": report.NOTICE,
        "groups": groups,
        "ratios": ratios,
        "findings": findings,
        "titles": {key: title_for(key) for key in references.measurement_keys()},
        # The two points a person can place for the landmark finder to work from.
        "finder_anchors": list(finder.ANCHORS),
    }


def practice_payload() -> Dict[str, object]:
    return {
        "width": practice.WIDTH,
        "height": practice.HEIGHT,
        "spacing_mm": practice.SPACING_MM,
        "pixels": base64.b64encode(practice.practice_bytes()).decode("ascii"),
        "guide": practice.guide(),
    }


def gap_edges(data, image) -> Dict[str, Dict[str, List[float]]]:
    """Where the two half-height edges of each measured gap lie on the picture.

    Returns measurement key -> ``{"left": [x, y], "right": [x, y]}`` for the
    gaps that could be measured, so the page can mark them on the line.
    """
    edges: Dict[str, Dict[str, List[float]]] = {}
    if image is None or not isinstance(data, dict):
        return edges
    pixels, width, height = image
    try:
        points = measure.parse_landmarks(data.get("landmarks") or {})
    except ValueError:
        return edges
    for gap in data.get("gaps") or []:
        try:
            ends = []
            for field in ("from", "to"):
                value = gap[field]
                ends.append(points[value] if isinstance(value, str) else (float(value[0]), float(value[1])))
            a, b = ends
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            if length == 0:
                continue
            result = profile.gap_between_points(
                pixels,
                width,
                height,
                a,
                b,
                polarity=gap.get("polarity", "dark"),
                half_width=gap.get("half_width", 1),
            )
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if not result.ok:
            continue
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        edges[str(gap.get("measurement"))] = {
            "left": [a[0] + ux * result.left_edge, a[1] + uy * result.left_edge],
            "right": [a[0] + ux * result.right_edge, a[1] + uy * result.right_edge],
        }
    return edges


def measure_payload(data, image=None) -> Dict[str, object]:
    """Report, plain-text report and gap edges for one landmarks document."""
    built = document.measure_document(data, image=image, require_spacing=False)
    return {
        "report": built,
        "text": report.render_text(built),
        "bern_lines": report.bern_lines(built["bern"]) if built["bern"] is not None else [],
        "leads_order_note": leads.ORDER_NOTE,
        "leads_not_given_note": leads.NOT_GIVEN_NOTE,
        "gap_edges": gap_edges(data, image),
    }


def find_payload(image, region=None, anchors=None, spacing_mm=None, upright=False) -> Dict[str, object]:
    """What the landmark finder proposes for the picture held by the program.

    ``image`` is ``(pixels, width, height)``. ``anchors`` gives the two ends
    of the corpus callosum when a person has placed them (see
    :func:`isophoricbrain.finder.find`). ``spacing_mm`` is the pixel size
    (a number, or two for pixels that are not square) when the screen has one; the finder then also checks that the head it
    laid down is the size of a head. ``upright`` says that the head is known
    to stand upright on the picture. The landmark names that the finder
    does not cover are given with their titles, for the screen to list.
    """
    pixels, width, height = image
    found = finder.find(
        pixels, width, height, region=region, anchors=anchors or None, spacing_mm=spacing_mm, upright=bool(upright)
    ).as_dict()
    found["titles"] = {name: LANDMARK_LABELS.get(name, name) for name in found["not_covered"]}
    return found


class _HttpError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class ScreenServer(ThreadingHTTPServer):
    """The web server behind the screen. It listens on 127.0.0.1 only."""

    daemon_threads = True
    # The default (True) would let a second program take a port already in use on Windows.
    allow_reuse_address = False

    def __init__(self, port: int = 0):
        super().__init__(("127.0.0.1", port), _Handler)
        self._lock = threading.Lock()
        self._image: Optional[Tuple[bytes, int, int]] = None
        self._image_id = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/"

    def allowed_hosts(self) -> Tuple[str, ...]:
        port = self.server_port
        return (f"127.0.0.1:{port}", f"localhost:{port}")

    def set_image(self, pixels: bytes, width: int, height: int) -> int:
        with self._lock:
            self._image = (pixels, width, height)
            self._image_id += 1
            return self._image_id

    def get_image(self, image_id) -> Optional[Tuple[bytes, int, int]]:
        """The stored picture when ``image_id`` names it, else None."""
        with self._lock:
            if self._image is not None and image_id == self._image_id:
                return self._image
            return None


class _Handler(BaseHTTPRequestHandler):
    server_version = "isophoricbrain"
    sys_version = ""

    def log_message(self, format, *args):  # noqa: A002 - name set by the base class
        pass

    # -- replies ---------------------------------------------------------

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in _SECURITY_HEADERS:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, payload) -> None:
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def _fail(self, error: _HttpError) -> None:
        self._send_json(error.status, {"error": error.message})

    # -- checks ----------------------------------------------------------

    def _check_host(self) -> None:
        if self.headers.get("Host") not in self.server.allowed_hosts():
            raise _HttpError(403, "this address is not served")

    def _check_same_site(self) -> None:
        origin = self.headers.get("Origin")
        if origin is not None:
            allowed = tuple("http://" + host for host in self.server.allowed_hosts())
            if origin not in allowed:
                raise _HttpError(403, "requests from another site are not accepted")
        site = self.headers.get("Sec-Fetch-Site")
        if site is not None and site not in ("same-origin", "none"):
            raise _HttpError(403, "requests from another site are not accepted")

    def _body(self, expected_type: str, limit: int) -> bytes:
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != expected_type:
            raise _HttpError(415, f"Content-Type must be {expected_type}")
        try:
            length = int(self.headers.get("Content-Length") or "")
        except ValueError:
            raise _HttpError(411, "Content-Length is required") from None
        if length < 0 or length > limit:
            raise _HttpError(413, "the request is too large")
        body = self.rfile.read(length)
        if len(body) != length:
            raise _HttpError(400, "the request body is incomplete")
        return body

    # -- methods ---------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802 - name set by the base class
        try:
            self._check_host()
            path = urlsplit(self.path).path
            if path in _STATIC:
                name, content_type = _STATIC[path]
                body = (resources.files("isophoricbrain") / "screen" / name).read_bytes()
                self._send(200, body, content_type)
            elif path == "/api/schema":
                self._send_json(200, schema())
            elif path == "/api/practice":
                self._send_json(200, practice_payload())
            elif path.startswith("/viewer/"):
                found = viewer_file(path[len("/viewer/") :])
                if found is None:
                    raise _HttpError(404, "not found")
                self._send(200, found[0], found[1])
            else:
                raise _HttpError(404, "not found")
        except _HttpError as error:
            self._fail(error)

    do_HEAD = do_GET  # noqa: N815

    def do_POST(self) -> None:  # noqa: N802 - name set by the base class
        try:
            self._check_host()
            self._check_same_site()
            parts = urlsplit(self.path)
            if parts.path == "/api/image":
                self._post_image(parse_qs(parts.query))
            elif parts.path == "/api/measure":
                self._post_measure()
            elif parts.path == "/api/find":
                self._post_find()
            elif parts.path == "/api/midline":
                self._post_midline(parse_qs(parts.query))
            else:
                raise _HttpError(404, "not found")
        except _HttpError as error:
            self._fail(error)

    def _post_find(self) -> None:
        body = self._body("application/json", MAX_JSON_BYTES)
        try:
            request = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise _HttpError(400, "the request is not valid JSON") from None
        if not isinstance(request, dict):
            raise _HttpError(400, "the request must be an object")
        image = self.server.get_image(request.get("image_id"))
        if image is None:
            raise _HttpError(409, "the picture is not held by the program; send it again")
        try:
            anchors = request.get("anchors")
            if anchors is not None and not isinstance(anchors, dict):
                raise ValueError("anchors must be an object of landmark name to [x, y]")
            spacing = request.get("spacing_mm")
            if spacing is not None:
                spacing = geometry.normalize_spacing(spacing)
            payload = find_payload(image, request.get("region"), anchors, spacing, request.get("upright") is True)
        except (ValueError, TypeError) as error:
            raise _HttpError(400, str(error)) from None
        self._send_json(200, payload)

    def _post_image(self, query) -> None:
        try:
            width = int(query["width"][0])
            height = int(query["height"][0])
        except (KeyError, IndexError, ValueError):
            raise _HttpError(400, "width and height are required as whole numbers") from None
        if width < 1 or height < 1 or width * height > MAX_PIXELS:
            raise _HttpError(400, "the picture is empty or too large")
        body = self._body("application/octet-stream", MAX_PIXELS)
        if len(body) != width * height:
            raise _HttpError(400, "the picture data does not have width x height bytes")
        image_id = self.server.set_image(body, width, height)
        self._send_json(200, {"image_id": image_id, "width": width, "height": height})

    def _post_midline(self, query: Dict[str, List[str]]) -> None:
        """Where a stack of slices mirrors best: the screen sends samples of every slice of the scan it reads."""
        try:
            slices = int(query["slices"][0])
            gap = float(query["gap"][0])
        except (KeyError, IndexError, ValueError):
            raise _HttpError(400, "slices (a whole number) and gap (millimetres) are required") from None
        if slices < 1 or slices > MAX_SLICES or not math.isfinite(gap) or gap <= 0:
            raise _HttpError(400, "slices or gap is out of range")
        body = self._body("application/octet-stream", MAX_PIXELS)
        try:
            payload = volume.midline_of_samples(body, slices, gap)
        except ValueError as error:
            raise _HttpError(400, str(error)) from None
        self._send_json(200, payload)

    def _post_measure(self) -> None:
        body = self._body("application/json", MAX_JSON_BYTES)
        try:
            request = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise _HttpError(400, "the request is not valid JSON") from None
        if not isinstance(request, dict) or not isinstance(request.get("document"), dict):
            raise _HttpError(400, "the request must hold a document object")
        image = None
        image_id = request.get("image_id")
        if image_id is not None:
            image = self.server.get_image(image_id)
            if image is None:
                raise _HttpError(409, "the picture is not held by the program; send it again")
        try:
            payload = measure_payload(request["document"], image)
        except (ValueError, TypeError) as error:
            raise _HttpError(400, str(error)) from None
        self._send_json(200, payload)


def make_server(port: Optional[int] = None) -> ScreenServer:
    """Start listening and return the server.

    Without ``port`` the default port is used, or a free port when the
    default one is taken. With ``port`` exactly that port is used.
    """
    if port is not None:
        return ScreenServer(port)
    try:
        return ScreenServer(DEFAULT_PORT)
    except OSError:
        return ScreenServer(0)


def serve(port: Optional[int] = None, open_browser: bool = True, out=None) -> int:
    """Run the screen until Ctrl+C. Returns the exit code."""
    out = sys.stdout if out is None else out
    server = make_server(port)
    print(f"Measuring screen: {server.url}", file=out)
    print("It runs on this computer only. Press Ctrl+C here to stop it.", file=out)
    print(report.NOTICE, file=out)
    out.flush()
    if open_browser:
        webbrowser.open(server.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
