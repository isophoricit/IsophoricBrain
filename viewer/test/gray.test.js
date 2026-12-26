import assert from "node:assert/strict";
import { test } from "node:test";

import { adjustWindow, dicomWindow, percentileWindow, squarePixels, tidy, toGray } from "../src/gray.js";

test("the percentile window leaves out the far ends", () => {
  const values = new Float32Array(1000);
  for (let i = 0; i < 1000; i += 1) values[i] = i;
  values[0] = -1e6;
  values[999] = 1e6;
  const window = percentileWindow(values);
  assert.ok(window.low >= 1 && window.low <= 10);
  assert.ok(window.high >= 990 && window.high <= 998);
});

test("a flat picture still gets a window", () => {
  assert.deepEqual(percentileWindow(new Float32Array(10).fill(7)), { low: 7, high: 8 });
  assert.deepEqual(percentileWindow(new Float32Array(0)), { low: 0, high: 1 });
});

test("the DICOM window follows the standard's formula", () => {
  assert.deepEqual(dicomWindow(128, 256), { low: 0, high: 255 });
  assert.deepEqual(dicomWindow(40, 80), { low: 0, high: 79 });
  assert.equal(dicomWindow(40, 0), null);
});

test("values become gray levels, clipped, and can be turned over", () => {
  const gray = toGray(new Float32Array([-5, 0, 50, 100, 500, NaN]), 0, 100);
  assert.deepEqual(Array.from(gray), [0, 0, 127.5, 255, 255, 0]);
  const turned = toGray(new Float32Array([0, 100]), 0, 100, true);
  assert.deepEqual(Array.from(turned).map(Math.round), [255, 0]);
});

test("square pixels are kept as they are", () => {
  const out = squarePixels(new Float32Array([0, 10.4, 20.6, 255]), 2, 2, 0.5, 0.5);
  assert.deepEqual(Array.from(out.gray), [0, 10, 21, 255]);
  assert.deepEqual([out.width, out.height, out.spacing, out.resampled], [2, 2, 0.5, false]);
});

test("no pixel size in the file gives no pixel size", () => {
  const out = squarePixels(new Float32Array(4), 2, 2, 0, 0);
  assert.equal(out.spacing, null);
  assert.equal(out.resampled, false);
});

test("pixels twice as high as wide are redrawn square", () => {
  // 4 wide, 3 high; each pixel 0.5 mm wide and 1 mm high: 2 mm by 3 mm.
  const gray = new Float32Array([
    0, 0, 0, 0,
    100, 100, 100, 100,
    200, 200, 200, 200,
  ]);
  const out = squarePixels(gray, 4, 3, 0.5, 1);
  assert.deepEqual([out.width, out.height, out.spacing, out.resampled], [4, 6, 0.5, true]);
  // Rows sit at 0, 0.5, 1, 1.5, 2 and 2.5 of the old rows.
  const column = [0, 1, 2, 3, 4, 5].map((y) => out.gray[y * 4]);
  assert.deepEqual(column, [0, 50, 100, 150, 200, 200]);
});

test("a distance in millimetres is the same before and after squaring", () => {
  // A bright band 8 pixels wide at 0.7 mm a pixel is 5.6 mm; drawn square at
  // 0.35 mm a pixel it must be 16 pixels.
  const width = 40;
  const gray = new Float32Array(width * 2);
  for (let y = 0; y < 2; y += 1) for (let x = 10; x < 18; x += 1) gray[y * width + x] = 255;
  const out = squarePixels(gray, width, 2, 0.7, 0.35);
  assert.deepEqual([out.width, out.height, out.spacing], [80, 2, 0.35]);
  let bright = 0;
  for (let x = 0; x < out.width; x += 1) bright += out.gray[x] / 255;
  assert.ok(Math.abs(bright * out.spacing - 5.6) < 0.01, String(bright * out.spacing));
});

test("pixel sizes are rounded to six figures", () => {
  assert.equal(tidy(0.4882810115814209), 0.488281);
  assert.equal(tidy(1), 1);
});

test("brightness and contrast at zero leave the window as it is", () => {
  assert.deepEqual(adjustWindow({ low: 10, high: 110 }), { low: 10, high: 110 });
  assert.deepEqual(adjustWindow({ low: 10, high: 110 }, 0, 0), { low: 10, high: 110 });
  assert.deepEqual(adjustWindow({ low: 10, high: 110 }, NaN, undefined), { low: 10, high: 110 });
});

test("more brightness shows lower values as white, more contrast narrows the window", () => {
  // Brightness moves the window by up to its own width and keeps the width.
  assert.deepEqual(adjustWindow({ low: 0, high: 100 }, 50, 0), { low: -50, high: 50 });
  assert.deepEqual(adjustWindow({ low: 0, high: 100 }, -100, 0), { low: 100, high: 200 });
  // Contrast keeps the centre; full contrast is an eighth of the width.
  assert.deepEqual(adjustWindow({ low: 0, high: 160 }, 0, 100), { low: 70, high: 90 });
  assert.deepEqual(adjustWindow({ low: 70, high: 90 }, 0, -100), { low: 0, high: 160 });
  // Values past the ends of the controls are held at the ends.
  assert.deepEqual(adjustWindow({ low: 0, high: 100 }, 500, 0), adjustWindow({ low: 0, high: 100 }, 100, 0));
  // A brighter setting never makes a pixel darker.
  const values = new Float32Array([0, 25, 50, 75, 100]);
  const plain = toGray(values, 0, 100);
  const shown = adjustWindow({ low: 0, high: 100 }, 30, 0);
  const brighter = toGray(values, shown.low, shown.high);
  for (let i = 0; i < values.length; i += 1) assert.ok(brighter[i] >= plain[i]);
});
