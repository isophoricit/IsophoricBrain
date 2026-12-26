// Small scan files made in memory for the tests. They hold drawn shapes, not
// pictures of anyone.

import { deflateSync } from "fflate";

// A NIfTI-1 file. `voxels` is a typed array in the file's own order (first
// index fastest); `affine` is the 3 x 4 matrix from voxel indices to
// millimetres (right, front, top).
export function niftiBytes({ dims, voxels, affine, code, bits, littleEndian = true, slope = 0, inter = 0 }) {
  const header = new DataView(new ArrayBuffer(352));
  const le = littleEndian;
  header.setInt32(0, 348, le);
  header.setInt16(40, 3, le);
  dims.forEach((size, index) => header.setInt16(42 + 2 * index, size, le));
  header.setInt16(48, 1, le);
  header.setInt16(70, code, le);
  header.setInt16(72, bits, le);
  header.setFloat32(76, 1, le);
  for (let j = 0; j < 3; j += 1) {
    header.setFloat32(80 + 4 * j, Math.hypot(affine[0][j], affine[1][j], affine[2][j]), le);
  }
  header.setFloat32(108, 352, le);
  header.setFloat32(112, slope, le);
  header.setFloat32(116, inter, le);
  header.setInt16(252, 0, le);
  header.setInt16(254, 1, le);
  for (let row = 0; row < 3; row += 1) {
    for (let column = 0; column < 4; column += 1) {
      header.setFloat32(280 + 16 * row + 4 * column, affine[row][column], le);
    }
  }
  "n+1".split("").forEach((letter, index) => header.setUint8(344 + index, letter.charCodeAt(0)));
  const body = new DataView(new ArrayBuffer(voxels.length * voxels.BYTES_PER_ELEMENT));
  const setter = "set" + voxels.constructor.name.replace("Array", "");
  for (let i = 0; i < voxels.length; i += 1) body[setter](i * voxels.BYTES_PER_ELEMENT, voxels[i], le);
  const out = new Uint8Array(352 + body.byteLength);
  out.set(new Uint8Array(header.buffer), 0);
  out.set(new Uint8Array(body.buffer), 352);
  return out;
}

function element(group, tag, vr, bytes) {
  const long = ["OB", "OW", "SQ", "UN", "UT"].includes(vr);
  const padded = bytes.length % 2 ? new Uint8Array([...bytes, vr === "UI" || vr === "OB" ? 0 : 32]) : bytes;
  const head = new DataView(new ArrayBuffer(long ? 12 : 8));
  head.setUint16(0, group, true);
  head.setUint16(2, tag, true);
  head.setUint8(4, vr.charCodeAt(0));
  head.setUint8(5, vr.charCodeAt(1));
  if (long) head.setUint32(8, padded.length, true);
  else head.setUint16(6, padded.length, true);
  const out = new Uint8Array(head.byteLength + padded.length);
  out.set(new Uint8Array(head.buffer), 0);
  out.set(padded, head.byteLength);
  return out;
}

function join(parts) {
  const out = new Uint8Array(parts.reduce((sum, part) => sum + part.length, 0));
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

// A sequence holding the given items, each a list of elements.
function sequence(group, tag, items) {
  const body = items.map((elements) => {
    const inside = join(elements);
    const head = new DataView(new ArrayBuffer(8));
    head.setUint16(0, 0xfffe, true);
    head.setUint16(2, 0xe000, true);
    head.setUint32(4, inside.length, true);
    return join([new Uint8Array(head.buffer), inside]);
  });
  return element(group, tag, "SQ", join(body));
}

const text = (value) => new TextEncoder().encode(value);
const short = (value) => new Uint8Array(new Uint16Array([value]).buffer);

// A DICOM file with explicit little-endian values and 16-bit gray pixels.
// `spacing` is [height of a pixel, width of a pixel] in mm, or null.
// `frames` makes it a multi-frame file, and `spacingIn` then says where the
// pixel size is kept: "shared" or "frame" functional groups, or "top".
export function dicomBytes({
  rows, columns, pixels, spacing, instance = 1, position = null, window = null, series = "1.2.3",
  frames = 0, spacingIn = "top", deflated = false,
}) {
  const parts = [
    element(0x0008, 0x0016, "UI", text("1.2.840.10008.5.1.4.1.1.4")),
    element(0x0008, 0x0018, "UI", text("1.2.3.4." + instance)),
    element(0x0008, 0x0060, "CS", text("MR")),
    element(0x0020, 0x000d, "UI", text("1.2")),
    element(0x0020, 0x000e, "UI", text(series)),
    element(0x0020, 0x0013, "IS", text(String(instance))),
  ];
  if (position) {
    parts.push(element(0x0020, 0x0032, "DS", text(position.join("\\"))));
    parts.push(element(0x0020, 0x0037, "DS", text("0\\1\\0\\0\\0\\-1")));
  }
  parts.push(
    element(0x0028, 0x0002, "US", short(1)),
    element(0x0028, 0x0004, "CS", text("MONOCHROME2")),
    element(0x0028, 0x0010, "US", short(rows)),
    element(0x0028, 0x0011, "US", short(columns)),
  );
  if (frames) parts.push(element(0x0028, 0x0008, "IS", text(String(frames))));
  if (spacing && spacingIn === "top") parts.push(element(0x0028, 0x0030, "DS", text(spacing.join("\\"))));
  parts.push(
    element(0x0028, 0x0100, "US", short(16)),
    element(0x0028, 0x0101, "US", short(16)),
    element(0x0028, 0x0102, "US", short(15)),
    element(0x0028, 0x0103, "US", short(0)),
  );
  if (window) {
    parts.push(element(0x0028, 0x1050, "DS", text(String(window[0]))));
    parts.push(element(0x0028, 0x1051, "DS", text(String(window[1]))));
  }
  if (spacing && spacingIn !== "top") {
    const measures = () => [sequence(0x0028, 0x9110, [[element(0x0028, 0x0030, "DS", text(spacing.join("\\")))]])];
    if (spacingIn === "shared") parts.push(sequence(0x5200, 0x9229, [measures()]));
    else parts.push(sequence(0x5200, 0x9230, Array.from({ length: frames || 1 }, measures)));
  }
  parts.push(element(0x7fe0, 0x0010, "OW", new Uint8Array(new Uint16Array(pixels).buffer)));

  const meta = [
    element(0x0002, 0x0001, "OB", new Uint8Array([0, 1])),
    element(0x0002, 0x0002, "UI", text("1.2.840.10008.5.1.4.1.1.4")),
    element(0x0002, 0x0003, "UI", text("1.2.3.4." + instance)),
    element(0x0002, 0x0010, "UI", text(deflated ? "1.2.840.10008.1.2.1.99" : "1.2.840.10008.1.2.1")),
    element(0x0002, 0x0012, "UI", text("1.2.3.4.5")),
  ];
  const metaLength = meta.reduce((sum, part) => sum + part.length, 0);
  const lengthElement = element(0x0002, 0x0000, "UL", new Uint8Array(new Uint32Array([metaLength]).buffer));
  // In the deflated transfer syntax everything after the first part is compressed.
  const body = deflated ? [deflateSync(join(parts))] : parts;
  const all = [new Uint8Array(128), text("DICM"), lengthElement, ...meta, ...body];
  const out = new Uint8Array(all.reduce((sum, part) => sum + part.length, 0));
  let at = 0;
  for (const part of all) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}
