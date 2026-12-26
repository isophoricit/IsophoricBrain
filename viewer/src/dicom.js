// Reading DICOM files into slices: one file, the files of one series, or one
// multi-frame file.

import { inOrder, readForLoading } from "./dicomHeader.js";
import { adjustWindow, dicomWindow, percentileWindow, resampleNote, squarePixels, tidy, toGray } from "./gray.js";

let pixelsModule = null;
let opened = 0;

function pixels() {
  if (!pixelsModule) pixelsModule = import("./dicomPixels.js");
  return pixelsModule;
}

// The values of one decoded picture, the window they are shown in when the
// contrast is left alone, and whether black and white are swapped.
export function valuesOf(image, header) {
  const data = image.getPixelData();
  const count = image.rows * image.columns;
  const values = new Float32Array(count);
  if (image.color) {
    const parts = Math.round(data.length / count);
    for (let i = 0, j = 0; i < count; i += 1, j += parts) {
      values[i] = 0.299 * data[j] + 0.587 * data[j + 1] + 0.114 * data[j + 2];
    }
    return { values, window: { low: 0, high: 255 }, invert: false, fromFile: false };
  }
  const scaled = Boolean(image.preScale && image.preScale.scaled);
  const slope = scaled ? 1 : image.slope || 1;
  const intercept = scaled ? 0 : image.intercept || 0;
  for (let i = 0; i < count; i += 1) values[i] = data[i] * slope + intercept;
  const stated = header.window && dicomWindow(header.window.centre, header.window.width);
  return {
    values,
    window: stated || percentileWindow(values),
    invert: Boolean(image.invert),
    fromFile: Boolean(stated),
  };
}

// One decoded picture as gray levels 0..255 (not yet rounded). `adjust` is
// { brightness, contrast } from the screen's controls, or nothing.
export function grayOf(image, header, adjust) {
  const read = valuesOf(image, header);
  const shown = adjustWindow(read.window, adjust && adjust.brightness, adjust && adjust.contrast);
  return toGray(read.values, shown.low, shown.high, read.invert);
}

// What the screen needs to look for the midline slice of a series, from the
// headers of its slices in order: whether they are side views (null when the
// files do not say), and the distance between neighbouring slices in
// millimetres (null when the files do not give it). `oneFile` is true for a
// single file holding every frame, whose one header places only the first.
export function stackOf(headers, oneFile) {
  const first = headers[0];
  const sideView = first && first.sideways !== null && first.sideways !== undefined
    ? first.sideways > 0.8
    : null;
  let gap = null;
  if (!oneFile && headers.length > 1 && headers.every((header) => header.along !== null)) {
    const steps = [];
    for (let i = 1; i < headers.length; i += 1) steps.push(Math.abs(headers[i].along - headers[i - 1].along));
    steps.sort((a, b) => a - b);
    const middle = steps[Math.floor(steps.length / 2)];
    // Slices that are not evenly spaced cannot be paired off by distance.
    if (middle > 0 && steps[0] > 0.8 * middle && steps[steps.length - 1] < 1.25 * middle) gap = middle;
  }
  // A DICOM picture is stored as it is to be shown, but nothing in these
  // headers is checked for which way up the head is.
  return { sideView, gap, upright: false };
}

export async function openDicom(files) {
  const read = [];
  let notDicom = 0;
  for (const file of files) {
    const got = await readForLoading(file);
    if (got) read.push({ file: got.file, header: got.header });
    else notDicom += 1;
  }
  if (!read.length) {
    throw new Error(files.length === 1
      ? files[0].name + " is not a DICOM picture file or a NIfTI file"
      : "none of the " + files.length + " files is a DICOM picture file");
  }

  // Keep the series with the most files.
  const groups = new Map();
  for (const entry of read) {
    if (!groups.has(entry.header.series)) groups.set(entry.header.series, []);
    groups.get(entry.header.series).push(entry);
  }
  let chosen = [];
  for (const group of groups.values()) if (group.length > chosen.length) chosen = group;
  chosen = inOrder(chosen);

  const notes = [];
  if (notDicom) notes.push(notDicom + " file(s) were not DICOM picture files and were left out.");
  if (read.length > chosen.length) {
    notes.push((read.length - chosen.length) + " file(s) of other series were left out.");
  }

  // The loader keeps one list of files for the whole page. Opening new files
  // clears it; closing an older scan afterwards must not clear the new one.
  const module = await pixels();
  module.forget();
  opened += 1;
  const mine = opened;
  const slices = [];
  if (chosen.length === 1 && chosen[0].header.frames > 1) {
    const id = module.add(chosen[0].file);
    for (let frame = 1; frame <= chosen[0].header.frames; frame += 1) {
      slices.push({ id, frame, header: chosen[0].header });
    }
  } else {
    for (const entry of chosen) slices.push({ id: module.add(entry.file), frame: 1, header: entry.header });
    if (chosen.some((entry) => entry.header.frames > 1)) {
      notes.push("Some files hold several frames; the first frame of each is shown.");
    }
  }

  const first = chosen[0].header;
  let description = "DICOM, " + slices.length + (slices.length === 1 ? " slice, " : " slices, ") +
    first.columns + " x " + first.rows + " pixels";
  description += first.spacing
    ? " of " + tidy(first.spacing.width) + " x " + tidy(first.spacing.height) + " mm."
    : "; the file gives no pixel size.";

  // The values of the slice last shown, kept so that moving the contrast
  // controls does not decode the picture again.
  let kept = null;

  async function slice(index, plane, adjust) {
    const entry = slices[index];
    if (!kept || kept.index !== index) {
      const image = await module.load(entry.id, entry.frame);
      if (image.rows !== entry.header.rows || image.columns !== entry.header.columns) {
        throw new Error("the picture that was read does not have the size its file states");
      }
      kept = { index, rows: image.rows, columns: image.columns, read: valuesOf(image, entry.header) };
    }
    const { read, rows, columns } = kept;
    const shown = adjustWindow(read.window, adjust && adjust.brightness, adjust && adjust.contrast);
    const gray = toGray(read.values, shown.low, shown.high, read.invert);
    const spacing = entry.header.spacing;
    const sx = spacing ? spacing.width : 0;
    const sy = spacing ? spacing.height : 0;
    const squared = squarePixels(gray, columns, rows, sx, sy);
    return {
      width: squared.width,
      height: squared.height,
      gray: squared.gray,
      spacing: squared.spacing,
      notes: squared.resampled ? [resampleNote(sx, sy)] : [],
      window: { low: tidy(shown.low), high: tidy(shown.high), fromFile: read.fromFile },
    };
  }

  return {
    kind: "DICOM",
    name: chosen.length === 1 ? chosen[0].file.name : chosen.length + " DICOM files",
    description,
    notes,
    planes: [],
    plane: "",
    count: () => slices.length,
    middle: () => Math.floor((slices.length - 1) / 2),
    stack: () => stackOf(slices.map((entry) => entry.header), chosen.length === 1),
    slice,
    close() {
      kept = null;
      if (mine === opened) module.forget();
    },
  };
}
