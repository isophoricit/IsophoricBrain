// Names for the files the measuring screen saves.
//
// A saved file is always a new file. Its name is made from the name of the
// picture it belongs to, what was saved and the time, and it is never the
// name of a file that was opened or saved earlier in the session.

export const KINDS = ["marked", "points", "report"];

// The end of a name this module made, so that a saved file that is opened
// again does not grow a second ending.
const OURS = /-(?:marked|points|report)-\d{8}-\d{6}(?:-\d+)?$/;

function clean(text) {
  return String(text || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^A-Za-z0-9._-]+/g, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^[-.]+|[-.]+$/g, "");
}

// The name of a file without its folder and its ending, with only letters,
// digits, dots, dashes and underscores left. Never empty.
export function stem(name) {
  let text = String(name || "").split(/[\\/]/).pop();
  text = text.replace(/\.nii\.gz$/i, "");
  // An ending is up to five letters or digits with a letter among them, so
  // the last part of a name made of numbers and dots is kept.
  text = text.replace(/\.(?=[A-Za-z0-9]{1,5}$)[0-9]*[A-Za-z][A-Za-z0-9]*$/, "");
  text = clean(text).replace(OURS, "");
  if (text.length > 60) text = text.slice(0, 60).replace(/[-.]+$/, "");
  return text || "picture";
}

// The time as YYYYMMDD-HHMMSS on this computer's clock.
export function stamp(date) {
  const two = (value) => String(value).padStart(2, "0");
  return (
    String(date.getFullYear()).padStart(4, "0") +
    two(date.getMonth() + 1) +
    two(date.getDate()) +
    "-" +
    two(date.getHours()) +
    two(date.getMinutes()) +
    two(date.getSeconds())
  );
}

// The name for a file to save.
//   source  the name of the file the picture came from
//   detail  which part of it, for example "slice-3" (may be empty)
//   kind    one of KINDS
//   ending  the ending of the new file, without the dot
//   date    the time of saving
//   taken   names that must not be used (a Set of lower-case names)
export function saveName({ source, detail, kind, ending, date, taken }) {
  if (!KINDS.includes(kind)) throw new Error("unknown kind of saved file: " + kind);
  const end = clean(ending).toLowerCase();
  if (!end) throw new Error("a saved file needs an ending");
  const part = clean(detail);
  const base = stem(source) + (part ? "-" + part : "") + "-" + kind + "-" + stamp(date);
  const used = (name) => Boolean(taken) && taken.has(name.toLowerCase());
  let name = base + "." + end;
  for (let count = 2; used(name); count += 1) name = base + "-" + count + "." + end;
  return name;
}
