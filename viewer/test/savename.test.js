// The names of the files the measuring screen saves: always new, never the
// name of a file that was opened.

import assert from "node:assert/strict";
import { test } from "node:test";

import { KINDS, saveName, stamp, stem } from "../../src/isophoricbrain/screen/savename.js";

const WHEN = new Date(2031, 0, 5, 9, 7, 3); // 5 January 2031, 09:07:03
const ENDINGS = { marked: "png", points: "json", report: "txt" };

test("the time is written as date and time of day", () => {
  assert.equal(stamp(WHEN), "20310105-090703");
  assert.equal(stamp(new Date(1999, 11, 31, 23, 59, 59)), "19991231-235959");
});

test("the stem drops the folder and the ending", () => {
  assert.equal(stem("head.png"), "head");
  assert.equal(stem("C:\\scans\\head.dcm"), "head");
  assert.equal(stem("/home/me/brain.nii.gz"), "brain");
  assert.equal(stem("brain.NII.GZ"), "brain");
  assert.equal(stem("Screen Recording (2).mp4"), "Screen-Recording-2");
  assert.equal(stem("IM000001"), "IM000001");
  assert.equal(stem("5 DICOM files"), "5-DICOM-files");
});

test("a name made of numbers and dots keeps its last part", () => {
  assert.equal(stem("1.2.840.10008.5.1.4"), "1.2.840.10008.5.1.4");
  assert.equal(stem("1.2.840.10008.5.1.4.dcm"), "1.2.840.10008.5.1.4");
});

test("the stem is never empty and has no characters a file name cannot hold", () => {
  for (const name of ["", ".", "..", "???", "<>:\"|?*", "\u8133.png", "a/b\\", null, undefined]) {
    const text = stem(name);
    assert.match(text, /^[A-Za-z0-9][A-Za-z0-9._-]*$/, String(name));
  }
  assert.equal(stem("caf\u00e9 na\u00efve.png"), "cafe-naive");
  assert.ok(stem("x".repeat(300) + ".png").length <= 60);
});

test("a saved name says what it is and when it was saved", () => {
  assert.equal(
    saveName({ source: "head.dcm", detail: "slice-3", kind: "marked", ending: "png", date: WHEN, taken: new Set() }),
    "head-slice-3-marked-20310105-090703.png"
  );
  assert.equal(
    saveName({ source: "clip.mp4", detail: "at-2.500s", kind: "points", ending: "json", date: WHEN, taken: new Set() }),
    "clip-at-2.500s-points-20310105-090703.json"
  );
  assert.equal(
    saveName({ source: "", detail: "", kind: "report", ending: "txt", date: WHEN }),
    "picture-report-20310105-090703.txt"
  );
});

test("a saved name is never the name of an opened file", () => {
  // Every name a save could produce for these files, tried against the files
  // themselves, whatever their endings and capitals.
  const opened = [
    "head.png",
    "HEAD.PNG",
    "head.json",
    "head.txt",
    "points.json",
    "report.txt",
    "marked-picture.png",
    "head-marked-20310105-090703.png",
    "Head-Points-20310105-090703.JSON",
    "head-report-20310105-090703.txt",
    "head-marked-20310105-090703-2.png",
  ];
  const taken = new Set(opened.map((name) => name.toLowerCase()));
  for (const source of opened) {
    for (const kind of KINDS) {
      const name = saveName({ source, detail: "", kind, ending: ENDINGS[kind], date: WHEN, taken });
      assert.ok(!taken.has(name.toLowerCase()), source + " -> " + name);
    }
  }
});

test("saving twice in the same second gives two names", () => {
  const taken = new Set();
  const names = [];
  for (let i = 0; i < 4; i += 1) {
    const name = saveName({ source: "head.png", kind: "marked", ending: "png", date: WHEN, taken });
    taken.add(name.toLowerCase());
    names.push(name);
  }
  assert.deepEqual(names, [
    "head-marked-20310105-090703.png",
    "head-marked-20310105-090703-2.png",
    "head-marked-20310105-090703-3.png",
    "head-marked-20310105-090703-4.png",
  ]);
});

test("a saved file that is opened again does not grow a second ending", () => {
  const name = saveName({
    source: "head-marked-20300101-000000.png",
    kind: "marked",
    ending: "png",
    date: WHEN,
    taken: new Set(["head-marked-20300101-000000.png"]),
  });
  assert.equal(name, "head-marked-20310105-090703.png");
});

test("an unknown kind or a missing ending is refused", () => {
  assert.throws(() => saveName({ source: "a.png", kind: "copy", ending: "png", date: WHEN }));
  assert.throws(() => saveName({ source: "a.png", kind: "marked", ending: "", date: WHEN }));
});
