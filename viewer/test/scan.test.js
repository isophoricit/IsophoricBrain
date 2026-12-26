import assert from "node:assert/strict";
import { test } from "node:test";

import { headerFromBytes, inflatedCopy, inOrder } from "../src/dicomHeader.js";
import { grayOf, stackOf, valuesOf } from "../src/dicom.js";
import { openNifti, voxelAxes } from "../src/nifti.js";
import { openFiles } from "../src/scan.js";
import { dicomBytes, niftiBytes } from "./files.js";

// A volume 6 x 8 x 10 voxels (first index fastest) holding its own index, so
// that every voxel can be told apart: value = i + 10 j + 100 k.
function indexVolume(Type = Int16Array) {
  const voxels = new Type(6 * 8 * 10);
  for (let k = 0; k < 10; k += 1) {
    for (let j = 0; j < 8; j += 1) {
      for (let i = 0; i < 6; i += 1) voxels[i + 6 * (j + 8 * k)] = i + 10 * j + 100 * k;
    }
  }
  return voxels;
}

// First index to the right, second to the front, third to the top.
const RAS = [[2, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]];

function niftiFile(options, name = "shapes.nii") {
  return new File([niftiBytes(options)], name);
}

test("voxel axes are read from the file's matrix", () => {
  const axes = voxelAxes({ affine: [...RAS, [0, 0, 0, 1]], pixDims: [1, 2, 1, 1] });
  assert.deepEqual(axes.world, [0, 1, 2]);
  assert.deepEqual(axes.sign, [1, 1, 1]);
  assert.deepEqual(axes.size, [2, 1, 1]);
  assert.equal(axes.straight, true);
  // First index to the back, second to the top, third to the left.
  const turned = voxelAxes({
    affine: [[0, 0, -1.5, 0], [-1, 0, 0, 0], [0, 0.5, 0, 0], [0, 0, 0, 1]],
    pixDims: [1, 1, 0.5, 1.5],
  });
  assert.deepEqual(turned.world, [1, 2, 0]);
  assert.deepEqual(turned.sign, [-1, 1, -1]);
  assert.deepEqual(turned.size, [1, 0.5, 1.5]);
});

test("a NIfTI file opens with its size, views and middle slice", async () => {
  const scan = await openNifti(niftiFile({ dims: [6, 8, 10], voxels: indexVolume(), affine: RAS, code: 4, bits: 16 }));
  assert.equal(scan.kind, "NIfTI");
  assert.equal(scan.name, "shapes.nii");
  assert.equal(scan.description, "NIfTI file, 6 x 8 x 10 voxels of 2 x 1 x 1 mm.");
  assert.deepEqual(scan.planes, ["sagittal", "coronal", "axial"]);
  assert.equal(scan.plane, "sagittal");
  assert.deepEqual([scan.count("sagittal"), scan.count("coronal"), scan.count("axial")], [6, 8, 10]);
  assert.equal(scan.middle("sagittal"), 2);
});

test("a side view has the face at the left and the top of the head up", async () => {
  const bright = (slice) => Array.from(slice.gray).flatMap((level, at) => (level ? [at] : []));
  // One bright voxel at the front and the top: j = 7 (front), k = 9 (top).
  const front = new Int16Array(6 * 8 * 10);
  front[3 + 6 * (7 + 8 * 9)] = 1000;
  let scan = await openNifti(niftiFile({ dims: [6, 8, 10], voxels: front, affine: RAS, code: 4, bits: 16 }));
  let slice = await scan.slice(3, "sagittal");
  assert.deepEqual([slice.width, slice.height, slice.spacing], [8, 10, 1]);
  assert.deepEqual(bright(slice), [0]); // top-left
  assert.deepEqual(slice.notes, []);
  assert.deepEqual(bright(await scan.slice(2, "sagittal")), []);
  // One at the back and the bottom: j = 0, k = 0.
  const back = new Int16Array(6 * 8 * 10);
  back[3] = 1000;
  scan = await openNifti(niftiFile({ dims: [6, 8, 10], voxels: back, affine: RAS, code: 4, bits: 16 }));
  slice = await scan.slice(3, "sagittal");
  assert.deepEqual(bright(slice), [9 * 8 + 7]); // bottom-right
});

test("front and top views put the person's right at the left edge", async () => {
  const voxels = new Int16Array(6 * 8 * 10);
  voxels[5 + 6 * (4 + 8 * 9)] = 1000; // far right (i = 5), top (k = 9), j = 4
  const scan = await openNifti(niftiFile({ dims: [6, 8, 10], voxels, affine: RAS, code: 4, bits: 16 }));
  // From the front: 6 voxels of 2 mm across, 10 of 1 mm down, redrawn at 1 mm.
  const coronal = await scan.slice(4, "coronal");
  assert.deepEqual([coronal.width, coronal.height, coronal.spacing], [12, 10, 1]);
  assert.equal(coronal.gray[0], 255);
  assert.equal(coronal.notes.length, 1);
  assert.match(coronal.notes[0], /2 mm wide and 1 mm high/);
  // From above: the front of the head is at the top; j = 4 of 8 is row 3.
  const axial = await scan.slice(9, "axial");
  assert.deepEqual([axial.width, axial.height, axial.spacing], [12, 8, 1]);
  assert.equal(axial.gray[3 * 12 + 0], 255);
});

test("a file stored the other way round shows the same picture", async () => {
  // The same shape stored with the first index to the left, the second to
  // the back and the third to the bottom.
  const plain = new Int16Array(6 * 8 * 10);
  const turned = new Int16Array(6 * 8 * 10);
  plain[1 + 6 * (7 + 8 * 9)] = 1000;
  turned[(5 - 1) + 6 * ((7 - 7) + 8 * (9 - 9))] = 1000;
  const a = await openNifti(niftiFile({ dims: [6, 8, 10], voxels: plain, affine: RAS, code: 4, bits: 16 }));
  const b = await openNifti(niftiFile({
    dims: [6, 8, 10],
    voxels: turned,
    affine: [[-2, 0, 0, 10], [0, -1, 0, 7], [0, 0, -1, 9]],
    code: 4,
    bits: 16,
  }));
  const first = await a.slice(1, "sagittal");
  const second = await b.slice(4, "sagittal");
  assert.deepEqual(Array.from(second.gray), Array.from(first.gray));
});

test("data types, byte order and the scale of the file are honoured", async () => {
  const cases = [
    [Uint8Array, 2, 8],
    [Int16Array, 4, 16],
    [Int32Array, 8, 32],
    [Float32Array, 16, 32],
    [Float64Array, 64, 64],
    [Uint16Array, 512, 16],
  ];
  let reference = null;
  for (const [Type, code, bits] of cases) {
    for (const littleEndian of [true, false]) {
      const voxels = new Type(6 * 8 * 10);
      for (let n = 0; n < voxels.length; n += 1) voxels[n] = n % 200;
      const scan = await openNifti(niftiFile({
        dims: [6, 8, 10], voxels, affine: RAS, code, bits, littleEndian, slope: 2, inter: -5,
      }));
      const slice = await scan.slice(2, "sagittal");
      if (!reference) reference = Array.from(slice.gray);
      assert.deepEqual(Array.from(slice.gray), reference, Type.name + " " + littleEndian);
    }
  }
});

test("a file that is not a scan is turned away", async () => {
  await assert.rejects(openNifti(new File([new Uint8Array(400)], "empty.nii")), /not a NIfTI file/);
  const colour = niftiBytes({ dims: [2, 2, 2], voxels: new Uint8Array(8), affine: RAS, code: 128, bits: 24 });
  await assert.rejects(openNifti(new File([colour], "colour.nii")), /not supported/);
  await assert.rejects(openFiles([]), /no file was chosen/);
});

test("a NIfTI file is recognised by its contents as well as its name", async () => {
  const bytes = niftiBytes({ dims: [6, 8, 10], voxels: indexVolume(), affine: RAS, code: 4, bits: 16 });
  const scan = await openFiles([new File([bytes], "volume.dat")]);
  assert.equal(scan.kind, "NIfTI");
});

test("the DICOM header gives sizes, pixel size, window and position", () => {
  const bytes = dicomBytes({
    rows: 4, columns: 6, pixels: new Array(24).fill(100), spacing: [0.5, 0.25], instance: 7,
    position: [12.5, -100, 80], window: [300, 600],
  });
  const header = headerFromBytes(bytes);
  assert.equal(header.rows, 4);
  assert.equal(header.columns, 6);
  assert.equal(header.frames, 1);
  assert.equal(header.series, "1.2.3");
  assert.equal(header.instance, 7);
  assert.deepEqual(header.spacing, { height: 0.5, width: 0.25 });
  assert.deepEqual(header.window, { centre: 300, width: 600 });
  // Rows run to the front and columns to the bottom, so the picture faces
  // the person's side and the position along the scan is the first number.
  assert.ok(Math.abs(Math.abs(header.along) - 12.5) < 1e-9);
  assert.equal(headerFromBytes(new Uint8Array(300)), null);
  const bare = headerFromBytes(dicomBytes({ rows: 2, columns: 2, pixels: [1, 2, 3, 4], spacing: null }));
  assert.equal(bare.spacing, null);
  assert.equal(bare.window, null);
  assert.equal(bare.along, null);
});

test("a multi-frame file gives its frame count and its pixel size from the functional groups", () => {
  const make = (spacingIn) => headerFromBytes(dicomBytes({
    rows: 2, columns: 2, pixels: new Array(12).fill(7), spacing: [0.5, 0.25], frames: 3, spacingIn,
  }));
  for (const where of ["shared", "frame"]) {
    const header = make(where);
    assert.equal(header.frames, 3, where);
    assert.deepEqual(header.spacing, { height: 0.5, width: 0.25 }, where);
  }
  const none = headerFromBytes(dicomBytes({ rows: 2, columns: 2, pixels: new Array(12).fill(7), spacing: null, frames: 3 }));
  assert.equal(none.frames, 3);
  assert.equal(none.spacing, null);
});

test("a deflated DICOM file gives the same header as the plain one", () => {
  const options = { rows: 2, columns: 3, pixels: [1, 2, 3, 4, 5, 6], spacing: [0.5, 0.25], window: [300, 600] };
  const plain = headerFromBytes(dicomBytes(options));
  const packed = headerFromBytes(dicomBytes({ ...options, deflated: true }));
  assert.ok(packed);
  assert.deepEqual(packed, plain);
});

test("a deflated DICOM file is handed to the picture loader uncompressed", () => {
  const options = { rows: 2, columns: 3, pixels: [1, 2, 3, 4, 5, 6], spacing: [0.5, 0.25], window: [300, 600] };
  const plain = dicomBytes(options);
  const packed = dicomBytes({ ...options, deflated: true });
  const before = packed.slice();
  const copy = inflatedCopy(packed);
  // The copy is the plain file, byte for byte, and the bytes given are untouched.
  assert.deepEqual(Array.from(copy), Array.from(plain));
  assert.deepEqual(Array.from(packed), Array.from(before));
  assert.equal(inflatedCopy(plain), null);
  assert.equal(inflatedCopy(new Uint8Array(300)), null);
});

test("slices are put in order by position, then number, then name", () => {
  const entry = (name, along, instance) => ({ file: { name }, header: { along, instance } });
  const byPosition = inOrder([entry("c", 3, 1), entry("a", 1, 3), entry("b", 2, 2)]);
  assert.deepEqual(byPosition.map((e) => e.file.name), ["a", "b", "c"]);
  const byNumber = inOrder([entry("c", null, 1), entry("a", 5, 3), entry("b", null, 2)]);
  assert.deepEqual(byNumber.map((e) => e.file.name), ["c", "b", "a"]);
  const byName = inOrder([entry("s10", null, undefined), entry("s9", null, undefined), entry("s1", null, undefined)]);
  assert.deepEqual(byName.map((e) => e.file.name), ["s1", "s9", "s10"]);
});

test("a decoded DICOM picture becomes gray with the file's window", () => {
  const image = {
    rows: 1, columns: 4, color: false, slope: 2, intercept: -100, invert: false,
    getPixelData: () => new Uint16Array([50, 100, 150, 200]), // 0, 100, 200, 300 after the scale
  };
  const gray = grayOf(image, { window: { centre: 150.5, width: 301 } });
  assert.deepEqual(Array.from(gray).map(Math.round), [0, 85, 170, 255]);
  const already = grayOf({ ...image, preScale: { scaled: true }, getPixelData: () => new Float32Array([0, 100, 200, 300]) },
    { window: { centre: 150.5, width: 301 } });
  assert.deepEqual(Array.from(already).map(Math.round), [0, 85, 170, 255]);
  const turned = grayOf({ ...image, invert: true }, { window: { centre: 150.5, width: 301 } });
  assert.deepEqual(Array.from(turned).map(Math.round), [255, 170, 85, 0]);
  const colour = grayOf({ rows: 1, columns: 2, color: true, getPixelData: () => new Uint8Array([255, 255, 255, 0, 0, 0]) }, {});
  assert.deepEqual(Array.from(colour).map(Math.round), [255, 0]);
  const noWindow = grayOf(image, { window: null });
  assert.equal(Math.round(noWindow[0]), 0);
  assert.equal(Math.round(noWindow[3]), 255);
});

test("the contrast controls change the picture and not the values of the file", async () => {
  const image = {
    rows: 1, columns: 4, color: false, slope: 1, intercept: 0, invert: false,
    getPixelData: () => new Uint16Array([0, 100, 200, 300]),
  };
  const header = { window: { centre: 150.5, width: 301 } };
  const plain = Array.from(grayOf(image, header)).map(Math.round);
  assert.deepEqual(Array.from(grayOf(image, header, { brightness: 0, contrast: 0 })).map(Math.round), plain);
  const bright = Array.from(grayOf(image, header, { brightness: 50, contrast: 0 })).map(Math.round);
  assert.deepEqual(bright, [128, 213, 255, 255]);
  const read = valuesOf(image, header);
  assert.deepEqual(Array.from(read.values), [0, 100, 200, 300]);
  assert.deepEqual([read.window.low, read.window.high, read.fromFile], [0, 300, true]);
  assert.equal(valuesOf(image, { window: null }).fromFile, false);

  const scan = await openNifti(niftiFile({ dims: [6, 8, 10], voxels: indexVolume(), affine: RAS, code: 4, bits: 16 }));
  const before = await scan.slice(2, "sagittal");
  const after = await scan.slice(2, "sagittal", { brightness: 40, contrast: 30 });
  const again = await scan.slice(2, "sagittal", { brightness: 0, contrast: 0 });
  assert.deepEqual([after.width, after.height, after.spacing], [before.width, before.height, before.spacing]);
  assert.notDeepEqual(Array.from(after.gray), Array.from(before.gray));
  assert.deepEqual(Array.from(again.gray), Array.from(before.gray));
  assert.deepEqual(again.window, before.window);
  assert.equal(before.window.fromFile, false);
  assert.ok(after.window.high - after.window.low < before.window.high - before.window.low);
  assert.ok(after.window.low < before.window.low);
});

test("a NIfTI file says which view is from the side and how far apart its slices lie", async () => {
  const scan = await openNifti(niftiFile({ dims: [6, 8, 10], voxels: indexVolume(), affine: RAS, code: 4, bits: 16 }));
  assert.deepEqual(scan.stack("sagittal"), { sideView: true, gap: 2, upright: true });
  assert.deepEqual(scan.stack("coronal"), { sideView: false, gap: 1, upright: false });
  assert.deepEqual(scan.stack("axial"), { sideView: false, gap: 1, upright: false });
  // Stored with the third index running from right to left, 3 mm a slice.
  const turned = await openNifti(niftiFile({
    dims: [6, 8, 10], voxels: indexVolume(), affine: [[0, 0, -3, 0], [1, 0, 0, 0], [0, 1, 0, 0]], code: 4, bits: 16,
  }));
  assert.deepEqual(turned.stack("sagittal"), { sideView: true, gap: 3, upright: true });
  assert.equal(turned.count("sagittal"), 10);
});

test("a DICOM series says whether its slices are side views and how far apart they lie", () => {
  const side = headerFromBytes(dicomBytes({
    rows: 2, columns: 2, pixels: [1, 2, 3, 4], spacing: [1, 1], position: [12.5, -100, 80],
  }));
  // Rows to the front and columns to the bottom: the picture faces the person's side.
  assert.ok(Math.abs(side.sideways - 1) < 1e-9);
  assert.equal(headerFromBytes(dicomBytes({ rows: 2, columns: 2, pixels: [1, 2, 3, 4], spacing: null })).sideways, null);

  const at = (along, sideways = 1) => ({ along, sideways });
  assert.deepEqual(stackOf([at(-8), at(-4), at(0), at(4)], false), { sideView: true, gap: 4, upright: false });
  assert.deepEqual(stackOf([at(0, 0.1), at(1, 0.1), at(2, 0.1)], false), { sideView: false, gap: 1, upright: false });
  // Not told which way the pictures face, or where the slices lie.
  assert.deepEqual(stackOf([at(null, null), at(null, null)], false), { sideView: null, gap: null, upright: false });
  // Slices that are not evenly spaced, and one file holding every frame.
  assert.equal(stackOf([at(0), at(4), at(12), at(16)], false).gap, null);
  assert.equal(stackOf([at(0), at(0), at(0)], true).gap, null);
  assert.equal(stackOf([at(0)], false).gap, null);
});
