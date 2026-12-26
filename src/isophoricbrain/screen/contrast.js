// The brightness and contrast controls of the measuring screen. They change
// how a picture is shown; the file that was opened is never changed.

// The window after the brightness and contrast controls: the values shown as
// black (`low`) and as white (`high`). Both controls run from -100 to 100,
// and 0 for both leaves the window as it is. Brightness moves the window by
// up to its own width (more brightness shows lower values as white);
// contrast makes it up to eight times narrower or wider.
export function adjustWindow(window, brightness = 0, contrast = 0) {
  const limit = (value) => (Number.isFinite(value) ? Math.min(100, Math.max(-100, value)) : 0);
  const b = limit(brightness);
  const k = limit(contrast);
  if (!b && !k) return { low: window.low, high: window.high };
  const span = window.high - window.low;
  const width = span * Math.pow(8, -k / 100);
  const centre = (window.low + window.high) / 2 - (b / 100) * span;
  return { low: centre - width / 2, high: centre + width / 2 };
}

// True when the controls are away from their middle.
export function isAdjusted(adjust) {
  return Boolean(adjust && (adjust.brightness || adjust.contrast));
}

// The same controls for a picture that is already 8-bit, such as a picture
// file or a frame of a video: `data` holds red, green, blue and alpha for
// each pixel, and a new array of the same kind is returned. The three
// colours get the same change, and alpha is kept.
export function adjustPixels(data, brightness = 0, contrast = 0) {
  const shown = adjustWindow({ low: 0, high: 255 }, brightness, contrast);
  const scale = 255 / (shown.high - shown.low);
  const table = new Uint8ClampedArray(256);
  for (let level = 0; level < 256; level += 1) table[level] = Math.round((level - shown.low) * scale);
  const out = new Uint8ClampedArray(data.length);
  for (let i = 0; i < data.length; i += 4) {
    out[i] = table[data[i]];
    out[i + 1] = table[data[i + 1]];
    out[i + 2] = table[data[i + 2]];
    out[i + 3] = data[i + 3];
  }
  return out;
}

// The gray levels of the picture that end up black and white, for the note
// under the controls.
export function shownLevels(brightness = 0, contrast = 0) {
  const shown = adjustWindow({ low: 0, high: 255 }, brightness, contrast);
  return { low: Math.round(shown.low), high: Math.round(shown.high) };
}
