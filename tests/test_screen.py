import base64
import http.client
import io
import json
import os
import random
import re
import threading
import unittest

from isophoricbrain import cli, document, finder, leads, measure, practice, references, report, screen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "examples", "landmarks.example.json")


def load_example():
    with open(EXAMPLE, "r", encoding="utf-8") as handle:
        return json.load(handle)


class ServerCase(unittest.TestCase):
    """Runs the screen's server on a free port for the tests in the class."""

    @classmethod
    def setUpClass(cls):
        cls.server = screen.ScreenServer(0)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, method, path, body=None, headers=None):
        # A picture that is refused is tried every way round first, which takes
        # the finder some tens of seconds on a busy machine.
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def get_json(self, path):
        status, _, body = self.request("GET", path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def post_json(self, path, payload, headers=None):
        send = {"Content-Type": "application/json"}
        send.update(headers or {})
        status, _, body = self.request("POST", path, json.dumps(payload).encode("utf-8"), send)
        return status, json.loads(body)

    def post_image(self, pixels, width, height):
        status, _, body = self.request(
            "POST",
            f"/api/image?width={width}&height={height}",
            pixels,
            {"Content-Type": "application/octet-stream"},
        )
        return status, json.loads(body)


class StaticTests(ServerCase):
    def test_page_and_its_files_are_served(self):
        for path, content_type, marker in (
            ("/", "text/html", b"IsophoricBrain measuring screen"),
            ("/index.html", "text/html", b"<canvas"),
            ("/screen.js", "text/javascript", b"api/measure"),
            ("/screen.css", "text/css", b".panel"),
            ("/savename.js", "text/javascript", b"export function saveName"),
            ("/contrast.js", "text/javascript", b"export function adjustWindow"),
        ):
            status, headers, body = self.request("GET", path)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["Content-Type"].startswith(content_type), path)
            self.assertIn(marker, body, path)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertIn("default-src 'none'", headers["Content-Security-Policy"])

    def test_page_loads_nothing_from_another_site(self):
        for path in ("/", "/screen.js", "/screen.css"):
            _, _, body = self.request("GET", path)
            text = body.decode("utf-8")
            self.assertNotIn("src=\"http", text, path)
            self.assertNotIn("url(http", text, path)
            self.assertNotIn("@import", text, path)

    def test_unknown_paths_are_not_found(self):
        for path in ("/nothing", "/screen/index.html", "/../pyproject.toml", "/api/nothing", "/screen.py"):
            status, _, body = self.request("GET", path)
            self.assertEqual(status, 404, path)
            self.assertIn("error", json.loads(body))

    def test_head_has_no_body(self):
        status, headers, body = self.request("HEAD", "/")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers["Content-Length"]), 0)


class GuardTests(ServerCase):
    def test_another_host_name_is_turned_away(self):
        status, _, _ = self.request("GET", "/", headers={"Host": "example.test"})
        self.assertEqual(status, 403)
        status, _, _ = self.request("GET", "/api/schema", headers={"Host": f"example.test:{self.port}"})
        self.assertEqual(status, 403)

    def test_localhost_name_is_served(self):
        status, _, _ = self.request("GET", "/", headers={"Host": f"localhost:{self.port}"})
        self.assertEqual(status, 200)

    def test_post_from_another_site_is_turned_away(self):
        payload = {"document": {"landmarks": {}}}
        status, body = self.post_json("/api/measure", payload, {"Origin": "http://example.test"})
        self.assertEqual(status, 403, body)
        status, body = self.post_json("/api/measure", payload, {"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(status, 403, body)

    def test_post_from_the_page_itself_is_accepted(self):
        payload = {"document": {"landmarks": {}}}
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "Sec-Fetch-Site": "same-origin"}
        status, body = self.post_json("/api/measure", payload, headers)
        self.assertEqual(status, 200, body)

    def test_form_content_types_are_refused(self):
        for content_type in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
            status, _, _ = self.request(
                "POST", "/api/measure", b'{"document": {}}', {"Content-Type": content_type}
            )
            self.assertEqual(status, 415, content_type)

    def test_listens_on_this_computer_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertFalse(self.server.allow_reuse_address)


class SchemaTests(ServerCase):
    def test_schema_covers_every_landmark_and_gap(self):
        data = self.get_json("/api/schema")
        self.assertEqual(data["notice"], report.NOTICE)
        point_groups = [group for group in data["groups"] if group["kind"] == "points"]
        self.assertEqual(
            [group["key"] for group in point_groups],
            [definition.key for definition in measure.MEASUREMENTS],
        )
        named = set()
        for group in point_groups:
            for item in group["items"]:
                named.add(item["id"])
                if "fallback" in item:
                    named.add(item["fallback"])
        self.assertEqual(named, set(measure.landmark_names()))
        gaps = [group["key"] for group in data["groups"] if group["kind"] == "gap"]
        self.assertEqual(gaps, list(screen.GAP_KEYS))

    def test_every_landmark_has_a_plain_label(self):
        self.assertEqual(set(screen.LANDMARK_LABELS), set(measure.landmark_names()))

    def test_every_reference_key_can_be_reached_from_the_screen(self):
        data = self.get_json("/api/schema")
        reachable = {group["key"] for group in data["groups"]}
        reachable |= {ratio["key"] for ratio in data["ratios"]}
        self.assertEqual(set(references.measurement_keys()) - reachable, set())

    def test_ruler_keys_do_not_repeat_landmark_or_gap_keys(self):
        keys = screen.ruler_keys()
        taken = {definition.key for definition in measure.MEASUREMENTS} | set(screen.GAP_KEYS)
        self.assertEqual(set(keys) & taken, set())
        self.assertIn("midbrain_diameter_mm", keys)
        self.assertIn("pons_diameter_mm", keys)
        self.assertEqual(len(keys), len(set(keys)))

    def test_findings_are_the_three_items_judged_by_eye(self):
        data = self.get_json("/api/schema")
        self.assertEqual(
            [item["key"] for item in data["findings"]],
            ["pachymeningeal_enhancement", "venous_sinus_engorgement", "subdural_fluid_collection"],
        )


class OriginalsTests(ServerCase):
    """Nothing the program does can change or replace a file that was opened."""

    PACKAGE = os.path.join(ROOT, "src", "isophoricbrain")

    def test_the_program_writes_no_files(self):
        writing = re.compile(
            r"""open\([^)\n]*,\s*["'][^"'\n]*[wax+][^"'\n]*["']"""
            r"""|\.write_text\(|\.write_bytes\(|\.save\(|os\.(?:remove|unlink|rename|replace)\("""
            r"""|shutil\.|tempfile\."""
        )
        checked = 0
        for name in sorted(os.listdir(self.PACKAGE)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(self.PACKAGE, name), "r", encoding="utf-8") as handle:
                for number, line in enumerate(handle, 1):
                    self.assertIsNone(writing.search(line), f"{name}:{number}: {line.strip()}")
            checked += 1
        self.assertGreater(checked, 8)

    def test_every_save_goes_through_a_new_name(self):
        _, _, body = self.request("GET", "/screen.js")
        script = body.decode("utf-8")
        # One place hands a file to the browser, and only saveAs calls it.
        self.assertEqual(script.count("download(name, blob)"), 2)  # its definition and the call in saveAs
        self.assertEqual(len(re.findall(r"\bdownload\(", script)), 2)
        self.assertIn('import("./savename.js")', script)
        self.assertIn("taken: takenNames", script)
        for kind, ending in (("marked", "png"), ("points", "json"), ("report", "txt")):
            self.assertIn(f'saveAs("{kind}", "{ending}"', script)
        for fixed in ('"points.json"', '"report.txt"', '"marked-picture.png"'):
            self.assertNotIn(fixed, script)
        # The page has no way to write to a chosen file.
        for name in ("showSaveFilePicker", "createWritable", "showOpenFilePicker", "showDirectoryPicker"):
            self.assertNotIn(name, script)

    def test_every_opened_file_name_is_kept_out_of_reach(self):
        _, _, body = self.request("GET", "/screen.js")
        script = body.decode("utf-8")
        self.assertIn('if (target.type === "file" && target.files) noteOpened(Array.from(target.files));', script)
        _, _, page = self.request("GET", "/")
        self.assertEqual(page.count(b'type="file"'), 4)
        self.assertIn(b"never changed", b" ".join(page.split()))

    def test_the_server_takes_no_file_names(self):
        # The picture is sent as bytes with its size; nothing names a file on disk.
        status, body = self.post_image(practice.practice_bytes(), practice.WIDTH, practice.HEIGHT)
        self.assertEqual(status, 200, body)
        for method in ("PUT", "DELETE", "PATCH"):
            status, _, _ = self.request(method, "/api/image")
            self.assertGreaterEqual(status, 400, method)


class ViewerTests(ServerCase):
    """The reader for DICOM and NIfTI files, built into ``screen/viewer``."""

    FOLDER = os.path.join(ROOT, "src", "isophoricbrain", "screen", "viewer")
    BUILT_NAME = re.compile(r"(?:part|worker|asset)-[A-Za-z0-9_-]+\.(?:js|wasm)")

    def names(self):
        return sorted(os.listdir(self.FOLDER))

    def test_every_built_file_is_served_with_its_type(self):
        names = self.names()
        self.assertIn("scan.js", names)
        self.assertIn("THIRD-PARTY-NOTICES.txt", names)
        types = {".js": "text/javascript", ".wasm": "application/wasm", ".txt": "text/plain"}
        for name in names:
            ending = name[name.rfind(".") :]
            self.assertIn(ending, types, name)
            status, headers, body = self.request("GET", "/viewer/" + name)
            self.assertEqual(status, 200, name)
            self.assertTrue(headers["Content-Type"].startswith(types[ending]), name)
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            with open(os.path.join(self.FOLDER, name), "rb") as handle:
                self.assertEqual(body, handle.read(), name)

    def test_built_files_name_only_files_that_are_there(self):
        names = set(self.names())
        named = set()
        for name in names:
            if name.endswith(".js"):
                with open(os.path.join(self.FOLDER, name), "r", encoding="utf-8") as handle:
                    named.update(self.BUILT_NAME.findall(handle.read()))
        self.assertTrue(named)
        self.assertEqual(named - names, set())
        # ...and nothing is left over from an older build.
        self.assertEqual(names - named - {"scan.js", "THIRD-PARTY-NOTICES.txt"}, set())

    def test_other_names_are_not_found(self):
        for path in (
            "/viewer/",
            "/viewer/nothing.js",
            "/viewer/../screen.js",
            "/viewer/..%2Fscreen.js",
            "/viewer/sub/scan.js",
            "/viewer/.scan.js",
            "/viewer/scan.py",
            "/viewer/scan",
            "/viewer/scan.js.map",
            "/viewer/scan.js/",
            "/viewer/scan.js%00.txt",
            "/viewer/C:scan.js",
        ):
            status, _, body = self.request("GET", path)
            self.assertEqual(status, 404, path)
            self.assertIn("error", json.loads(body))

    def test_viewer_file_takes_plain_names_only(self):
        self.assertIsNotNone(screen.viewer_file("scan.js"))
        for name in ("", "..", "../screen.js", "a/b.js", "a\\b.js", "scan.js\n", " scan.js", "scan.html"):
            self.assertIsNone(screen.viewer_file(name), repr(name))

    def test_page_may_run_the_decoders_and_nothing_from_elsewhere(self):
        _, headers, _ = self.request("GET", "/")
        policy = headers["Content-Security-Policy"]
        parts = dict(part.strip().split(" ", 1) for part in policy.split(";"))
        self.assertEqual(parts["default-src"], "'none'")
        self.assertEqual(parts["script-src"], "'self' 'wasm-unsafe-eval'")
        self.assertEqual(parts["worker-src"], "'self'")
        self.assertEqual(parts["connect-src"], "'self'")
        self.assertNotIn("'unsafe-eval'", policy)
        self.assertNotIn("'unsafe-inline'", policy)
        self.assertNotIn("http", policy)

    def test_page_fetches_the_reader_only_when_scan_files_are_opened(self):
        _, _, page = self.request("GET", "/")
        self.assertIn(b'id="file-scan"', page)
        self.assertNotIn(b"viewer/", page)
        _, _, script = self.request("GET", "/screen.js")
        self.assertIn(b'import("./viewer/scan.js")', script)

    def test_notices_cover_the_bundled_packages(self):
        _, _, body = self.request("GET", "/viewer/THIRD-PARTY-NOTICES.txt")
        text = body.decode("utf-8")
        for package in ("@cornerstonejs/core", "@cornerstonejs/dicom-image-loader", "dicom-parser", "nifti-reader-js"):
            self.assertIn(package, text)


class MeasureTests(ServerCase):
    def test_leads_come_with_the_report(self):
        example = load_example()
        example["age_years"] = 45
        example["sex"] = "female"
        status, body = self.post_json("/api/measure", {"document": example, "image_id": None})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["leads_order_note"], leads.ORDER_NOTE)
        self.assertEqual(body["report"]["person"], {"age_years": 45, "sex": "female"})
        self.assertEqual(body["report"]["leads_note"], leads.LEADS_NOTE)
        expected = document.measure_document(example)
        self.assertEqual(body["report"]["leads"], json.loads(json.dumps(expected["leads"])))
        self.assertTrue(body["report"]["leads"])
        self.assertIn("Leads for the clinician", body["text"])

    def test_bad_age_or_sex_is_explained(self):
        for key, value in (("age_years", -1), ("age_years", "old"), ("sex", "unknown")):
            example = load_example()
            example[key] = value
            status, body = self.post_json("/api/measure", {"document": example, "image_id": None})
            self.assertEqual(status, 400, (key, value))
            self.assertIn("error", body)

    def test_same_report_as_the_command_line(self):
        example = load_example()
        status, body = self.post_json("/api/measure", {"document": example, "image_id": None})
        self.assertEqual(status, 200, body)
        expected = document.measure_document(example)
        self.assertEqual(body["report"], json.loads(json.dumps(expected)))
        self.assertEqual(body["text"], report.render_text(expected))
        self.assertEqual(body["gap_edges"], {})
        self.assertTrue(body["bern_lines"][0].startswith("Bern score"))

        out = io.StringIO()
        import contextlib

        with contextlib.redirect_stdout(out):
            code = cli.main(["measure", "--landmarks", EXAMPLE])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().rstrip("\n"), body["text"])

    def test_without_pixel_size_only_angles_and_ratios_are_reported(self):
        example = load_example()
        del example["spacing_mm"]
        del example["values"]
        example["rulers"] = [
            {"measurement": "midbrain_diameter_mm", "from": [10, 10], "to": [10, 19]},
            {"measurement": "pons_diameter_mm", "from": [10, 30], "to": [28, 30]},
        ]
        status, body = self.post_json("/api/measure", {"document": example})
        self.assertEqual(status, 200, body)
        built = body["report"]
        self.assertIsNone(built["spacing_mm"])
        units = {entry["key"]: entry["unit"] for entry in built["measurements"]}
        self.assertEqual(
            set(units),
            {"clivo_axial_angle_deg", "pontomesencephalic_angle_deg", "midbrain_pons_ratio"},
        )
        ratio = [e for e in built["measurements"] if e["key"] == "midbrain_pons_ratio"][0]
        self.assertAlmostEqual(ratio["value"], 0.5)
        reasons = {entry["key"]: entry["reason"] for entry in built["skipped"]}
        self.assertEqual(reasons["pituitary_height_mm"], document.NO_SPACING_REASON)
        self.assertEqual(reasons["midbrain_diameter_mm"], document.NO_SPACING_REASON)
        self.assertEqual(built["caveats"][0], document.NO_SPACING_CAVEAT)
        self.assertIsNone(built["bern"])

    def test_supplied_values_are_kept_without_pixel_size(self):
        data = {"values": {"pituitary_height_mm": 5.0}}
        status, body = self.post_json("/api/measure", {"document": data})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["report"]["measurements"][0]["value"], 5.0)

    def test_bad_requests_are_explained(self):
        cases = (
            (b"not json", "not valid JSON"),
            (b"[1, 2]", "document object"),
            (b'{"document": 3}', "document object"),
            (b'{"document": {"surprise": 1}}', "unknown entry"),
            (b'{"document": {"landmarks": {"basion": [1]}}}', "pair of numbers"),
            (b'{"document": {"spacing_mm": -1}}', "spacing"),
            (b'{"document": {"findings": {"subdural_fluid_collection": "yes"}}}', "true, false or null"),
        )
        for raw, expected in cases:
            status, _, body = self.request("POST", "/api/measure", raw, {"Content-Type": "application/json"})
            self.assertEqual(status, 400, raw)
            self.assertIn(expected, json.loads(body)["error"], raw)

    def test_unknown_picture_id_asks_for_the_picture_again(self):
        status, body = self.post_json("/api/measure", {"document": {}, "image_id": 999999})
        self.assertEqual(status, 409, body)

    def test_post_to_an_unknown_path(self):
        status, body = self.post_json("/api/schema", {})
        self.assertEqual(status, 404, body)


class PictureTests(ServerCase):
    def upload_practice(self):
        status, body = self.post_image(practice.practice_bytes(), practice.WIDTH, practice.HEIGHT)
        self.assertEqual(status, 200, body)
        return body["image_id"]

    def test_practice_picture_is_served_whole(self):
        data = self.get_json("/api/practice")
        pixels = base64.b64decode(data["pixels"])
        self.assertEqual(len(pixels), data["width"] * data["height"])
        self.assertEqual(pixels, practice.practice_bytes())
        self.assertEqual(data["spacing_mm"], practice.SPACING_MM)
        self.assertTrue(all(isinstance(line, str) and line for line in data["guide"]))

    def test_gap_lines_on_the_practice_picture_read_the_known_widths(self):
        image_id = self.upload_practice()
        top, slanted, upright = practice.BANDS
        import math

        theta = math.radians(slanted[1])
        nx, ny = -math.sin(theta), math.cos(theta)
        cx, cy = slanted[0]
        data = {
            "spacing_mm": practice.SPACING_MM,
            "gaps": [
                {"measurement": "suprasellar_cistern_mm", "from": [180, 20], "to": [180, 60]},
                {
                    "measurement": "prepontine_cistern_mm",
                    "from": [cx - nx * 25, cy - ny * 25],
                    "to": [cx + nx * 25, cy + ny * 25],
                },
                {
                    "measurement": "bright_band_mm",
                    "from": [35, 120],
                    "to": [85, 120],
                    "polarity": "bright",
                },
            ],
        }
        status, body = self.post_json("/api/measure", {"document": data, "image_id": image_id})
        self.assertEqual(status, 200, body)
        values = {entry["key"]: entry["value"] for entry in body["report"]["measurements"]}
        self.assertAlmostEqual(values["suprasellar_cistern_mm"], top[2] * practice.SPACING_MM, delta=0.1)
        self.assertAlmostEqual(values["prepontine_cistern_mm"], slanted[2] * practice.SPACING_MM, delta=0.1)
        self.assertAlmostEqual(values["bright_band_mm"], upright[2] * practice.SPACING_MM, delta=0.1)

        edges = body["gap_edges"]["suprasellar_cistern_mm"]
        self.assertAlmostEqual(edges["left"][0], 180)
        self.assertAlmostEqual(edges["left"][1], 36, delta=0.3)
        self.assertAlmostEqual(edges["right"][1], 44, delta=0.3)

    def test_gap_without_the_picture_is_listed_as_not_measured(self):
        data = {
            "spacing_mm": 0.5,
            "gaps": [{"measurement": "suprasellar_cistern_mm", "from": [180, 20], "to": [180, 60]}],
        }
        status, body = self.post_json("/api/measure", {"document": data, "image_id": None})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["report"]["measurements"], [])
        self.assertIn("no image supplied", body["report"]["skipped"][0]["reason"])

    def test_a_new_picture_replaces_the_old_one(self):
        first = self.upload_practice()
        second = self.upload_practice()
        self.assertNotEqual(first, second)
        status, _ = self.post_json("/api/measure", {"document": {}, "image_id": first})
        self.assertEqual(status, 409)
        status, _ = self.post_json("/api/measure", {"document": {}, "image_id": second})
        self.assertEqual(status, 200)

    def test_wrong_picture_sizes_are_refused(self):
        status, body = self.post_image(b"\x00" * 10, 4, 4)
        self.assertEqual(status, 400, body)
        status, body = self.post_image(b"", 0, 5)
        self.assertEqual(status, 400, body)
        status, _, _ = self.request(
            "POST", "/api/image?width=x&height=2", b"\x00\x00", {"Content-Type": "application/octet-stream"}
        )
        self.assertEqual(status, 400)
        status, _, _ = self.request(
            "POST",
            f"/api/image?width={screen.MAX_PIXELS}&height=2",
            b"\x00",
            {"Content-Type": "application/octet-stream"},
        )
        self.assertEqual(status, 400)


class FindTests(ServerCase):
    """The landmark finder as the screen calls it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.template = finder.load_template()
        cls.pixels = bytes(int(round(value)) for value in cls.template.values)

    def upload_template(self):
        status, body = self.post_image(self.pixels, self.template.width, self.template.height)
        self.assertEqual(status, 200, body)
        return body["image_id"]

    def test_schema_names_the_two_points_to_work_from(self):
        schema = self.get_json("/api/schema")
        self.assertEqual(schema["finder_anchors"], list(finder.ANCHORS))
        offered = {item["id"] for group in schema["groups"] if group["kind"] == "points" for item in group["items"]}
        self.assertLessEqual(set(schema["finder_anchors"]), offered)

    def test_points_are_proposed_for_the_held_picture(self):
        status, found = self.post_json("/api/find", {"image_id": self.upload_template()})
        self.assertEqual(status, 200, found)
        self.assertTrue(found["ok"])
        self.assertEqual(len(found["landmarks"]) - len(found["traced"]), 10)
        self.assertEqual(found["anchored"], [])
        for name, at in found["landmarks"].items():
            if name in found["traced"]:
                continue
            marked = self.template.landmarks[name][0]
            self.assertAlmostEqual(at[0], marked[0], delta=0.6, msg=name)
            self.assertAlmostEqual(at[1], marked[1], delta=0.6, msg=name)
        self.assertIn("tonsil_tip", found["traced"])
        self.assertEqual([line["measurement"] for line in found["lines"]], ["suprasellar_cistern_mm"])
        self.assertEqual(found["lines_not_proposed"], ["prepontine_cistern_mm"])

    def test_a_proposed_gap_line_measures_as_it_was_proposed(self):
        image_id = self.upload_template()
        status, found = self.post_json("/api/find", {"image_id": image_id})
        self.assertEqual(status, 200, found)
        line = found["lines"][0]
        sent = {
            "spacing_mm": 1.0,
            "landmarks": found["landmarks"],
            "gaps": [{"measurement": line["measurement"], "from": line["from"], "to": line["to"]}],
            "placed_by_program": list(found["landmarks"]) + [line["measurement"]],
        }
        status, result = self.post_json("/api/measure", {"document": sent, "image_id": image_id})
        self.assertEqual(status, 200, result)
        values = {entry["key"]: entry["value"] for entry in result["report"]["measurements"]}
        self.assertAlmostEqual(values["suprasellar_cistern_mm"], line["width_px"], delta=0.05)
        self.assertIn("suprasellar_cistern_mm", result["report"]["placed_by_program"])
        self.assertIn("suprasellar_cistern_mm", result["gap_edges"])
        self.assertEqual(sorted(found["titles"]), sorted(found["not_covered"]))
        self.assertEqual(found["titles"]["dens_tip"], screen.LANDMARK_LABELS["dens_tip"])

    def test_two_points_placed_by_hand_are_worked_from(self):
        anchors = {name: list(self.template.landmarks[name][0]) for name in finder.ANCHORS}
        status, found = self.post_json("/api/find", {"image_id": self.upload_template(), "anchors": anchors})
        self.assertEqual(status, 200, found)
        self.assertEqual(found["anchored"], list(finder.ANCHORS))
        self.assertEqual(len(found["landmarks"]) - len(found["traced"]), 8)
        self.assertTrue(set(found["not_covered"]).isdisjoint(finder.ANCHORS))
        self.assertFalse(set(found["landmarks"]) & set(finder.ANCHORS))

    def test_a_picture_that_is_not_a_head_gets_a_reason_and_no_points(self):
        status, body = self.post_image(practice.practice_bytes(), practice.WIDTH, practice.HEIGHT)
        self.assertEqual(status, 200, body)
        status, found = self.post_json("/api/find", {"image_id": body["image_id"]})
        self.assertEqual(status, 200, found)
        self.assertFalse(found["ok"])
        self.assertEqual(found["landmarks"], {})
        self.assertIn("corpus callosum", found["reason"])

    def test_bad_requests_are_explained(self):
        image_id = self.upload_template()
        status, body = self.post_json("/api/find", {"image_id": image_id, "region": [0, 0, 3, 3]})
        self.assertEqual(status, 400, body)
        self.assertIn("region", body["error"])
        status, body = self.post_json("/api/find", {"image_id": image_id, "anchors": [1, 2]})
        self.assertEqual(status, 400, body)
        status, body = self.post_json("/api/find", {"image_id": image_id, "anchors": {finder.ANCHORS[0]: [5, 5]}})
        self.assertEqual(status, 400, body)
        status, body = self.post_json("/api/find", [1])
        self.assertEqual(status, 400, body)

    def test_unknown_picture_id_asks_for_the_picture_again(self):
        self.upload_template()
        status, body = self.post_json("/api/find", {"image_id": "not-the-one"})
        self.assertEqual(status, 409, body)

    def test_points_placed_by_the_program_are_named_in_the_report(self):
        status, found = self.post_json("/api/find", {"image_id": self.upload_template()})
        self.assertEqual(status, 200, found)
        sent = {
            "spacing_mm": 1.0,
            "landmarks": found["landmarks"],
            "placed_by_program": list(found["landmarks"]),
        }
        status, result = self.post_json("/api/measure", {"document": sent})
        self.assertEqual(status, 200, result)
        self.assertIn("Placed by the program's landmark finder", result["text"])

    def test_upright_and_pixel_size_are_passed_on(self):
        image_id = self.upload_template()
        status, found = self.post_json("/api/find", {"image_id": image_id, "upright": True, "spacing_mm": 0.9})
        self.assertEqual(status, 200, found)
        self.assertTrue(found["ok"], found.get("reason"))
        # a pixel size that would make the head half as large again is refused, with the size named
        status, found = self.post_json("/api/find", {"image_id": image_id, "upright": True, "spacing_mm": 1.5})
        self.assertEqual(status, 200, found)
        self.assertFalse(found["ok"])
        self.assertIn("1.50", found["reason"])
        for bad in (0, -1, "1", True):
            status, body = self.post_json("/api/find", {"image_id": image_id, "spacing_mm": bad})
            self.assertEqual(status, 400, bad)

    def test_page_offers_the_finder(self):
        status, _, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b'data-action="find-points"', page)
        self.assertIn(b'data-action="find-in-box"', page)
        status, _, script = self.request("GET", "/screen.js")
        self.assertEqual(status, 200)
        self.assertIn(b"/api/find", script)
        self.assertIn(b"placed_by_program", script)


class MidlineTests(ServerCase):
    """The screen sends samples of every slice; the program says where they mirror best."""

    def stack(self, count, centre, cells=40):
        rng = random.Random(4)
        middle = [rng.random() for _ in range(cells)]
        edge = [rng.random() for _ in range(cells)]
        body = bytearray()
        for index in range(count):
            away = abs(index - centre) / 40.0
            body.extend(int(round(255 * ((1.0 - away) * a + away * b))) for a, b in zip(middle, edge))
        return bytes(body)

    def post(self, body, query):
        status, _, answer = self.request("POST", "/api/midline?" + query, body, {"Content-Type": "application/octet-stream"})
        return status, json.loads(answer.decode("utf-8"))

    def test_the_midline_of_a_stack_is_found(self):
        status, found = self.post(self.stack(30, 13), "slices=30&gap=1.5")
        self.assertEqual(status, 200, found)
        self.assertEqual(found["position"], 13.0)
        self.assertGreater(found["symmetry"], 0.95)
        self.assertEqual(found["slice_mm"], 1.5)
        self.assertEqual(found["off_midline_from_mm"], 2.5)
        self.assertEqual(found["note"], "")
        status, found = self.post(self.stack(16, 7.5), "slices=16&gap=4")
        self.assertEqual(status, 200, found)
        self.assertEqual(found["position"], 7.5)
        self.assertEqual(found["off_midline_from_mm"], 3.0)

    def test_a_stack_that_mirrors_nowhere_carries_a_note(self):
        rng = random.Random(8)
        body = bytes(rng.randrange(256) for _ in range(30 * 60))
        status, found = self.post(body, "slices=30&gap=1")
        self.assertEqual(status, 200, found)
        self.assertLess(found["symmetry"], 0.5)
        self.assertIn("not much alike", found["note"])

    def test_bad_requests_are_refused_in_words(self):
        body = self.stack(30, 13)
        for query in ("slices=30", "gap=1", "slices=x&gap=1", "slices=30&gap=0", "slices=30&gap=nan", "slices=0&gap=1", "slices=99999&gap=1"):
            status, answer = self.post(body, query)
            self.assertEqual(status, 400, query)
            self.assertIn("error", answer)
        status, answer = self.post(body, "slices=7&gap=1")  # 1200 bytes do not divide by 7
        self.assertEqual(status, 400)
        self.assertIn("divide", answer["error"])
        status, answer = self.post(self.stack(5, 2), "slices=5&gap=1")
        self.assertEqual(status, 400)
        self.assertIn("too few slices", answer["error"])
        status, _, _ = self.request("POST", "/api/midline?slices=30&gap=1", b"{}", {"Content-Type": "application/json"})
        self.assertEqual(status, 415)

    def test_page_offers_the_midline_slice(self):
        _, _, page = self.request("GET", "/")
        self.assertIn(b'data-action="midline-slice"', page)
        _, _, script = self.request("GET", "/screen.js")
        self.assertIn(b"/api/midline", script)
        self.assertIn(b"to one side of the midline", script)


class PracticeTests(unittest.TestCase):
    def test_size_and_marks(self):
        rows = practice.practice_rows()
        self.assertEqual(len(rows), practice.HEIGHT)
        self.assertTrue(all(len(row) == practice.WIDTH for row in rows))
        for x, y in practice.CROSSES.values():
            self.assertEqual(rows[y][x], practice.BRIGHT)
        self.assertEqual(rows[practice.BAR_Y][practice.BAR_X0], practice.BRIGHT)
        self.assertEqual(rows[practice.BAR_Y][practice.BAR_X0 + practice.BAR_LENGTH], practice.BRIGHT)
        self.assertEqual(rows[practice.BAR_Y][practice.BAR_X0 - 1], practice.BACKGROUND)
        self.assertEqual(rows[practice.BAR_Y][practice.BAR_X0 + practice.BAR_LENGTH + 1], practice.BACKGROUND)
        self.assertEqual(rows[40][180], practice.DARK)

    def test_guide_states_the_known_values(self):
        text = " ".join(practice.guide())
        self.assertIn("not anatomy", text)
        self.assertIn("4.00 mm", text)
        self.assertIn("6.00 mm", text)
        self.assertIn("3.00 mm", text)


class CommandTests(unittest.TestCase):
    def test_screen_command_is_listed(self):
        parser = cli.build_parser()
        args = parser.parse_args(["screen", "--port", "0", "--no-browser"])
        self.assertEqual(args.command, "screen")
        self.assertEqual(args.port, 0)
        self.assertTrue(args.no_browser)

    def test_make_server_falls_back_to_a_free_port(self):
        first = screen.make_server()
        try:
            second = screen.make_server()
            try:
                self.assertNotEqual(first.server_port, second.server_port)
            finally:
                second.server_close()
        finally:
            first.server_close()

    def test_a_named_port_that_is_taken_is_an_error(self):
        first = screen.ScreenServer(0)
        try:
            with self.assertRaises(OSError):
                screen.make_server(first.server_port)
        finally:
            first.server_close()


if __name__ == "__main__":
    unittest.main()
