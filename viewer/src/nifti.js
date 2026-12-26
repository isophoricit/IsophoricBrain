// Reading one NIfTI file (.nii or .nii.gz) into slices.

import * as nifti from "nifti-reader-js";

import { adjustWindow, percentileWindow, resampleNote, squarePixels, tidy, toGray } from "./gray.js";

const TYPES = {
  2: [Uint8Array, "getUint8"],
  4: [Int16Array, "getInt16"],
  8: [Int32Array, "getInt32"],
  16: [Float32Array, "getFloat32"],
  64: [Float64Array, "getFloat64"],
  256: [Int8Array, "getInt8"],
  512: [Uint16Array, "getUint16"],
  768: [Uint32Array, "getUint32"],
};

const PLATFORM_LITTLE = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

// World axes of a NIfTI file: 0 runs to the person's right, 1 to the front,
// 2 to the top of the head.
const PLANES = {
  sagittal: { fixed: 0, across: 1, down: 2 },
  coronal: { fixed: 1, across: 0, down: 2 },
  axial: { fixed: 2, across: 0, down: 1 },
};

export function isNiftiName(name) {
  const lower = name.toLowerCase();
  return lower.endsWith(".nii") || lower.endsWith(".nii.gz");
}

// Which world axis each voxel axis runs along, which way, and the voxel size.
export function voxelAxes(header) {
  const a = header.affine;
  const columns = [0, 1, 2].map((j) => [a[0][j], a[1][j], a[2][j]]);
  const size = columns.map((c, j) => Math.hypot(c[0], c[1], c[2]) || Math.abs(header.pixDims[j + 1]) || 1);
  const orders = [[0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]];
  let world = orders[0];
  let best = -1;
  for (const order of orders) {
    let score = 0;
    for (let j = 0; j < 3; j += 1) score += Math.abs(columns[j][order[j]]) / size[j];
    if (score > best + 1e-9) {
      best = score;
      world = order;
    }
  }
  const sign = world.map((w, j) => (columns[j][w] < 0 ? -1 : 1));
  // How far the axes are from straight: 3 when each runs exactly along a world axis.
  return { world, sign, size, straight: best > 2.999 };
}

function voxelValues(header, buffer, count) {
  const type = TYPES[header.datatypeCode];
  if (!type) throw new Error("this kind of NIfTI data (data type code " + header.datatypeCode + ") is not supported");
  const [Type, getter] = type;
  const bytes = Type.BYTES_PER_ELEMENT;
  if (buffer.byteLength < count * bytes) throw new Error("the file is shorter than its header says");
  if (bytes === 1 || header.littleEndian === PLATFORM_LITTLE) return new Type(buffer, 0, count);
  const view = new DataView(buffer);
  const out = new Type(count);
  for (let i = 0; i < count; i += 1) out[i] = view[getter](i * bytes, header.littleEndian);
  return out;
}

export async function openNifti(file) {
  let buffer = await file.arrayBuffer();
  if (nifti.isCompressed(buffer)) buffer = nifti.decompress(buffer);
  if (buffer.buffer) buffer = buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength);
  if (!nifti.isNIFTI(buffer)) throw new Error(file.name + " is not a NIfTI file");
  const header = nifti.readHeader(buffer);
  const dims = [header.dims[1], header.dims[2], header.dims[3] || 1];
  if (!(dims[0] > 0 && dims[1] > 0 && dims[2] > 0)) throw new Error("the file's header gives no picture size");
  const count = dims[0] * dims[1] * dims[2];
  const raw = voxelValues(header, nifti.readImage(header, buffer), count);
  const slope = header.scl_slope && Number.isFinite(header.scl_slope) ? header.scl_slope : 1;
  const inter = Number.isFinite(header.scl_inter) ? header.scl_inter : 0;
  const window = percentileWindow(raw);
  const low = window.low * slope + inter;
  const high = window.high * slope + inter;
  const axes = voxelAxes(header);
  const volumes = header.dims[0] > 3 && header.dims[4] > 1 ? header.dims[4] : 1;

  const notes = ["Shown with the top of the head up; side views have the face at the left."];
  if (!axes.straight) notes.push("The scan was taken at a tilt; the views follow the file's own rows and columns.");
  if (volumes > 1) notes.push("The file holds " + volumes + " volumes; the first is shown.");

  const axisOf = (worldAxis) => axes.world.indexOf(worldAxis);

  function count_(plane) {
    return dims[axisOf(PLANES[plane].fixed)];
  }

  function slice(index, plane, adjust) {
    const shown = adjustWindow({ low, high }, adjust && adjust.brightness, adjust && adjust.contrast);
    const layout = PLANES[plane];
    const f = axisOf(layout.fixed);
    const u = axisOf(layout.across);
    const v = axisOf(layout.down);
    const width = dims[u];
    const height = dims[v];
    const stride = [1, dims[0], dims[0] * dims[1]];
    const values = new Float32Array(width * height);
    // The picture runs towards the negative end of each world axis: the
    // person's right is at the left edge, the front at the left or the top,
    // the top of the head at the top.
    const flipU = axes.sign[u] > 0;
    const flipV = axes.sign[v] > 0;
    const base = index * stride[f];
    for (let y = 0; y < height; y += 1) {
      const vy = flipV ? height - 1 - y : y;
      for (let x = 0; x < width; x += 1) {
        const ux = flipU ? width - 1 - x : x;
        values[y * width + x] = raw[base + ux * stride[u] + vy * stride[v]] * slope + inter;
      }
    }
    const sx = axes.size[u];
    const sy = axes.size[v];
    const squared = squarePixels(toGray(values, shown.low, shown.high), width, height, sx, sy);
    return Promise.resolve({
      width: squared.width,
      height: squared.height,
      gray: squared.gray,
      spacing: squared.spacing,
      notes: squared.resampled ? [resampleNote(sx, sy)] : [],
      window: { low: tidy(shown.low), high: tidy(shown.high), fromFile: false },
    });
  }

  return {
    kind: "NIfTI",
    name: file.name,
    description: "NIfTI file, " + dims.join(" x ") + " voxels of " +
      axes.size.map(tidy).join(" x ") + " mm.",
    notes,
    planes: Object.keys(PLANES),
    plane: "sagittal",
    count: count_,
    middle: (plane) => Math.floor((count_(plane) - 1) / 2),
    // What the screen needs to look for the midline slice: whether the
    // slices of this view are side views, how far apart they lie, and
    // whether the head is known to stand upright on them.
    stack: (plane) => ({
      sideView: plane === "sagittal",
      gap: axes.size[axisOf(PLANES[plane].fixed)],
      upright: plane === "sagittal",
    }),
    slice,
    close() {},
  };
}
