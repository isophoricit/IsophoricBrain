// Decoding the pictures of DICOM files, with cornerstone3D's DICOM image
// loader. This part is large (it carries the decoders for compressed files),
// so it is fetched only when a DICOM file is opened.

import { cache, imageLoader, init as coreInit } from "@cornerstonejs/core";
import { init as dicomInit, wadouri } from "@cornerstonejs/dicom-image-loader";

let started = null;
let held = []; // places in the loader's file list that hold a file now

export function start() {
  if (!started) {
    started = (async () => {
      await coreInit();
      dicomInit({ maxWebWorkers: 1 });
    })();
  }
  return started;
}

// Hand a file to the loader; the answer names it in later calls. The loader
// numbers the files as they come and remembers details under that number, so
// a number is never given out twice: see forget().
export function add(file) {
  const id = wadouri.fileManager.add(file);
  held.push(Number(id.slice(id.indexOf(":") + 1)));
  return id;
}

// The decoded picture of one frame (counted from 1) of a file. The values are
// asked for as stored, without the rescale slope and intercept applied.
export async function load(imageId, frame) {
  await start();
  const id = frame > 1 ? imageId + "?frame=" + frame : imageId;
  return imageLoader.loadImage(id, { priority: 0, requestType: "interaction", preScale: { enabled: false } });
}

// Let go of every file. The places in the loader's list are emptied, not
// reused, so that the next file opened cannot be mistaken for an earlier one.
export function forget() {
  for (const index of held) wadouri.fileManager.remove(index);
  held = [];
  cache.purgeCache();
  wadouri.dataSetCacheManager.purge();
}
