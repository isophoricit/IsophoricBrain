"""Take the midline picture out of a scan file, by arithmetic.

A scan is a block of slices. The landmark finder wants one picture: the
slice through the middle of the head, seen from the side. This module opens
a NIfTI file with the standard library, finds that slice and hands it over:

1. the file's header says which way the block lies in the body (which of
   its three directions runs left to right, front to back, bottom to top);
2. the head is nearly a mirror image of itself, left against right. The
   slices are paired off round every possible centre, and the centre whose
   pairs are most alike is the midline (:func:`symmetry_centre`);
3. the slice there is cut out with the face to the left and the top of the
   head up, and given square pixels (:func:`midline_picture`).

Nothing here looks at anatomy, and nothing is learnt: step 2 is a sum of
products. On 72 open scans with ten points each placed by experts on midline
structures, all ten lay within 3 mm of the slice chosen this way on 48 scans,
and within 3 mm of the picture that comes out in the end (below) on 69.

A head that is far from a mirror image of itself (a large mass on one side,
a head tilted towards one shoulder) will be cut less well, and the result
says so: :attr:`MidlinePicture.symmetry` falls.

A head is seldom straight in the scanner, and the midline plane of one that
is turned or rolled crosses several slices. On a scan with thin slices the
plane itself is therefore looked for, and the picture is cut along it when it
leans (:mod:`isophoricbrain.midplane`).

DICOM files are read by the measuring screen, not here.
"""

from __future__ import annotations

import gzip
import math
import struct
from array import array
from dataclasses import dataclass, field
from itertools import permutations
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

from . import finder, midplane

# NIfTI data type code -> (array type code, bytes a value)
_TYPES = {2: ("B", 1), 4: ("h", 2), 8: ("i", 4), 16: ("f", 4), 64: ("d", 8), 256: ("b", 1), 512: ("H", 2), 768: ("I", 4)}
MOST_VOXELS = 600_000_000  # a guard against a damaged header, not a limit on real scans

REACH_MM = 30.0  # slices are paired off out to this far from the centre
NEAR_MM = 2.0  # ... and from this far, so that a slice is not paired with itself or its own blur
CELL_MM = 5.0  # the slices are compared on a grid of about this spacing
MIDDLE_SHARE = 0.7  # the centre is looked for in this share of the slices, round the middle
FEWEST_SLICES = 8  # with fewer slices from left to right there is nothing to pair
# Slices thinner than this are averaged over SLAB_MM, as the pictures the
# finder was checked on were; thicker slices are used singly.
THIN_SLICE_MM = 2.5
SLAB_MM = 3.0
# The likeness of the paired slices at the centre, -1 to 1. On 943 scans of
# eight open collections the middle value was 0.86, and 95 in 100 lay above
# 0.57; the scans under 0.5 were stacks of a few thick slices from the front.
SYMMETRY_LOW = 0.5
LOW_SYMMETRY_NOTE = (
    "The left and right halves of this scan are not much alike where the program put the midline "
    "(likeness {symmetry:.2f} of 1). Check that the slice is the midline before trusting any point."
)
# A slice is called off the midline from this distance, and never for the
# half slice that cannot be avoided when the midline falls between two thick
# slices. The slice chosen by the program lay up to 3.6 mm from the experts'
# midline points and within 2 mm on 66 of 72 scans, so a finer warning would
# be noise; the stalk of the pituitary gland and the aqueduct are only a few
# millimetres wide, so a coarser one would come too late.
OFF_MIDLINE_MM = 2.5


def off_midline_from(slice_mm: float) -> float:
    """The distance from the midline (mm) from which a slice is said to lie to one side of it."""
    return max(OFF_MIDLINE_MM, 0.75 * slice_mm)


BETWEEN_NOTE = "The midline lies between two slices of this scan; the one the finder matched better was used."
NO_PAIRS_REASON = "the scan has too few slices from left to right to find its midline"


@dataclass
class Volume:
    """A scan as read from a file."""

    shape: Tuple[int, int, int]
    affine: Tuple[Tuple[float, float, float, float], ...]  # voxel index -> millimetres (x right, y front, z up)
    data: Sequence[float]  # the first index runs fastest
    name: str = ""

    def axes(self) -> List[Tuple[int, int, float]]:
        """For each body direction (right, front, up): (index of the voxel direction, its sign, mm a voxel)."""
        lengths = [sum(self.affine[r][k] ** 2 for r in range(3)) ** 0.5 for k in range(3)]
        # Each entry is divided by the length of its voxel: a thick slice that
        # leans a little moves further along a direction than a small pixel
        # that points straight along it. All three are matched at once.
        order = max(
            permutations(range(3)),
            key=lambda ks: sum(abs(self.affine[world][k]) / (lengths[k] or 1.0) for world, k in enumerate(ks)),
        )
        return [(k, 1 if self.affine[world][k] > 0 else -1, lengths[k]) for world, k in enumerate(order)]


@dataclass
class MidlinePicture:
    """The midline slice of a scan as a picture for the finder."""

    pixels: bytes  # width * height brightness values, face to the left, top of the head up
    width: int
    height: int
    spacing_mm: float  # the size of a (square) pixel
    position: float  # the slice that was cut, counted from 0 along the left-right direction of the file
    midline: float  # where the midline was found (may end in .5: between two slices)
    slices: int  # how many slices of the file were averaged into the picture
    slice_mm: float  # the distance between neighbouring slices
    symmetry: float  # the likeness of the slices paired round the midline, -1 to 1
    notes: List[str] = field(default_factory=list)
    plane: Optional[midplane.Plane] = None  # what the picture was cut along, when that is not a slice of the file

    @property
    def off_midline_mm(self) -> float:
        """How far the slice that was cut lies from the midline that was found."""
        return abs(self.position - self.midline) * self.slice_mm

    def record(self) -> Dict[str, object]:
        """The ``slice`` entry of a points file: how far off the midline, and what :func:`cut_again` needs."""
        return {
            "off_midline_mm": round(self.off_midline_mm, 2),
            "off_midline_from_mm": round(off_midline_from(self.slice_mm), 2),
            "number": self.position,
            "along_plane": self.plane is not None,
            "width": self.width,
            "height": self.height,
        }

    def as_dict(self) -> Dict[str, object]:
        return {
            "width": self.width,
            "height": self.height,
            "spacing_mm": round(self.spacing_mm, 4),
            "slice": self.position,
            "midline_slice": self.midline,
            "off_midline_mm": round(self.off_midline_mm, 2),
            "off_midline": self.off_midline_mm >= off_midline_from(self.slice_mm),
            "slices_averaged": self.slices,
            "slice_spacing_mm": round(self.slice_mm, 3),
            "symmetry": round(self.symmetry, 3),
            "turned_deg": round(self.plane.yaw_deg, 1) if self.plane else 0.0,
            "rolled_deg": round(self.plane.roll_deg, 1) if self.plane else 0.0,
            "notes": list(self.notes),
        }


def is_scan_name(path: Union[str, Path]) -> bool:
    """Whether the file name is that of a NIfTI scan file."""
    name = str(path).lower()
    return name.endswith(".nii") or name.endswith(".nii.gz")


def read_nifti(path: Union[str, Path]) -> Volume:
    """Read a NIfTI-1 file (``.nii`` or ``.nii.gz``). Of a series of volumes the first is read."""
    opener = gzip.open if str(path).lower().endswith(".gz") else open
    try:
        with opener(path, "rb") as handle:
            raw = handle.read()
    except (OSError, EOFError) as error:
        raise ValueError(f"the scan file could not be read: {error}") from None
    if len(raw) < 352:
        raise ValueError("the file is too short to be a NIfTI scan")
    if struct.unpack("<i", raw[:4])[0] == 348:
        endian = "<"
    elif struct.unpack(">i", raw[:4])[0] == 348:
        endian = ">"
    else:
        raise ValueError("the file is not a NIfTI-1 scan (NIfTI-2 and other kinds are not read)")
    if raw[344:347] != b"n+1":
        raise ValueError("the scan is not in one file (a header with a separate image file is not read)")
    dim = struct.unpack(endian + "8h", raw[40:56])
    datatype = struct.unpack(endian + "h", raw[70:72])[0]
    pixdim = struct.unpack(endian + "8f", raw[76:108])
    vox_offset = int(struct.unpack(endian + "f", raw[108:112])[0])
    qform, sform = struct.unpack(endian + "2h", raw[252:256])
    if dim[0] < 3 or min(dim[1:4]) < 1:
        raise ValueError("the scan is not a block of slices")
    if datatype not in _TYPES:
        raise ValueError(f"the scan stores its values in a way that is not read (data type {datatype})")
    shape = (dim[1], dim[2], dim[3])
    count = shape[0] * shape[1] * shape[2]
    code, size = _TYPES[datatype]
    if count > MOST_VOXELS or vox_offset < 352 or len(raw) < vox_offset + count * size:
        raise ValueError("the scan file is shorter than its header says")
    if sform > 0:
        affine = tuple(struct.unpack(endian + "4f", raw[280 + 16 * r : 296 + 16 * r]) for r in range(3))
    elif qform > 0:
        b, c, d = struct.unpack(endian + "3f", raw[256:268])
        offset = struct.unpack(endian + "3f", raw[268:280])
        a = max(0.0, 1.0 - b * b - c * c - d * d) ** 0.5
        turn = (
            (a * a + b * b - c * c - d * d, 2 * (b * c - a * d), 2 * (b * d + a * c)),
            (2 * (b * c + a * d), a * a + c * c - b * b - d * d, 2 * (c * d - a * b)),
            (2 * (b * d - a * c), 2 * (c * d + a * b), a * a + d * d - b * b - c * c),
        )
        sizes = (pixdim[1], pixdim[2], pixdim[3] * (-1.0 if pixdim[0] < 0 else 1.0))
        affine = tuple(tuple(turn[r][k] * sizes[k] for k in range(3)) + (offset[r],) for r in range(3))
    else:
        raise ValueError(
            "the scan file does not say which way the head lies (no orientation in its header); "
            "open it on the measuring screen and choose the slice by eye"
        )
    if any(sum(affine[r][k] ** 2 for r in range(3)) <= 0 for k in range(3)):
        raise ValueError("the scan file's orientation is not usable")
    data = array(code)
    data.frombytes(raw[vox_offset : vox_offset + count * size])
    if endian == ">":
        data.byteswap()
    # Only the order of the values matters to the program, so of the header's
    # scale only the sign is used: a negative one turns dark and bright round.
    slope = struct.unpack(endian + "f", raw[112:116])[0]
    if slope < 0:
        data = array("d", (-value for value in data))
    if data.typecode in "fd" and not math.isfinite(sum(data)):
        data = array(data.typecode, (value if math.isfinite(value) else 0.0 for value in data))
    return Volume(shape, affine, data, Path(str(path)).name)


def _sagittal_samples(volume: Volume) -> Tuple[List[List[float]], float]:
    """Every slice from left to right as a short list of samples on a coarse grid, and the mm between slices."""
    shape = volume.shape
    data = volume.data
    (ax, _, mx), (ay, _, my), (az, _, mz) = volume.axes()
    strides = (1, shape[0], shape[0] * shape[1])
    step_y = max(1, int(round(CELL_MM / my)))
    step_z = max(1, int(round(CELL_MM / mz)))
    bases = [
        j * strides[ay] + k * strides[az]
        for k in range(step_z // 2, shape[az], step_z)
        for j in range(step_y // 2, shape[ay], step_y)
    ]
    slices = []
    for i in range(shape[ax]):
        shift = i * strides[ax]
        slices.append([float(data[base + shift]) for base in bases])
    return slices, mx


def symmetry_centre(slices: Sequence[Sequence[float]], slice_mm: float) -> Tuple[float, float]:
    """Where a stack of slices mirrors best: ``(position, likeness)``.

    ``slices`` holds one list of brightness samples for each slice, taken at
    the same places on every slice; ``slice_mm`` is the distance between
    neighbouring slices. ``position`` counts slices from 0 and may end in .5
    (the centre lies between two slices). ``likeness`` is the mean
    correlation of the slices paired round that centre, -1 to 1. Raises
    ``ValueError`` when there are too few slices to pair.
    """
    if slice_mm <= 0:
        raise ValueError("the distance between slices must be above 0")
    prepared = []
    for values in slices:
        mean = sum(values) / len(values) if values else 0.0
        centred = [value - mean for value in values]
        prepared.append((centred, sum(value * value for value in centred) ** 0.5))
    count = len(prepared)
    if count < FEWEST_SLICES:
        raise ValueError(NO_PAIRS_REASON)
    strongest = max(norm for _, norm in prepared) or 1.0
    near = max(1, int(round(NEAR_MM / slice_mm)))
    reach = max(near + 2, int(round(REACH_MM / slice_mm)))
    stride = max(1, (reach - near) // 8)  # about eight pairs a centre
    cache: Dict[Tuple[int, int], Optional[float]] = {}

    def alike(a: int, b: int) -> Optional[float]:
        if (a, b) not in cache:
            va, na = prepared[a]
            vb, nb = prepared[b]
            if na < 0.05 * strongest or nb < 0.05 * strongest:
                cache[(a, b)] = None  # nothing in one of them: it says nothing
            else:
                cache[(a, b)] = sum(x * y for x, y in zip(va, vb)) / (na * nb)
        return cache[(a, b)]

    def score(twice: int) -> float:
        """``twice`` is twice the centre position, so that half positions are whole numbers."""
        found = []
        for apart in range(near, reach + 1, stride):
            # the pair straddles the centre: a + b == twice
            b = (twice + 2 * apart + (twice % 2)) // 2
            a = twice - b
            if a < 0 or b >= count:
                break
            value = alike(a, b)
            if value is not None:
                found.append(value)
        return sum(found) / len(found) if len(found) >= 3 else -1.0

    low = int(count * (1.0 - MIDDLE_SHARE) / 2.0)
    high = count - 1 - low
    coarse = max(1, int(round(2.0 / slice_mm)))
    best = max(range(2 * low, 2 * high + 1, 2 * coarse), key=score)
    best = max(range(max(2 * low, best - 2 * coarse), min(2 * high, best + 2 * coarse) + 1), key=score)
    if score(best) <= -1.0:
        raise ValueError(NO_PAIRS_REASON)
    return best / 2.0, score(best)


def midline_of_samples(samples: bytes, slices: int, slice_mm: float) -> Dict[str, object]:
    """The midline of a stack given as bytes: for the measuring screen, which reads the scan itself.

    ``samples`` holds the same number of brightness samples (0 to 255) for
    each of ``slices`` slices, one slice after the other, taken at the same
    places on every slice.
    """
    if slices < 1 or not samples or len(samples) % slices:
        raise ValueError("the samples do not divide evenly among the slices")
    cells = len(samples) // slices
    position, likeness = symmetry_centre([samples[i * cells : (i + 1) * cells] for i in range(slices)], slice_mm)
    return {
        "position": position,
        "symmetry": round(likeness, 3),
        "slice_mm": slice_mm,
        "off_midline_from_mm": off_midline_from(slice_mm),
        "note": LOW_SYMMETRY_NOTE.format(symmetry=likeness) if likeness < SYMMETRY_LOW else "",
    }


def find_midline(volume: Volume) -> Tuple[float, float, float]:
    """The midline of a scan: ``(slice position, likeness, mm between slices)``; see :func:`symmetry_centre`."""
    slices, slice_mm = _sagittal_samples(volume)
    position, likeness = symmetry_centre(slices, slice_mm)
    return position, likeness, slice_mm


def _cut(volume: Volume, position: float, thick_mm: float) -> Tuple[List[float], int, int, float, int]:
    """The slice at ``position`` seen from the side: (values, width, height, mm a pixel, slices averaged)."""
    shape = volume.shape
    data = volume.data
    (ax, _, mx), (ay, sy, my), (az, sz, mz) = volume.axes()
    half = max(0, int(round(thick_mm / mx / 2 - 0.5)))
    middle = int(round(position))
    picks = [i for i in range(middle - half, middle + half + 1) if 0 <= i < shape[ax]]
    if not picks:
        raise ValueError(f"the scan has no slice {position:g}; it has {shape[ax]} from left to right, counted from 0")
    strides = (1, shape[0], shape[0] * shape[1])
    width, height = shape[ay], shape[az]
    shifts = [i * strides[ax] for i in picks]
    values = []
    for row in range(height):
        k = (height - 1 - row) if sz > 0 else row  # the top of the head first
        for col in range(width):
            j = (width - 1 - col) if sy > 0 else col  # the face first
            base = j * strides[ay] + k * strides[az]
            values.append(sum(data[base + shift] for shift in shifts) / len(shifts))
    spacing = min(my, mz)
    if abs(my - mz) >= 0.02 * spacing:
        new_w = max(1, int(round(width * my / spacing)))
        new_h = max(1, int(round(height * mz / spacing)))
        values = finder._resample(values, width, height, new_w, new_h)
        width, height = new_w, new_h
    return values, width, height, spacing, len(picks)


def _to_bytes(values: Sequence[float]) -> bytes:
    """Brightness as 0 to 255, from the darkest to the brightest 1 in 200 values of the picture."""
    ordered = sorted(values)
    low = ordered[int(0.005 * (len(ordered) - 1))]
    high = ordered[int(0.995 * (len(ordered) - 1))]
    span = (high - low) or 1.0
    return bytes(max(0, min(255, int(round((value - low) / span * 255)))) for value in values)


def sagittal_picture(volume: Volume, position: float, midline: Optional[Tuple[float, float, float]] = None) -> MidlinePicture:
    """The slice at ``position`` (counted from 0, left to right in the file) as a picture.

    ``midline`` is the result of :func:`find_midline` when it is already
    known; otherwise it is worked out, so that the picture can say how far
    from the midline it lies.
    """
    found, likeness, slice_mm = midline if midline is not None else find_midline(volume)
    thick = SLAB_MM if slice_mm < THIN_SLICE_MM else 0.0
    values, width, height, spacing, used = _cut(volume, position, thick)
    picture = MidlinePicture(_to_bytes(values), width, height, spacing, float(int(round(position))), found, used, slice_mm, likeness)
    if likeness < SYMMETRY_LOW:
        picture.notes.append(LOW_SYMMETRY_NOTE.format(symmetry=likeness))
    return picture


def midline_picture(volume: Volume) -> List[MidlinePicture]:
    """The midline of the scan as a picture: along the midline plane of a head that leans, else the midline slice.

    One picture, or two when the midline lies between two thick slices:
    the caller then keeps the one the finder matches better. Thick slices are
    never cut across: a picture made of a few of them would be too coarse.
    """
    midline = find_midline(volume)
    position, likeness, slice_mm = midline
    if slice_mm >= THIN_SLICE_MM:
        if position != int(position):
            return [sagittal_picture(volume, index, midline) for index in (int(position), int(position) + 1)]
        return [sagittal_picture(volume, position, midline)]
    plane = midplane.fit(volume, position)
    if plane is None or not plane.leans:
        return [sagittal_picture(volume, position, midline)]
    values, width, height, spacing, used = midplane.cut(volume, plane, SLAB_MM)
    picture = MidlinePicture(
        _to_bytes(values), width, height, spacing, position, position, used, slice_mm, likeness, plane=plane
    )
    picture.notes.append(midplane.NOTE.format(yaw=abs(plane.yaw_deg), roll=abs(plane.roll_deg)))
    if likeness < SYMMETRY_LOW:
        picture.notes.append(LOW_SYMMETRY_NOTE.format(symmetry=likeness))
    return [picture]


def cut_again(path: Union[str, Path], record: Dict[str, object]) -> MidlinePicture:
    """The picture that ``find SCAN --document`` placed its points on, cut from the scan file once more.

    The program writes no pictures, so the points file only says which one it
    was (:meth:`MidlinePicture.record`). Raises ``ValueError`` when the file
    does not say, or when the picture does not come out the size it was.
    """
    if record.get("number") is None or not record.get("width") or not record.get("height"):
        raise ValueError(
            "the points file does not say which slice of the scan its points lie on; points files made by "
            "find SCAN --document say so"
        )
    volume = read_nifti(path)
    if record.get("along_plane"):
        picture = midline_picture(volume)[0]
    else:
        picture = sagittal_picture(volume, float(record["number"]))
    if (picture.width, picture.height) != (record["width"], record["height"]) or (
        bool(record.get("along_plane")) != (picture.plane is not None)
    ):
        raise ValueError("this is not the scan file the points were placed on: the picture cut from it is another one")
    return picture


def find_in_scan(
    path: Union[str, Path], slice_index: Optional[int] = None, region=None, anchors=None
) -> Tuple[finder.FindResult, MidlinePicture]:
    """Open a NIfTI scan, cut its midline picture and run the landmark finder on it.

    ``slice_index`` names the slice to use instead (counted from 0, left to
    right in the file); the picture then says how far from the midline it
    lies. The finder is told the pixel size and that the head is upright,
    both of which the file's header gives. ``region`` and ``anchors`` are
    passed to :func:`isophoricbrain.finder.find`, in pixels of the picture
    that is cut.
    """
    volume = read_nifti(path)
    if slice_index is not None:
        pictures = [sagittal_picture(volume, slice_index)]
    else:
        pictures = midline_picture(volume)
    best = None
    for picture in pictures:
        result = finder.find(
            picture.pixels,
            picture.width,
            picture.height,
            region=region,
            anchors=anchors,
            upright=True,
            spacing_mm=picture.spacing_mm,
        )
        rank = (result.ok, finder._trust(result, result.template or "plain") if result.ok else result.match)
        if best is None or rank > best[0]:
            best = (rank, result, picture)
    _, result, picture = best
    if len(pictures) > 1:
        picture.notes.append(BETWEEN_NOTE)
    return result, picture
