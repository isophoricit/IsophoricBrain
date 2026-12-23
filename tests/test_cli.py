import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

import isophoricbrain
from isophoricbrain import cli

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic import band_image  # noqa: E402

HAVE_PILLOW = importlib.util.find_spec("PIL") is not None
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "examples", "landmarks.example.json")


def run(*argv):
    """Run the command line; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


class TopLevelTests(unittest.TestCase):
    def test_no_command_prints_help(self):
        code, out, _ = run()
        self.assertEqual(code, 2)
        self.assertIn("usage: isophoricbrain", out)
        self.assertIn("Not a medical device", out)

    def test_version(self):
        code, out, _ = run("--version")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), f"isophoricbrain {isophoricbrain.__version__}")

    def test_unknown_command(self):
        code, _, err = run("segment")
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)

    def test_module_entry_point_without_pillow_loaded(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            [os.path.join(ROOT, "src")] + [p for p in [env.get("PYTHONPATH")] if p]
        )
        done = subprocess.run(
            [sys.executable, "-m", "isophoricbrain", "compare", "pituitary_height_mm", "5"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("pituitary_height_mm = 5.00 mm", done.stdout)
        check = (
            "import sys, isophoricbrain.cli, isophoricbrain.measure, isophoricbrain.report; "
            "sys.exit(1 if 'PIL' in sys.modules else 0)"
        )
        done = subprocess.run([sys.executable, "-c", check], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, "Pillow was imported without an image being read")


class ReferencesCommandTests(unittest.TestCase):
    def test_full_table(self):
        code, out, err = run("references")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("20 reference row(s).", out)
        self.assertIn("retrocerebellar_csf_ap_mm", out)

    def test_one_measurement(self):
        code, out, _ = run("references", "--measurement", "pb_c2_distance_mm")
        self.assertEqual(code, 0)
        self.assertIn("2 reference row(s).", out)
        self.assertIn("cut-off: >= 9.0 mm", out)
        self.assertIn("https://pubmed.ncbi.nlm.nih.gov/10069589/", out)
        self.assertNotIn("suprasellar", out)

    def test_unknown_measurement(self):
        code, out, err = run("references", "--measurement", "nothing_mm")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("no reference row", err)
        self.assertIn("Known keys:", err)


class CompareCommandTests(unittest.TestCase):
    def test_outside_cutoff(self):
        code, out, _ = run("compare", "suprasellar_cistern_mm", "3.5")
        self.assertEqual(code, 0)
        self.assertIn("suprasellar_cistern_mm = 3.50 mm", out)
        self.assertIn("outside the published cut-off (<= 4.0 mm;", out)
        self.assertIn("does not diagnose", out)

    def test_within(self):
        code, out, _ = run("compare", "suprasellar_cistern_mm", "6.0")
        self.assertEqual(code, 0)
        self.assertIn("within the published range (cut-off <= 4.0 mm;", out)
        self.assertNotIn("outside", out)

    def test_negative_value(self):
        code, out, _ = run("compare", "dens_above_mcrae_mm", "-5.5")
        self.assertEqual(code, 0)
        self.assertIn("dens_above_mcrae_mm = -5.50 mm", out)
        self.assertIn("within the published range (cut-off > 0 mm;", out)

    def test_unknown_key(self):
        code, _, err = run("compare", "nothing_mm", "1")
        self.assertEqual(code, 1)
        self.assertIn("no reference row", err)

    def test_value_must_be_a_number(self):
        code, _, err = run("compare", "pituitary_height_mm", "tall")
        self.assertEqual(code, 2)
        self.assertIn("invalid float value", err)


class BernCommandTests(unittest.TestCase):
    def test_distances_only(self):
        code, out, _ = run("bern", "--suprasellar", "3.2", "--prepontine", "4.6", "--mamillopontine", "7.2")
        self.assertEqual(code, 0)
        self.assertIn("Points from assessed items: 3", out)
        self.assertIn("Total: between 3 and 8", out)
        self.assertIn("absent: intermediate probability", out)
        self.assertIn("present: high probability", out)
        self.assertIn("https://www.ajnr.org/content/46/9/1925", out)

    def test_complete(self):
        code, out, _ = run(
            "bern", "--suprasellar", "4.0", "--prepontine", "5.0", "--mamillopontine", "6.5",
            "--enhancement", "yes", "--engorgement", "no", "--subdural", "no",
        )
        self.assertEqual(code, 0)
        self.assertIn("Total: 6", out)
        self.assertIn("Class: high probability of a spinal CSF leak (total 5 or more)", out)

    def test_all_absent(self):
        code, out, _ = run(
            "bern", "--suprasellar", "7", "--prepontine", "7", "--mamillopontine", "8",
            "--enhancement", "no", "--engorgement", "no", "--subdural", "no",
        )
        self.assertEqual(code, 0)
        self.assertIn("Total: 0", out)
        self.assertIn("Class: low probability", out)

    def test_nothing_given(self):
        code, out, _ = run("bern")
        self.assertEqual(code, 0)
        self.assertIn("Total: between 0 and 9", out)

    def test_bad_choice_and_bad_distance(self):
        code, _, err = run("bern", "--enhancement", "maybe")
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)
        code, _, err = run("bern", "--suprasellar", "-3")
        self.assertEqual(code, 1)
        self.assertIn("error:", err)


class MeasureCommandTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def write(self, data, name="landmarks.json"):
        path = os.path.join(self.folder.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            if isinstance(data, str):
                handle.write(data)
            else:
                json.dump(data, handle)
        return path

    def test_example_file(self):
        code, out, err = run("measure", "--landmarks", EXAMPLE)
        self.assertEqual(code, 0, err)
        self.assertIn("Pixel spacing: 0.5 x 0.5 mm", out)
        self.assertIn("mamillopontine_distance_mm", out)
        self.assertIn("suprasellar_cistern_mm: no image supplied", out)
        self.assertIn("Outside a published cut-off (worth a specialist's look)", out)
        self.assertIn("does not diagnose", out)

    def test_example_file_is_marked_synthetic(self):
        with open(EXAMPLE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertIn("Synthetic", data["comment"])
        self.assertIn("not taken from any scan", data["comment"])

    def test_json_output(self):
        path = self.write({"landmarks": {"pituitary_top": [10, 10], "pituitary_bottom": [10, 22]}})
        code, out, _ = run("measure", "--landmarks", path, "--spacing", "0.5", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["software"], "isophoricbrain")
        self.assertEqual(data["version"], isophoricbrain.__version__)
        self.assertEqual(data["spacing_mm"], [0.5, 0.5])
        self.assertEqual(data["measurements"][0]["key"], "pituitary_height_mm")
        self.assertAlmostEqual(data["measurements"][0]["value"], 6.0)
        self.assertEqual(len(data["comparisons"]), 3)
        self.assertIsNone(data["bern"])
        self.assertIn("does not diagnose", data["notice"])

    def test_command_line_spacing_overrides_the_file(self):
        path = self.write(
            {"spacing_mm": 1.0, "landmarks": {"pituitary_top": [10, 10], "pituitary_bottom": [10, 22]}}
        )
        _, out, _ = run("measure", "--landmarks", path, "--json")
        self.assertAlmostEqual(json.loads(out)["measurements"][0]["value"], 12.0)
        _, out, _ = run("measure", "--landmarks", path, "--spacing", "0.5", "--json")
        self.assertAlmostEqual(json.loads(out)["measurements"][0]["value"], 6.0)
        _, out, _ = run("measure", "--landmarks", path, "--spacing", "0.5,0.25", "--json")
        data = json.loads(out)
        self.assertEqual(data["spacing_mm"], [0.5, 0.25])
        self.assertAlmostEqual(data["measurements"][0]["value"], 3.0)

    def test_anisotropic_spacing_in_the_file(self):
        path = self.write(
            {"spacing_mm": [0.5, 0.25], "landmarks": {"pituitary_top": [10, 10], "pituitary_bottom": [10, 22]}}
        )
        _, out, _ = run("measure", "--landmarks", path, "--json")
        self.assertAlmostEqual(json.loads(out)["measurements"][0]["value"], 3.0)

    def test_values_findings_and_inferior_direction(self):
        path = self.write(
            {
                "spacing_mm": 0.5,
                "inferior_direction": "up",
                "landmarks": {"basion": [100, 200], "opisthion": [140, 200], "tonsil_tip": [120, 212]},
                "values": {"suprasellar_cistern_mm": 3.0},
                "findings": {"pachymeningeal_enhancement": True, "venous_sinus_engorgement": None},
            }
        )
        code, out, err = run("measure", "--landmarks", path, "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        values = {m["key"]: m["value"] for m in data["measurements"]}
        self.assertAlmostEqual(values["tonsil_below_foramen_magnum_mm"], -6.0)
        self.assertEqual(values["suprasellar_cistern_mm"], 3.0)
        self.assertEqual(data["bern"]["points"], 4)
        self.assertEqual(data["outside_published_cutoff"], ["suprasellar_cistern_mm"])

    def test_errors(self):
        cases = {
            "no spacing": ({"landmarks": {}}, "no pixel spacing"),
            "bad landmark": ({"spacing_mm": 1, "landmarks": {"basion": [1]}}, "pair of numbers"),
            "unknown entry": ({"spacing_mm": 1, "landmark": {}}, "unknown entry"),
            "bad finding": ({"spacing_mm": 1, "findings": {"pachymeningeal_enhancement": "yes"}}, "true, false or null"),
            "unknown finding": ({"spacing_mm": 1, "findings": {"enhancement": True}}, "unknown Bern item"),
            "not an object": ([1, 2], "JSON object"),
            "bad spacing": ({"spacing_mm": 0, "landmarks": {}}, "spacing"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(case=name):
                code, out, err = run("measure", "--landmarks", self.write(data))
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn(message, err)

    def test_missing_file_and_broken_json(self):
        code, _, err = run("measure", "--landmarks", os.path.join(self.folder.name, "absent.json"))
        self.assertEqual(code, 1)
        self.assertIn("error:", err)
        code, _, err = run("measure", "--landmarks", self.write("{not json", "broken.json"))
        self.assertEqual(code, 1)
        self.assertIn("error:", err)

    def test_landmarks_argument_is_required(self):
        code, _, err = run("measure")
        self.assertEqual(code, 2)
        self.assertIn("--landmarks", err)

    def test_bad_spacing_argument(self):
        path = self.write({"landmarks": {}})
        for bad in ("zero", "0", "1,2,3"):
            with self.subTest(bad=bad):
                code, _, err = run("measure", "--landmarks", path, "--spacing", bad)
                self.assertEqual(code, 2)
                self.assertIn("spacing", err)

    @unittest.skipUnless(HAVE_PILLOW, "Pillow is not installed")
    def test_gap_measured_on_an_image(self):
        from PIL import Image

        rows = band_image(80, 80, (40.0, 40.0), 0.0, 7.0, 30.0, 190.0)
        image_path = os.path.join(self.folder.name, "synthetic.png")
        image = Image.new("L", (80, 80))
        image.putdata([int(round(v)) for row in rows for v in row])
        image.save(image_path)
        path = self.write(
            {
                "spacing_mm": 0.5,
                "landmarks": {"above": [40, 25], "below": [40, 55]},
                "gaps": [
                    {"measurement": "suprasellar_cistern_mm", "from": "above", "to": "below"},
                    {"measurement": "prepontine_cistern_mm", "from": [10, 5], "to": [70, 5]},
                ],
            }
        )
        code, out, err = run("measure", "--landmarks", path, "--image", image_path, "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        (m,) = data["measurements"]
        self.assertEqual(m["key"], "suprasellar_cistern_mm")
        self.assertEqual(m["method"], "gap")
        self.assertAlmostEqual(m["value"], 3.5, delta=0.15)
        self.assertEqual(data["skipped"][0]["key"], "prepontine_cistern_mm")
        self.assertEqual(data["bern"]["points"], 2)
        self.assertEqual(data["outside_published_cutoff"], ["suprasellar_cistern_mm"])

        code, out, _ = run("measure", "--landmarks", path, "--image", image_path)
        self.assertEqual(code, 0)
        self.assertIn("on the image from above to below; dark gap, half-height edges", out)

    def test_missing_image_file(self):
        path = self.write({"spacing_mm": 0.5, "landmarks": {}})
        code, _, err = run(
            "measure", "--landmarks", path, "--image", os.path.join(self.folder.name, "absent.png")
        )
        self.assertEqual(code, 1)
        self.assertIn("error:", err)


class ReadmeTests(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "README.md"), "r", encoding="utf-8") as handle:
            self.readme = handle.read()

    def command_blocks(self):
        blocks = []
        for chunk in self.readme.split("```")[1::2]:
            lines = chunk.strip("\n").splitlines()
            if lines and lines[0].startswith("$ isophoricbrain "):
                blocks.append((lines[0][len("$ isophoricbrain "):].split(), lines[1:]))
        return blocks

    def test_example_outputs_match_the_program(self):
        blocks = self.command_blocks()
        self.assertEqual(len(blocks), 4)
        previous = os.getcwd()
        os.chdir(ROOT)
        self.addCleanup(os.chdir, previous)
        for argv, expected in blocks:
            with self.subTest(command=" ".join(argv)):
                code, out, err = run(*argv)
                self.assertEqual(code, 0, err)
                actual = out.rstrip("\n").splitlines()
                if not any("[..." in line for line in expected):
                    self.assertEqual(actual, expected)
                    continue
                # A shortened block: every line shown must appear, in order.
                position = 0
                for line in expected:
                    if "[..." in line:
                        continue
                    self.assertIn(line, actual[position:])
                    position = actual.index(line, position) + 1

    def test_table_names_and_sources_are_documented(self):
        from isophoricbrain import measure, references

        for definition in measure.MEASUREMENTS:
            self.assertIn(f"`{definition.key}`", self.readme)
        for name in measure.landmark_names():
            self.assertIn(f"`{name}`", self.readme)
        for row in references.load_references():
            self.assertIn(f"`{row.measurement}`", self.readme)
            self.assertIn(row.url, self.readme)

    def test_required_statements(self):
        for phrase in (
            "not a medical device",
            "not for diagnosis",
            "Automatic landmark detection is\nplanned and is not present",
            "screen-captured",
            "Apache-2.0",
        ):
            self.assertIn(phrase, self.readme)


class PackagingTests(unittest.TestCase):
    def test_version_matches_pyproject(self):
        try:
            import tomllib
        except ImportError:
            self.skipTest("tomllib needs Python 3.11 or later")
        with open(os.path.join(ROOT, "pyproject.toml"), "rb") as handle:
            project = tomllib.load(handle)["project"]
        self.assertEqual(project["version"], isophoricbrain.__version__)
        self.assertEqual(project["name"], "isophoricbrain")
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["optional-dependencies"]["image"], ["Pillow"])
        self.assertEqual(project["scripts"]["isophoricbrain"], "isophoricbrain.cli:main")


if __name__ == "__main__":
    unittest.main()
