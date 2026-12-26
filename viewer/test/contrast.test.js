import assert from "node:assert/strict";
import { test } from "node:test";

import { adjustPixels, adjustWindow, isAdjusted, shownLevels } from "../../src/isophoricbrain/screen/contrast.js";
import { adjustWindow as fromReader } from "../src/gray.js";

// Four pixels: black, dark gray, light gray and white, with a colour and an
// alpha value that must come through.
function picture() {
  return new Uint8ClampedArray([
    0, 0, 0, 255,
    64, 64, 64, 255,
    192, 192, 192, 128,
    255, 100, 0, 255,
  ]);
}

test("the scan reader and the screen use one rule for the controls", () => {
  assert.equal(fromReader, adjustWindow);
});

test("controls at their middle leave a picture as it was opened", () => {
  assert.equal(isAdjusted({ brightness: 0, contrast: 0 }), false);
  assert.equal(isAdjusted(null), false);
  assert.equal(isAdjusted({ brightness: 5, contrast: 0 }), true);
  assert.equal(isAdjusted({ brightness: 0, contrast: -5 }), true);
  assert.deepEqual(Array.from(adjustPixels(picture(), 0, 0)), Array.from(picture()));
  assert.deepEqual(shownLevels(0, 0), { low: 0, high: 255 });
});

test("the controls return a new picture and do not touch the one given", () => {
  const given = picture();
  const out = adjustPixels(given, 40, 20);
  assert.notEqual(out, given);
  assert.deepEqual(Array.from(given), Array.from(picture()));
  assert.equal(out.length, given.length);
});

test("brightness lifts every colour and keeps alpha", () => {
  const out = adjustPixels(picture(), 50, 0);
  // The window moves down by half its width: levels -127.5 to 127.5 are shown.
  assert.deepEqual(shownLevels(50, 0), { low: -127, high: 128 });
  assert.deepEqual(Array.from(out.slice(0, 4)), [128, 128, 128, 255]);
  assert.deepEqual(Array.from(out.slice(4, 8)), [192, 192, 192, 255]);
  assert.deepEqual(Array.from(out.slice(8, 12)), [255, 255, 255, 128]);
  assert.deepEqual(Array.from(out.slice(12, 16)), [255, 228, 128, 255]);
});

test("contrast spreads the middle levels and holds the ends at black and white", () => {
  const out = adjustPixels(picture(), 0, 100);
  // An eighth of the width around the middle: levels 111.56 to 143.44.
  assert.deepEqual(shownLevels(0, 100), { low: 112, high: 143 });
  assert.deepEqual([out[0], out[4], out[8], out[12]], [0, 0, 255, 255]);
  const soft = adjustPixels(picture(), 0, -100);
  // Eight times the width: everything lands near the middle gray.
  for (const at of [0, 4, 8, 12]) assert.ok(soft[at] > 110 && soft[at] < 145, String(soft[at]));
  assert.ok(soft[0] < soft[4] && soft[4] < soft[8] && soft[8] < soft[12]);
});
