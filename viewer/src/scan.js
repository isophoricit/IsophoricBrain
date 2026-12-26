// The scan reader of the measuring screen: opens DICOM and NIfTI files that
// the user picked and hands back one slice at a time as an 8-bit gray picture
// with square pixels and its pixel size. The files are read in the web
// browser; nothing is sent anywhere.
//
// openFiles(files) resolves to:
//   kind         "DICOM" or "NIfTI"
//   name         a short name for the picture line
//   description  one sentence about the size of the scan
//   notes        sentences to show with it
//   planes       viewing directions to choose from ([] for DICOM)
//   plane        the one to start with
//   count(plane), middle(plane)
//   slice(index, plane, adjust) -> Promise of
//                { width, height, gray, spacing, notes, window }
//                adjust is { brightness, contrast }, each -100..100, or
//                nothing; window is { low, high, fromFile }: the values
//                shown as black and as white
//                spacing is millimetres per pixel, or null when the file
//                gives none
//   close()

import { isNiftiName, openNifti } from "./nifti.js";

async function looksLikeNifti(file) {
  if (isNiftiName(file.name)) return true;
  // An uncompressed NIfTI-1 file has "n+1" or "ni1" at byte 344.
  const bytes = new Uint8Array(await file.slice(344, 348).arrayBuffer());
  const magic = String.fromCharCode(...bytes.slice(0, 3));
  return magic === "n+1" || magic === "ni1";
}

export async function openFiles(files) {
  const list = Array.from(files);
  if (!list.length) throw new Error("no file was chosen");
  const flags = await Promise.all(list.map(looksLikeNifti));
  const niftiFiles = list.filter((file, index) => flags[index]);
  if (niftiFiles.length) {
    const scan = await openNifti(niftiFiles[0]);
    if (list.length > 1) scan.notes.push("Several files were chosen; only " + niftiFiles[0].name + " was opened.");
    return scan;
  }
  const { openDicom } = await import("./dicom.js");
  return openDicom(list);
}
