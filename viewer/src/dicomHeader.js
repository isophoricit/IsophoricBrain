// Reading what the screen needs from the header of a DICOM file: the picture
// size, the pixel size, the window and where the slice sits in its series.
// Names, dates and other details of the person scanned are not read.

import dicomParser from "dicom-parser";
import { inflateSync } from "fflate";

// A file in the deflated transfer syntax keeps everything after its first
// part compressed. This hands the parser the whole file uncompressed.
function inflater(bytes, position) {
  const inflated = inflateSync(bytes.subarray(position));
  const whole = new Uint8Array(position + inflated.length);
  whole.set(bytes.subarray(0, position), 0);
  whole.set(inflated, position);
  return whole;
}

function numbers(text) {
  if (!text) return null;
  const parts = text.split("\\").map((part) => Number(part));
  return parts.every((part) => Number.isFinite(part)) ? parts : null;
}

function firstItem(dataSet, tag) {
  const element = dataSet.elements[tag];
  return element && element.items && element.items[0] ? element.items[0].dataSet : null;
}

// Pixel Spacing is "distance between rows \ distance between columns", so the
// first number is the height of a pixel and the second its width. In a
// multi-frame file it sits in the functional groups: the shared ones, or
// else those of each frame, where the first frame's is taken.
function pixelSpacing(dataSet) {
  let found = numbers(dataSet.string("x00280030"));
  for (const groups of ["x52009229", "x52009230"]) {
    if (found) break;
    const group = firstItem(dataSet, groups);
    const measures = group ? firstItem(group, "x00289110") : null;
    if (measures) found = numbers(measures.string("x00280030"));
  }
  if (!found || found.length < 2 || !(found[0] > 0) || !(found[1] > 0)) return null;
  return { height: found[0], width: found[1] };
}

export function headerFromBytes(bytes) {
  let dataSet;
  try {
    dataSet = dicomParser.parseDicom(bytes, { untilTag: "x7fe00010", inflater });
  } catch (error) {
    return null;
  }
  const rows = dataSet.uint16("x00280010");
  const columns = dataSet.uint16("x00280011");
  if (!rows || !columns) return null;
  const centre = dataSet.floatString("x00281050", 0);
  const width = dataSet.floatString("x00281051", 0);
  const position = numbers(dataSet.string("x00200032"));
  const direction = numbers(dataSet.string("x00200037"));
  let along = null;
  let sideways = null;
  if (direction && direction.length === 6) {
    const [rx, ry, rz, cx, cy, cz] = direction;
    const normal = [ry * cz - rz * cy, rz * cx - rx * cz, rx * cy - ry * cx];
    const length = Math.hypot(normal[0], normal[1], normal[2]);
    // How far the line at right angles to the picture runs from the person's
    // left to their right (the first axis of a DICOM file): 1 for a side
    // view, 0 for a view from the front or from above.
    if (length > 0) sideways = Math.abs(normal[0]) / length;
    if (position && position.length === 3) {
      // Distance of the slice along the line at right angles to the picture.
      along = position[0] * normal[0] + position[1] * normal[1] + position[2] * normal[2];
    }
  }
  return {
    rows,
    columns,
    frames: dataSet.intString("x00280008") || 1,
    series: dataSet.string("x0020000e") || "",
    instance: dataSet.intString("x00200013"),
    along,
    sideways,
    spacing: pixelSpacing(dataSet),
    window: Number.isFinite(centre) && Number.isFinite(width) && width >= 1 ? { centre, width } : null,
  };
}

export async function readHeader(file) {
  return headerFromBytes(new Uint8Array(await file.arrayBuffer()));
}

const DEFLATED = "1.2.840.10008.1.2.1.99";
const PLAIN = "1.2.840.10008.1.2.1";

// The bytes of a file in the deflated transfer syntax, written out again
// uncompressed (explicit little endian), or null when the file is not a
// deflated one. This is a copy in memory for the picture loader; the file
// that was opened is not changed.
export function inflatedCopy(bytes) {
  let start = -1;
  let dataSet;
  try {
    dataSet = dicomParser.parseDicom(bytes, {
      untilTag: "x00080005",
      inflater: (given, position) => {
        start = position;
        return inflater(given, position);
      },
    });
  } catch (error) {
    return null;
  }
  const syntax = dataSet.elements.x00020010;
  const groupLength = dataSet.elements.x00020000;
  if (start < 0 || !syntax || !groupLength || dataSet.string("x00020010") !== DEFLATED) return null;
  const whole = dataSet.byteArray;
  const value = new Uint8Array(PLAIN.length + 1); // one zero byte makes the length even
  for (let i = 0; i < PLAIN.length; i += 1) value[i] = PLAIN.charCodeAt(i);
  const before = whole.subarray(0, syntax.dataOffset - 2);
  const after = whole.subarray(syntax.dataOffset + syntax.length);
  const out = new Uint8Array(before.length + 2 + value.length + after.length);
  out.set(before, 0);
  const view = new DataView(out.buffer);
  view.setUint16(before.length, value.length, true);
  out.set(value, before.length + 2);
  out.set(after, before.length + 2 + value.length);
  // The first part states its own length, which has just changed.
  const stated = view.getUint32(groupLength.dataOffset, true);
  view.setUint32(groupLength.dataOffset, stated + value.length - syntax.length, true);
  return out;
}

// The header of a file together with the file to hand to the picture
// loader: the file itself, or an uncompressed copy of a deflated one.
export async function readForLoading(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const header = headerFromBytes(bytes);
  if (!header) return null;
  const plain = inflatedCopy(bytes);
  return { header, file: plain ? new File([plain], file.name) : file };
}

// Put the slices of one series in order: by position along the scan when the
// files give it, or else by instance number, or else by file name.
export function inOrder(entries) {
  const key = entries.every((entry) => entry.header.along !== null)
    ? (entry) => entry.header.along
    : entries.every((entry) => Number.isFinite(entry.header.instance))
      ? (entry) => entry.header.instance
      : null;
  const sorted = entries.slice();
  if (key) sorted.sort((a, b) => key(a) - key(b) || a.file.name.localeCompare(b.file.name));
  else sorted.sort((a, b) => a.file.name.localeCompare(b.file.name, undefined, { numeric: true }));
  return sorted;
}
