// Turning the numbers of one scan slice into an 8-bit gray picture with
// square pixels. Nothing here touches the page or the network.

// The values between which the gray scale is spread when the file gives no
// window: the 0.5th and the 99.5th percentile of a sample of the values.
export function percentileWindow(values, wanted = 200000) {
  const step = Math.max(1, Math.floor(values.length / wanted));
  const sample = [];
  for (let i = 0; i < values.length; i += step) {
    const value = values[i];
    if (Number.isFinite(value)) sample.push(value);
  }
  if (!sample.length) return { low: 0, high: 1 };
  sample.sort((a, b) => a - b);
  const at = (fraction) => sample[Math.min(sample.length - 1, Math.max(0, Math.round(fraction * (sample.length - 1))))];
  const low = at(0.005);
  const high = at(0.995);
  return high > low ? { low, high } : { low, high: low + 1 };
}

// The DICOM window (centre and width) as the lowest and highest value shown.
export function dicomWindow(centre, width) {
  if (!(width >= 1)) return null;
  if (width === 1) return { low: centre - 0.5, high: centre + 0.5 };
  return { low: centre - 0.5 - (width - 1) / 2, high: centre - 0.5 + (width - 1) / 2 };
}

// The window after the brightness and contrast controls: the same rule as
// the screen uses for picture files and video frames.
export { adjustWindow } from "../../src/isophoricbrain/screen/contrast.js";

// Values to gray levels 0..255 (not yet rounded), black at `low`, white at `high`.
export function toGray(values, low, high, invert = false) {
  const gray = new Float32Array(values.length);
  const scale = 255 / (high - low);
  for (let i = 0; i < values.length; i += 1) {
    let level = (values[i] - low) * scale;
    if (!(level > 0)) level = 0; // also catches NaN
    else if (level > 255) level = 255;
    gray[i] = invert ? 255 - level : level;
  }
  return gray;
}

// Round a pixel size for display and for the points file.
export function tidy(number) {
  return Number(number.toPrecision(6));
}

// Make the pixels square. `sx` is the width of a pixel in mm and `sy` its
// height. When they differ, the picture is redrawn at the smaller of the
// two, by linear interpolation, so that one pixel is the same length in both
// directions. Returns 8-bit gray, the new size and the pixel size (null when
// the file gave none).
export function squarePixels(gray, width, height, sx, sy) {
  const known = sx > 0 && sy > 0;
  if (!known || Math.abs(sx - sy) <= 1e-4 * Math.min(sx, sy)) {
    const out = new Uint8Array(gray.length);
    for (let i = 0; i < gray.length; i += 1) out[i] = Math.round(gray[i]);
    return { gray: out, width, height, spacing: known ? tidy(sx) : null, resampled: false };
  }
  const size = Math.min(sx, sy);
  const newWidth = Math.max(1, Math.round((width * sx) / size));
  const newHeight = Math.max(1, Math.round((height * sy) / size));
  const out = new Uint8Array(newWidth * newHeight);
  const kx = size / sx;
  const ky = size / sy;
  for (let y = 0; y < newHeight; y += 1) {
    // Pixel centres: the centre of the top-left pixel is at [0, 0].
    const fy = Math.min(Math.max(y * ky, 0), height - 1);
    const y0 = Math.floor(fy);
    const y1 = Math.min(y0 + 1, height - 1);
    const wy = fy - y0;
    for (let x = 0; x < newWidth; x += 1) {
      const fx = Math.min(Math.max(x * kx, 0), width - 1);
      const x0 = Math.floor(fx);
      const x1 = Math.min(x0 + 1, width - 1);
      const wx = fx - x0;
      const top = gray[y0 * width + x0] * (1 - wx) + gray[y0 * width + x1] * wx;
      const bottom = gray[y1 * width + x0] * (1 - wx) + gray[y1 * width + x1] * wx;
      out[y * newWidth + x] = Math.round(top * (1 - wy) + bottom * wy);
    }
  }
  return { gray: out, width: newWidth, height: newHeight, spacing: tidy(size), resampled: true };
}

export function resampleNote(sx, sy) {
  return "The file's pixels are " + tidy(sx) + " mm wide and " + tidy(sy) +
    " mm high, so the picture was redrawn with square pixels.";
}
