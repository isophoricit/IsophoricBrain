"""Command line interface.

    isophoricbrain references [--measurement KEY]
    isophoricbrain compare KEY VALUE
    isophoricbrain bern [--suprasellar MM] [--prepontine MM] [--mamillopontine MM]
                        [--enhancement yes|no|unknown] [--engorgement yes|no|unknown]
                        [--subdural yes|no|unknown]
    isophoricbrain measure --landmarks FILE.json [--spacing MM] [--image FILE] [--json]
    isophoricbrain find IMAGE [--region X0,Y0,X1,Y1] [--genu X,Y --splenium X,Y] [--spacing MM]
    isophoricbrain find SCAN.nii.gz [--slice N]
                        [--document | --json]
    isophoricbrain screen [--port N] [--no-browser]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional, Sequence

from . import __version__, bern, document, geometry, profile, references, report

_TRISTATE = {"yes": True, "no": False, "unknown": None}


def _spacing_argument(text: str):
    parts = text.replace("x", ",").split(",")
    try:
        numbers = [float(part) for part in parts]
    except ValueError:
        raise argparse.ArgumentTypeError("spacing must be a number, or two numbers as SX,SY") from None
    if len(numbers) == 1:
        numbers = numbers * 2
    if len(numbers) != 2:
        raise argparse.ArgumentTypeError("spacing must be a number, or two numbers as SX,SY")
    try:
        return geometry.normalize_spacing(numbers)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _region_argument(text: str):
    try:
        numbers = [float(part) for part in text.split(",")]
    except ValueError:
        numbers = []
    if len(numbers) != 4:
        raise argparse.ArgumentTypeError("region must be four numbers as X0,Y0,X1,Y1")
    return numbers


def _point_argument(text: str):
    try:
        numbers = [float(part) for part in text.split(",")]
    except ValueError:
        numbers = []
    if len(numbers) != 2:
        raise argparse.ArgumentTypeError("a point must be two numbers as X,Y")
    return numbers


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="isophoricbrain",
        description=(
            "Measurements on the midline sagittal view of a brain MRI, compared with "
            "published reference values. Not a medical device; does not diagnose."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = commands.add_parser("references", help="list the reference table")
    p.add_argument("--measurement", metavar="KEY", help="show the rows for one measurement key only")

    p = commands.add_parser("compare", help="compare one value with the reference table")
    p.add_argument("key", metavar="KEY", help="measurement key, for example pituitary_height_mm")
    p.add_argument("value", metavar="VALUE", type=float, help="measured value")

    p = commands.add_parser(
        "bern", help="Bern score for spontaneous intracranial hypotension (Dobrocky 2019)"
    )
    p.add_argument("--suprasellar", metavar="MM", type=float, help="suprasellar cistern in mm")
    p.add_argument("--prepontine", metavar="MM", type=float, help="prepontine cistern in mm")
    p.add_argument("--mamillopontine", metavar="MM", type=float, help="mamillopontine distance in mm")
    for flag, text in (
        ("--enhancement", "pachymeningeal enhancement"),
        ("--engorgement", "venous sinus engorgement"),
        ("--subdural", "subdural fluid collection"),
    ):
        p.add_argument(flag, choices=sorted(_TRISTATE), default="unknown", help=f"{text} (default: unknown)")

    p = commands.add_parser("measure", help="derive measurements from a landmarks file and compare them")
    p.add_argument("--landmarks", metavar="FILE.json", required=True, help="landmarks file")
    p.add_argument(
        "--spacing",
        metavar="MM",
        type=_spacing_argument,
        help="pixel size in mm, one number or SX,SY; overrides spacing_mm in the file",
    )
    p.add_argument(
        "--image",
        metavar="FILE",
        help="grayscale image for the gap measurements (needs Pillow), or the scan file (.nii, .nii.gz) that "
        "find SCAN --document was run on, from which the same slice is cut again",
    )
    p.add_argument(
        "--age",
        metavar="YEARS",
        type=float,
        help="age of the person scanned, so rows for another age are not applied; overrides age_years in the file",
    )
    p.add_argument(
        "--sex",
        choices=("female", "male"),
        help="sex of the person scanned, so rows for the other sex are not applied; overrides sex in the file",
    )
    p.add_argument("--json", action="store_true", help="print the result as JSON")

    p = commands.add_parser(
        "find",
        help="propose the landmark points for a T1-weighted midline picture (needs Pillow), "
        "or for a NIfTI scan file, whose midline slice the program then chooses itself",
    )
    p.add_argument(
        "image",
        metavar="IMAGE",
        help="picture of the midline sagittal view, or a scan file (.nii, .nii.gz)",
    )
    p.add_argument(
        "--slice",
        metavar="N",
        type=int,
        help="for a scan file: use slice N (counted from 0, left to right in the file) "
        "instead of the midline slice the program finds (to see the slices, open the file on the measuring screen)",
    )
    p.add_argument(
        "--region",
        metavar="X0,Y0,X1,Y1",
        type=_region_argument,
        help="box round the head in picture pixels, for a picture that shows other things too",
    )
    p.add_argument(
        "--spacing",
        metavar="MM",
        type=_spacing_argument,
        help="pixel size in mm, one number or SX,SY; put into the landmarks document, and used to check "
        "that the head the finder laid down is the size of a head",
    )
    p.add_argument(
        "--genu",
        metavar="X,Y",
        type=_point_argument,
        help="front-most point of the corpus callosum, placed by you; give it with --splenium "
        "and the finder works from those two points instead of matching the whole head",
    )
    p.add_argument(
        "--splenium",
        metavar="X,Y",
        type=_point_argument,
        help="rear-most point of the corpus callosum, placed by you (see --genu)",
    )
    output = p.add_mutually_exclusive_group()
    output.add_argument(
        "--document",
        action="store_true",
        help="print a landmarks document for the measure command (the program writes no file; redirect the output to keep it)",
    )
    output.add_argument("--json", action="store_true", help="print the full result as JSON")

    p = commands.add_parser(
        "screen", help="open the measuring screen in a web browser (runs on this computer only)"
    )
    p.add_argument(
        "--port",
        metavar="N",
        type=int,
        help="port to listen on (default: 8733, or a free port when 8733 is taken)",
    )
    p.add_argument("--no-browser", action="store_true", help="do not open a web browser")
    return parser


def _command_references(args, out) -> int:
    if args.measurement:
        rows = references.find(args.measurement)
        if not rows:
            return _unknown_key(args.measurement)
    else:
        rows = references.load_references()
    print(report.render_references_text(rows), file=out)
    return 0


def _unknown_key(key: str) -> int:
    print(f"error: no reference row for measurement key {key!r}.", file=sys.stderr)
    print("Known keys: " + ", ".join(references.measurement_keys()), file=sys.stderr)
    return 1


def _command_compare(args, out) -> int:
    comparisons = references.compare(args.key, args.value)
    if not comparisons:
        return _unknown_key(args.key)
    print(report.render_comparisons_text(args.key, args.value, comparisons), file=out)
    return 0


def _command_bern(args, out) -> int:
    result = bern.bern_score(
        pachymeningeal_enhancement=_TRISTATE[args.enhancement],
        venous_sinus_engorgement=_TRISTATE[args.engorgement],
        suprasellar_cistern=args.suprasellar,
        subdural_fluid_collection=_TRISTATE[args.subdural],
        prepontine_cistern=args.prepontine,
        mamillopontine_distance=args.mamillopontine,
    )
    print(report.render_bern_text(result), file=out)
    return 0


def _measure_image(name: str, data):
    """The picture the gap lines are measured on: a picture file, or the slice of a scan file that was used."""
    from . import volume

    if not volume.is_scan_name(name):
        return profile.load_grayscale(name)
    picture = volume.cut_again(name, data.get("slice") or {})
    return picture.pixels, picture.width, picture.height


def _command_measure(args, out) -> int:
    with open(args.landmarks, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    document.check_document(data)
    if args.age is not None:
        data["age_years"] = args.age
    if args.sex is not None:
        data["sex"] = args.sex
    if args.spacing is None and data.get("spacing_mm") is None:
        raise ValueError("no pixel spacing: give --spacing MM or spacing_mm in the landmarks file")
    image = _measure_image(args.image, data) if args.image else None
    built = document.measure_document(data, spacing=args.spacing, image=image)
    print(report.render_json(built) if args.json else report.render_text(built), file=out)
    return 0


def _command_find(args, out) -> int:
    from . import finder, volume

    if (args.genu is None) != (args.splenium is None):
        raise ValueError("give --genu and --splenium together")
    anchors = None
    if args.genu is not None:
        anchors = dict(zip(finder.ANCHORS, (args.genu, args.splenium)))
    spacing = args.spacing
    cut = None
    if volume.is_scan_name(args.image):
        # A scan file: the program chooses the midline slice, and the file gives the pixel size.
        result, cut = volume.find_in_scan(args.image, args.slice, region=args.region, anchors=anchors)
        spacing = cut.spacing_mm
    else:
        if args.slice is not None:
            raise ValueError("--slice is for a scan file (.nii, .nii.gz)")
        rows, width, height = profile.load_grayscale(args.image)
        # With the pixel size the finder also checks that the head it laid down is the size of a head.
        result = finder.find(rows, width, height, region=args.region, anchors=anchors, spacing_mm=spacing)
    if args.document:
        if not result.ok:
            raise ValueError(f"no points proposed: {result.reason}")
        data = finder.as_document(result, spacing)
        if cut is not None:
            data["comment"] += " " + report.scan_slice_sentence(cut.as_dict())
            data["slice"] = cut.record()
        if anchors:
            # The two points given go into the document as well, as placed by hand.
            data["landmarks"] = {**{name: list(at) for name, at in anchors.items()}, **data["landmarks"]}
        print(json.dumps(data, indent=2), file=out)
    elif args.json:
        found = result.as_dict()
        if cut is not None:
            found["scan"] = cut.as_dict()
        print(json.dumps(found, indent=2), file=out)
    else:
        if cut is not None:
            print(report.render_scan_slice_text(cut.as_dict()), file=out)
            print("", file=out)
        print(report.render_find_text(result.as_dict()), file=out)
    return 0 if result.ok else 1


def _command_screen(args, out) -> int:
    from . import screen

    return screen.serve(port=args.port, open_browser=not args.no_browser, out=out)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the command line. Returns the exit code (0 on success)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "references": _command_references,
        "compare": _command_compare,
        "bern": _command_bern,
        "measure": _command_measure,
        "find": _command_find,
        "screen": _command_screen,
    }
    if args.command is None:
        parser.print_help()
        return 2
    try:
        return handlers[args.command](args, sys.stdout)
    except (OSError, ValueError, TypeError, ImportError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
