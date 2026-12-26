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
from isophoricbrain import cli, titles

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
        self.assertIn("67 reference row(s).", out)
        self.assertIn("retrocerebellar_csf_ap_mm", out)

    def test_one_measurement(self):
        code, out, _ = run("references", "--measurement", "pb_c2_distance_mm")
        self.assertEqual(code, 0)
        self.assertIn("3 reference row(s).", out)
        self.assertIn("cut-off: >= 9.0 mm", out)
        self.assertIn("cut-off: > 7.78 mm", out)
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
        self.assertEqual(len(data["comparisons"]), 9)
        self.assertIsNone(data["bern"])
        self.assertIn("does not diagnose", data["notice"])
        self.assertEqual(data["person"], {"age_years": None, "sex": None})
        self.assertIn("not diagnoses", data["leads_note"])
        self.assertEqual(len(data["leads"]), 11)
        self.assertEqual([lead["status"] for lead in data["leads"]].count("lead"), 0)

    def test_age_and_sex(self):
        path = self.write(
            {
                "spacing_mm": 0.5,
                "age_years": 45,
                "sex": "female",
                "landmarks": {"pituitary_top": [10, 10], "pituitary_bottom": [10, 27]},
            }
        )
        code, out, err = run("measure", "--landmarks", path, "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["person"], {"age_years": 45.0, "sex": "female"})
        applies = {c["reference"]["id"]: c["applies"] for c in data["comparisons"]}
        self.assertIs(applies["suzuki1990_pituitary_height_women"], True)
        self.assertIs(applies["suzuki1990_pituitary_height_men"], False)
        # 8.5 mm: past the Dobrocky cut-off, under the Suzuki one for females.
        by_name = {lead["condition"]: lead for lead in data["leads"]}
        self.assertEqual(by_name["Tall pituitary gland (the source names no cause)"]["status"], "within")
        # The command line overrides the file.
        code, out, err = run("measure", "--landmarks", path, "--json", "--sex", "male", "--age", "50")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["person"], {"age_years": 50.0, "sex": "male"})
        by_name = {lead["condition"]: lead for lead in data["leads"]}
        self.assertEqual(by_name["Tall pituitary gland (the source names no cause)"]["status"], "lead")
        code, out, _ = run("measure", "--landmarks", path, "--sex", "male")
        self.assertIn("Person scanned: age 45, male", out)
        self.assertIn("Leads for the clinician", out)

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
            "bad age": ({"spacing_mm": 1, "age_years": "forty"}, "age_years must be a number"),
            "age out of range": ({"spacing_mm": 1, "age_years": 400}, "between 0 and 130"),
            "bad sex": ({"spacing_mm": 1, "sex": "woman"}, "sex must be"),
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


@unittest.skipUnless(HAVE_PILLOW, "Pillow is not installed")
class FindCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image

        from isophoricbrain import finder

        cls.finder = finder
        cls.template = finder.load_template()
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.picture = os.path.join(cls.folder.name, "midline.png")
        image = Image.new("L", (cls.template.width, cls.template.height))
        image.putdata([int(round(value)) for value in cls.template.values])
        image.save(cls.picture)
        cls.blank = os.path.join(cls.folder.name, "blank.png")
        Image.new("L", (200, 180)).save(cls.blank)

    def test_points_are_listed(self):
        code, out, err = run("find", self.picture)
        self.assertEqual(code, 0, err)
        self.assertIn("Not a medical device. Does not diagnose.", out)
        self.assertIn("The face is to the left.", out)
        for name in self.template.landmarks:
            if name in self.finder.GUIDES:
                self.assertNotIn(f"  {titles.point_title(name)}: ", out)
            else:
                self.assertIn(f"  {titles.POINTS[name]}: ", out)
        for name in titles.POINTS:
            if "_" in name:  # "basion" and "opisthion" are words of their own
                self.assertNotIn(name, out)
        self.assertIn("Proposed points at the skull base and on C2", out)
        self.assertIn("  Cerebellar tonsil, tip: ", out)
        self.assertIn("Points not proposed", out)
        self.assertIn("  Basion (front edge of the foramen magnum)", out)
        self.assertIn("Proposed gap lines", out)
        self.assertRegex(out, r"  Suprasellar cistern: [\d.]+, [\d.]+ to [\d.]+, [\d.]+  \(gap")
        self.assertIn("Gap lines not proposed", out)
        self.assertIn("  Prepontine cistern: ", out)
        self.assertIn("Ruler lines: the ruler lines are not drawn by the program", out)
        self.assertIn("Check each one", out)

    def test_document_goes_to_the_measure_command(self):
        code, out, err = run("find", self.picture, "--spacing", "1", "--document")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["spacing_mm"], [1.0, 1.0])
        self.assertEqual(data["placed_by_program"], list(data["landmarks"]) + ["suprasellar_cistern_mm"])
        self.assertEqual([gap["measurement"] for gap in data["gaps"]], ["suprasellar_cistern_mm"])
        path = os.path.join(self.folder.name, "found.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(out)
        code, out, err = run("measure", "--landmarks", path, "--image", self.picture)
        self.assertEqual(code, 0, err)
        self.assertIn("pituitary_height_mm", out)
        self.assertIn("suprasellar_cistern_mm", out)
        self.assertIn("Placed by the program's landmark finder", out)

    def test_json_holds_the_whole_result(self):
        code, out, err = run("find", self.picture, "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["landmarks"]) - len(data["traced"]), 10)
        self.assertIn("tonsil_tip", data["traced"])
        self.assertIn("dens_tip", data["not_covered"])
        self.assertEqual([line["measurement"] for line in data["lines"]], ["suprasellar_cistern_mm"])
        self.assertEqual(data["lines_not_proposed"], ["prepontine_cistern_mm"])

    def test_two_points_given_by_hand(self):
        genu, splenium = (self.template.landmarks[name][0] for name in self.finder.ANCHORS)
        code, out, err = run(
            "find", self.picture, "--genu", f"{genu[0]},{genu[1]}", "--splenium", f"{splenium[0]},{splenium[1]}",
            "--document",
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        for name in self.template.landmarks:
            if name not in self.finder.GUIDES:
                self.assertIn(name, data["landmarks"])
        self.assertEqual(data["landmarks"]["cc_genu_anterior"], list(genu))
        self.assertEqual(len([name for name in data["placed_by_program"] if name in self.template.landmarks]), 8)
        self.assertNotIn("cc_genu_anterior", data["placed_by_program"])
        code, out, err = run("find", self.picture, "--genu", "60,110", "--splenium", "140,100")
        self.assertEqual(code, 0, err)
        self.assertIn("Worked from the two points given", out)

    def test_one_of_the_two_points_alone_is_an_error(self):
        code, out, err = run("find", self.picture, "--genu", "60,110")
        self.assertEqual(code, 1)
        self.assertIn("--genu and --splenium together", err)

    def test_a_picture_that_is_refused(self):
        code, out, err = run("find", self.blank)
        self.assertEqual(code, 1)
        self.assertIn("No points proposed.", out)
        self.assertIn("corpus callosum", out)
        code, out, err = run("find", self.blank, "--document")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("no points proposed", err)

    def test_bad_arguments(self):
        code, out, err = run("find", self.picture, "--region", "1,2,3")
        self.assertEqual(code, 2)
        code, out, err = run("find", self.picture, "--json", "--document")
        self.assertEqual(code, 2)
        code, out, err = run("find", os.path.join(self.folder.name, "missing.png"))
        self.assertEqual(code, 1)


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

    def test_the_reference_marks_are_not_said_to_be_made_by_hand_or_by_other_people(self):
        folder = os.path.dirname(isophoricbrain.__file__)
        names = ["finder.py", "skullbase.py", "margins.py", "screen/screen.js", "screen/index.html", "data/point_accuracy.json"]
        texts = {"README.md": self.readme}
        for name in names:
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                texts[name] = handle.read()
        for name, text in texts.items():
            for phrase in ("hand-marked", "hand mark", "marked by hand", "marks by other people", "placed by people"):
                self.assertNotIn(phrase, " ".join(text.split()), name)

    def test_required_statements(self):
        for phrase in (
            "not a medical device",
            "not for diagnosis",
            "The landmark finder is not accurate enough to be relied on",
            "Check every point it places",
            "made by software, not by a person",
            "No radiologist or other clinician made or checked these marks",
            "is not a validation",
            "tends to report the average, not the person",
            "does not rule out a low tonsil",
            "Children have not been tested",
            "it holds no scan",
            "CC BY 4.0",
            "Every point is a proposal",
            "screen-captured",
            "Apache-2.0",
        ):
            self.assertIn(phrase, " ".join(self.readme.split()))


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
