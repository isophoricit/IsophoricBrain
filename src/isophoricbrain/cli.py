"""Command line interface.

    isophoricbrain references [--measurement KEY]
    isophoricbrain compare KEY VALUE
    isophoricbrain bern [--suprasellar MM] [--prepontine MM] [--mamillopontine MM]
                        [--enhancement yes|no|unknown] [--engorgement yes|no|unknown]
                        [--subdural yes|no|unknown]
    isophoricbrain measure --landmarks FILE.json [--spacing MM] [--image FILE] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional, Sequence

from . import __version__, bern, geometry, measure, profile, references, report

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
    p.add_argument("--image", metavar="FILE", help="grayscale image for the gap measurements (needs Pillow)")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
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


def _command_measure(args, out) -> int:
    with open(args.landmarks, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("the landmarks file must hold a JSON object")
    known = {"landmarks", "gaps", "spacing_mm", "values", "findings", "inferior_direction", "comment"}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError("unknown entry in the landmarks file: " + ", ".join(unknown))
    if args.spacing is not None:
        spacing = args.spacing
    elif data.get("spacing_mm") is not None:
        spacing = geometry.normalize_spacing(data["spacing_mm"])
    else:
        raise ValueError("no pixel spacing: give --spacing MM or spacing_mm in the landmarks file")
    findings = data.get("findings")
    if findings is not None and not isinstance(findings, dict):
        raise ValueError("findings must be an object of Bern item -> true, false or null")
    for key, value in (findings or {}).items():
        if value is not None and not isinstance(value, bool):
            raise ValueError(f"finding {key} must be true, false or null")
    image = profile.load_grayscale(args.image) if args.image else None
    result = measure.measure(
        landmarks=data.get("landmarks") or {},
        spacing_mm=spacing,
        gaps=data.get("gaps") or [],
        image=image,
        values=data.get("values"),
        inferior_direction=data.get("inferior_direction", "down"),
    )
    built = report.build_report(result, findings=findings, spacing_mm=spacing)
    print(report.render_json(built) if args.json else report.render_text(built), file=out)
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the command line. Returns the exit code (0 on success)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "references": _command_references,
        "compare": _command_compare,
        "bern": _command_bern,
        "measure": _command_measure,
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
