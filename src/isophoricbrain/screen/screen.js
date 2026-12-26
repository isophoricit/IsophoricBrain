"use strict";

// The measuring screen. This page does no arithmetic of its own on the
// measurements: it sends the points to the local program, which runs the same
// code as "isophoricbrain measure", and shows the report that comes back.
//
// Coordinates are picture pixels with the centre of the top-left pixel at
// [0, 0], x to the right and y downwards, as in the landmarks file.

(function () {
  const $ = (id) => document.getElementById(id);
  const canvas = $("canvas");
  const ctx = canvas.getContext("2d");
  const video = $("video");

  const PALETTE = ["#ffb000", "#35c4f0", "#ff6ec7", "#8be04e", "#ff7a45", "#b59cff", "#f6e05e"];
  const LINE_COLOURS = { gap: "#4dd9e6", ruler: "#f6e05e", calibration: "#ff6ec7" };
  const EDGE_COLOUR = "#8be04e";
  const HIT_RADIUS = 10;
  const FIND_BOX = "findbox"; // the two corners of the box for "Find inside a box"
  const UNSURE_COLOUR = "#ffd24a";
  const FRAME_STEP = 1 / 30;

  const state = {
    schema: null,
    image: null, // { canvas, width, height, name }
    imageId: null,
    uploading: null,
    videoMode: false, // true while a video frame or a scan slice is being chosen
    videoName: "",
    scan: null, // the opened scan files, from the scan reader
    scanPlane: "",
    scanIndex: 0,
    scanSlice: null, // the slice on show: { width, height, gray, spacing, notes }
    scanFresh: false, // true until a slice of the opened scan is first used
    adjust: { brightness: 0, contrast: 0 }, // the contrast controls, each -100..100
    adjusting: false, // true while a contrast control is being dragged
    plain: null, // a picture file or video frame as it was opened: { holder, name, source }
    scanSeq: 0,
    scanMidline: null, // where the scan mirrors left against right: { scan, plane, position, gap, from, symmetry, note }
    midlineSeq: 0,
    spacing: null,
    age: null,
    sex: "",
    points: {}, // landmark name -> [x, y]
    auto: {}, // landmark name -> { certain, average } for points the program placed and nobody has moved
    placement: null, // how the last placement by the program did in its checks, as the finder gave it
    finding: false, // true while the program is looking for the points
    findNote: null, // what the last search for the points said, as text
    lines: {}, // "gap:<key>", "ruler:<key>" or "calibration" -> { a, b }
    polarity: {}, // gap key -> "dark" or "bright"
    findings: {}, // Bern item key -> true, false or null
    extra: {}, // entries of an opened points file that the screen does not edit
    armed: null, // { type: "point", id } or { type: "line", id, end }
    selected: null,
    hover: null,
    pointer: null,
    drag: null,
    view: { scale: 1, ox: 0, oy: 0 },
    showNames: true,
    result: null,
    resultError: "",
    undo: [],
    measureTimer: null,
    measureSeq: 0,
  };

  // ---------------------------------------------------------------- helpers

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs || {})) {
      if (name === "class") node.className = value;
      else if (name === "text") node.textContent = value;
      else if (name.startsWith("data-")) node.setAttribute(name, value);
      else node[name] = value;
    }
    for (const child of children || []) {
      node.append(child);
    }
    return node;
  }

  async function api(path, options) {
    const response = await fetch(path, options);
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      data = {};
    }
    if (!response.ok) {
      const failure = new Error(data.error || "The program answered with error " + response.status + ".");
      failure.status = response.status;
      throw failure;
    }
    return data;
  }

  let statusTimer = null;
  function showStatus(text) {
    const box = $("status");
    box.textContent = text;
    box.hidden = !text;
    clearTimeout(statusTimer);
    if (text) statusTimer = setTimeout(() => { box.hidden = true; }, 6000);
  }

  function download(name, blob) {
    const url = URL.createObjectURL(blob);
    const link = el("a", { href: url, download: name });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  // Saving never touches a file that was opened. The page can only read the
  // files it is given; what it saves is a new file handed to the web browser
  // as a download, under a name no opened or saved file of the session has.
  const takenNames = new Set();
  let saveNames = null;

  function noteOpened(files) {
    for (const file of files) takenNames.add(String(file.name).toLowerCase());
  }

  async function saveAs(kind, ending, blob) {
    try {
      if (!saveNames) saveNames = import("./savename.js");
      const names = await saveNames;
      const source = (state.image && state.image.source) || { file: "", detail: "" };
      const name = names.saveName({
        source: source.file,
        detail: source.detail,
        kind: kind,
        ending: ending,
        date: new Date(),
        taken: takenNames,
      });
      takenNames.add(name.toLowerCase());
      download(name, blob);
      showStatus("Saved as a new file: " + name + ". The files that were opened are not changed.");
    } catch (error) {
      saveNames = null;
      showStatus("The file could not be saved: " + (error && error.message ? error.message : String(error)));
    }
  }

  function formatValue(value, unit) {
    const text = value.toFixed(2);
    if (unit === "mm") return text + " mm";
    if (unit === "deg") return text + "\u00b0";
    return text;
  }

  function titleFor(key) {
    const titles = (state.schema && state.schema.titles) || {};
    for (const group of (state.schema && state.schema.groups) || []) {
      if (group.key === key) return group.title;
    }
    for (const ratio of (state.schema && state.schema.ratios) || []) {
      if (ratio.key === key) return ratio.title;
    }
    return titles[key] || key;
  }

  function lineId(group) {
    return group.kind + ":" + group.key;
  }

  function lineComplete(line) {
    return Boolean(line && line.a && line.b);
  }

  function clampToPicture(point) {
    const image = state.image;
    return [
      Math.min(Math.max(point[0], -0.5), image.width - 0.5),
      Math.min(Math.max(point[1], -0.5), image.height - 0.5),
    ];
  }

  // ------------------------------------------------------------- the view

  function toScreen(point, view) {
    const v = view || state.view;
    return [v.ox + (point[0] + 0.5) * v.scale, v.oy + (point[1] + 0.5) * v.scale];
  }

  function toPicture(x, y) {
    const v = state.view;
    return [(x - v.ox) / v.scale - 0.5, (y - v.oy) / v.scale - 0.5];
  }

  function fit() {
    if (!state.image) return;
    // Keep clear of the tool buttons at the top and of the video bar at the bottom.
    const top = 50;
    const bottom = state.videoMode ? 70 : 8;
    const w = canvas.clientWidth;
    const h = Math.max(canvas.clientHeight - top - bottom, 50);
    const scale = Math.min((w - 16) / state.image.width, h / state.image.height);
    state.view.scale = scale > 0 ? scale : 1;
    state.view.ox = (w - state.image.width * state.view.scale) / 2;
    state.view.oy = top + (h - state.image.height * state.view.scale) / 2;
    draw();
  }

  function zoomAt(x, y, factor) {
    if (!state.image) return;
    const v = state.view;
    const scale = Math.min(Math.max(v.scale * factor, 0.02), 64);
    const k = scale / v.scale;
    v.ox = x - (x - v.ox) * k;
    v.oy = y - (y - v.oy) * k;
    v.scale = scale;
    draw();
  }

  function setScale(scale) {
    zoomAt(canvas.clientWidth / 2, canvas.clientHeight / 2, scale / state.view.scale);
  }

  function resizeCanvas() {
    const ratio = window.devicePixelRatio || 1;
    const w = Math.max(1, Math.round(canvas.clientWidth * ratio));
    const h = Math.max(1, Math.round(canvas.clientHeight * ratio));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    draw();
  }

  // ------------------------------------------------------------- drawing

  function groupColour(index) {
    return PALETTE[index % PALETTE.length];
  }

  function slotPoint(item) {
    return state.points[item.id] || (item.fallback ? state.points[item.fallback] : null) || null;
  }

  function measuredValue(key) {
    if (!state.result) return null;
    for (const entry of state.result.report.measurements) {
      if (entry.key === key) return entry;
    }
    return null;
  }

  function label(c, text, x, y, colour) {
    c.font = "12px system-ui, sans-serif";
    c.textBaseline = "middle";
    c.lineWidth = 3;
    c.strokeStyle = "rgba(0, 0, 0, 0.85)";
    c.strokeText(text, x, y);
    c.fillStyle = colour;
    c.fillText(text, x, y);
  }

  function segment(c, a, b, colour, width, dash) {
    c.beginPath();
    c.setLineDash(dash || []);
    c.moveTo(a[0], a[1]);
    c.lineTo(b[0], b[1]);
    c.lineWidth = width;
    c.strokeStyle = colour;
    c.stroke();
    c.setLineDash([]);
  }

  function handle(c, at, colour, chosen) {
    c.beginPath();
    c.arc(at[0], at[1], chosen ? 6 : 4.5, 0, Math.PI * 2);
    c.lineWidth = 3;
    c.strokeStyle = "rgba(0, 0, 0, 0.85)";
    c.stroke();
    c.lineWidth = 1.5;
    c.strokeStyle = colour;
    c.stroke();
    c.beginPath();
    c.arc(at[0], at[1], 1, 0, Math.PI * 2);
    c.fillStyle = colour;
    c.fill();
  }

  function isSelected(type, id, end) {
    const s = state.selected;
    return Boolean(s && s.type === type && s.id === id && (type === "point" || s.end === end));
  }

  function drawConnectors(c, view, group, colour) {
    const p = group.items.map((item) => {
      const point = slotPoint(item);
      return point ? toScreen(point, view) : null;
    });
    const entry = measuredValue(group.key);
    const text = entry ? formatValue(entry.value, entry.unit) : "";
    const faint = colour + "aa";
    if (group.geometry === "distance") {
      if (p[0] && p[1]) {
        segment(c, p[0], p[1], faint, 1.25);
        if (text) label(c, text, (p[0][0] + p[1][0]) / 2 + 8, (p[0][1] + p[1][1]) / 2 - 10, colour);
      }
    } else if (group.geometry === "angle") {
      if (p[0] && p[1]) segment(c, p[0], p[1], faint, 1.25);
      if (p[2] && p[3]) segment(c, p[2], p[3], faint, 1.25);
      if (text && p[0] && p[2]) label(c, text, (p[0][0] + p[2][0]) / 2 + 10, (p[0][1] + p[2][1]) / 2 - 12, colour);
    } else if (p[0] && p[1]) {
      // A point measured against the line through the first two points.
      segment(c, p[0], p[1], faint, 1.25);
      if (p[2]) {
        const dx = p[1][0] - p[0][0];
        const dy = p[1][1] - p[0][1];
        const length2 = dx * dx + dy * dy;
        if (length2 > 0) {
          const t = ((p[2][0] - p[0][0]) * dx + (p[2][1] - p[0][1]) * dy) / length2;
          const foot = [p[0][0] + dx * t, p[0][1] + dy * t];
          segment(c, p[2], foot, faint, 1.25, [4, 3]);
          if (text) label(c, text, p[2][0] + 10, p[2][1] + 14, colour);
        }
      }
    }
  }

  function drawLine(c, view, id, line, colour, text) {
    if (!line || !line.a) return;
    const a = toScreen(line.a, view);
    let b = line.b ? toScreen(line.b, view) : null;
    if (!b && state.pointer && view === state.view && state.armed && state.armed.id === id) {
      b = [state.pointer.x, state.pointer.y];
      segment(c, a, b, colour, 1.25, [5, 4]);
    } else if (b) {
      segment(c, a, b, "rgba(0, 0, 0, 0.7)", 3.5);
      segment(c, a, b, colour, 1.5);
      if (text) label(c, text, (a[0] + b[0]) / 2 + 8, (a[1] + b[1]) / 2 - 10, colour);
    }
    handle(c, a, colour, isSelected("line", id, "a"));
    if (line.b) handle(c, toScreen(line.b, view), colour, isSelected("line", id, "b"));
  }

  function drawEdges(c, view, key, line) {
    const edges = state.result && state.result.gap_edges ? state.result.gap_edges[key] : null;
    if (!edges || !lineComplete(line)) return;
    const a = toScreen(line.a, view);
    const b = toScreen(line.b, view);
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (!length) return;
    const nx = (-(b[1] - a[1]) / length) * 7;
    const ny = ((b[0] - a[0]) / length) * 7;
    for (const side of ["left", "right"]) {
      const at = toScreen(edges[side], view);
      segment(c, [at[0] - nx, at[1] - ny], [at[0] + nx, at[1] + ny], "rgba(0, 0, 0, 0.8)", 4);
      segment(c, [at[0] - nx, at[1] - ny], [at[0] + nx, at[1] + ny], EDGE_COLOUR, 2);
    }
  }

  function drawScene(c, view) {
    const image = state.image;
    c.imageSmoothingEnabled = view.scale < 2;
    c.drawImage(image.canvas, view.ox, view.oy, image.width * view.scale, image.height * view.scale);
    if (state.videoMode || !state.schema) return;

    const labelled = new Set();
    state.schema.groups.forEach((group, index) => {
      if (group.kind === "points") {
        const colour = groupColour(index);
        drawConnectors(c, view, group, colour);
        for (const item of group.items) {
          const point = state.points[item.id];
          if (!point) continue;
          const at = toScreen(point, view);
          const chosen = isSelected("point", item.id);
          handle(c, at, colour, chosen);
          if (state.auto[item.id]) autoRing(c, at, state.auto[item.id].certain ? colour : UNSURE_COLOUR);
          const hovered = state.hover && state.hover.type === "point" && state.hover.id === item.id;
          if ((state.showNames || chosen || hovered) && !labelled.has(item.id)) {
            labelled.add(item.id);
            label(c, item.label, at[0] + 9, at[1] + 1, colour);
          }
        }
      } else {
        const id = lineId(group);
        const line = state.lines[id];
        const entry = measuredValue(group.key);
        let text = entry ? formatValue(entry.value, entry.unit) : "";
        if (state.showNames && lineComplete(line)) text = group.title + (text ? "  " + text : "");
        drawLine(c, view, id, line, LINE_COLOURS[group.kind], text);
        if (group.kind === "gap") drawEdges(c, view, group.key, line);
      }
    });
    const calibration = state.lines.calibration;
    let text = "";
    if (lineComplete(calibration)) {
      const pixels = Math.hypot(calibration.b[0] - calibration.a[0], calibration.b[1] - calibration.a[1]);
      text = "Calibration  " + pixels.toFixed(1) + " px";
    }
    drawLine(c, view, "calibration", calibration, LINE_COLOURS.calibration, text);
    drawFindBox(c, view);
  }

  // A dashed ring round a point that the program placed and nobody has moved.
  function autoRing(c, at, colour) {
    c.save();
    c.setLineDash([3, 3]);
    c.lineWidth = 1.5;
    c.strokeStyle = colour;
    c.beginPath();
    c.arc(at[0], at[1], 10, 0, Math.PI * 2);
    c.stroke();
    c.restore();
  }

  // The box being dragged round the head for "Find inside a box".
  function drawFindBox(c, view) {
    const box = state.lines[FIND_BOX];
    if (!box || !box.a || view !== state.view || !state.pointer) return;
    const a = toScreen(box.a, view);
    const b = [state.pointer.x, state.pointer.y];
    c.save();
    c.setLineDash([6, 4]);
    c.lineWidth = 1.5;
    c.strokeStyle = UNSURE_COLOUR;
    c.strokeRect(Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]));
    c.restore();
  }

  function draw() {
    const ratio = window.devicePixelRatio || 1;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, canvas.clientWidth, canvas.clientHeight);
    if (state.image) drawScene(ctx, state.view);
  }

  // -------------------------------------------------- the list of items

  function buildGroups() {
    const host = $("groups");
    host.textContent = "";
    state.schema.groups.forEach((group, index) => {
      const colour = group.kind === "points" ? groupColour(index) : LINE_COLOURS[group.kind];
      const swatch = el("span", { class: "swatch" });
      swatch.style.background = colour;
      const summary = el("summary", {}, [
        swatch,
        el("span", { class: "title", text: group.title }),
        el("span", { class: "progress" }),
        el("span", { class: "value" }),
      ]);
      const body = el("div", { class: "body" }, [el("p", { class: "muted", text: group.description })]);
      const list = el("ul", { class: "items" });
      if (group.kind === "points") {
        for (const item of group.items) {
          let text = item.label;
          if (item.fallback) text += " (the " + item.fallback + " point is used if this is not placed)";
          list.append(el("li", {}, [
            el("button", { type: "button", class: "item", text: text, "data-point": item.id }),
            el("button", { type: "button", class: "remove", text: "\u00d7", title: "Remove this point", "data-remove-point": item.id }),
          ]));
        }
      } else {
        const id = lineId(group);
        const row = el("li", {}, [
          el("button", {
            type: "button",
            class: "item",
            text: group.kind === "gap" ? "Line across the gap (two clicks)" : "Straight line (two clicks)",
            "data-line": id,
          }),
        ]);
        if (group.kind === "gap") {
          const select = el("select", { title: "How the gap looks on the picture", "data-polarity": group.key }, [
            el("option", { value: "dark", text: "dark gap" }),
            el("option", { value: "bright", text: "bright gap" }),
          ]);
          row.append(select);
        }
        row.append(el("button", { type: "button", class: "remove", text: "\u00d7", title: "Remove this line", "data-remove-line": id }));
        list.append(row);
      }
      body.append(list);
      if (group.sources.length) {
        const sources = el("p", { class: "sources", text: "Reference values: " });
        group.sources.forEach((source, position) => {
          if (position) sources.append("; ");
          sources.append(el("a", { href: source.url, target: "_blank", rel: "noopener noreferrer", text: source.citation }));
          sources.append(" (" + source.evidence + ")");
        });
        body.append(sources);
      } else {
        body.append(el("p", { class: "sources", text: "No row in the reference table for this length on its own." }));
      }
      host.append(el("details", { class: "group", "data-key": group.key }, [summary, body]));
    });

    const findings = $("findings");
    findings.textContent = "";
    for (const item of state.schema.findings) {
      const select = el("select", { "data-finding": item.key }, [
        el("option", { value: "", text: "not assessed" }),
        el("option", { value: "yes", text: "present" }),
        el("option", { value: "no", text: "absent" }),
      ]);
      findings.append(el("label", { class: "finding" }, [el("span", { text: item.label }), select]));
    }
  }

  function refreshPanel() {
    if (!state.schema) return;
    const outside = new Set(state.result ? state.result.report.outside_published_cutoff : []);
    for (const group of state.schema.groups) {
      const node = document.querySelector('.group[data-key="' + group.key + '"]');
      if (!node) continue;
      const entry = measuredValue(group.key);
      node.querySelector(".value").textContent = entry
        ? valueWithMargin(entry) + (entry.margin.value === null ? " \u00b1 ?" : "")
        : "";
      node.querySelector(".value").title = entry ? marginText(entry.margin.text) + ": " + entry.margin.basis : "";
      node.classList.toggle("outside", outside.has(group.key));
      let progress = "";
      if (group.kind === "points") {
        const placed = group.items.filter((item) => slotPoint(item)).length;
        progress = placed ? placed + " of " + group.items.length : "";
        for (const item of group.items) {
          const button = node.querySelector('[data-point="' + item.id + '"]');
          button.classList.toggle("placed", Boolean(state.points[item.id]));
          const auto = state.points[item.id] ? state.auto[item.id] : null;
          button.classList.toggle("auto", Boolean(auto));
          button.classList.toggle("unsure", Boolean(auto && !auto.certain));
          button.title = !auto ? "" : auto.certain
            ? "Placed by the program. Check it against the picture."
            : "Placed by the program, which was not sure of it. Check it against the picture.";
          button.classList.toggle("armed", Boolean(state.armed && state.armed.type === "point" && state.armed.id === item.id));
        }
      } else {
        const id = lineId(group);
        const line = state.lines[id];
        const button = node.querySelector('[data-line="' + id + '"]');
        button.classList.toggle("placed", lineComplete(line));
        const drawnByProgram = Boolean(lineComplete(line) && state.auto[id]);
        button.classList.toggle("auto", drawnByProgram);
        button.title = drawnByProgram ? "Drawn by the program. Check it against the picture." : "";
        button.classList.toggle("armed", Boolean(state.armed && state.armed.type === "line" && state.armed.id === id));
        progress = lineComplete(line) && !entry ? "drawn" : "";
        if (group.kind === "gap") {
          node.querySelector("[data-polarity]").value = state.polarity[group.key] || "dark";
        }
      }
      node.querySelector(".progress").textContent = entry ? "" : progress;
    }
    for (const select of document.querySelectorAll("[data-finding]")) {
      const value = state.findings[select.getAttribute("data-finding")];
      select.value = value === true ? "yes" : value === false ? "no" : "";
    }

    const spacing = $("spacing");
    // A points file can give two sizes, for pixels that are not square; the box holds one number.
    const twoSizes = Array.isArray(state.spacing);
    if (document.activeElement !== spacing) {
      spacing.value = state.spacing === null || twoSizes ? "" : String(state.spacing);
    }
    $("spacing-status").textContent = state.spacing === null
      ? "No pixel size yet: angles and ratios are shown, lengths in millimetres are not."
      : twoSizes
        ? "The points file gives pixels that are not square: " + state.spacing[0] + " mm across and " +
          state.spacing[1] + " mm down. Lengths are worked out with both. A number typed here replaces them."
        : "Lengths are worked out at " + state.spacing + " mm per pixel.";
    const calibration = state.lines.calibration;
    let note = "";
    if (lineComplete(calibration)) {
      const pixels = Math.hypot(calibration.b[0] - calibration.a[0], calibration.b[1] - calibration.a[1]);
      note = "The calibration line is " + pixels.toFixed(1) + " pixels long.";
      if (!($("calibration-mm").value > 0)) note += " Type its real length to set the pixel size.";
    }
    $("calibration-status").textContent = note;
    const age = $("age");
    if (document.activeElement !== age) age.value = state.age === null ? "" : String(state.age);
    $("sex").value = state.sex;

    const hint = $("hint");
    hint.textContent = "";
    if (state.videoMode) {
      hint.hidden = true;
    } else if (state.armed) {
      hint.hidden = false;
      hint.append("Click on the picture to place: ");
      hint.append(el("strong", { text: armedLabel() }));
      hint.append("  (Esc to stop)");
    } else {
      hint.hidden = true;
    }
    canvas.classList.toggle("placing", Boolean(state.armed) && !state.videoMode);
    $("tools").hidden = !state.image;
    $("empty").hidden = Boolean(state.image);
    $("videobar").hidden = !(state.videoMode && !state.scan);
    $("scanbar").hidden = !(state.videoMode && state.scan);
    $("pick-frame").hidden = !(state.videoName && !state.videoMode);
    $("pick-slice").hidden = !(state.scan && !state.videoMode);
    const info = $("scan-info");
    info.hidden = !state.scan;
    info.textContent = state.scan ? [state.scan.description].concat(state.scan.notes).join(" ") : "";
    $("picture-contrast").hidden = !state.image;
    $("brightness").value = String(state.adjust.brightness);
    $("contrast-level").value = String(state.adjust.contrast);
    const shown = state.scan && state.scanSlice ? state.scanSlice.window : null;
    const changed = state.adjust.brightness !== 0 || state.adjust.contrast !== 0;
    let shownNote = "";
    if (shown) {
      shownNote = "Values from " + shown.low + " (black) to " + shown.high + " (white) are shown; " +
        (changed ? "set by hand." : shown.fromFile ? "this is the file's own setting." : "set automatically.");
    } else if (state.image && changed && contrastModule) {
      const levels = contrastModule.shownLevels(state.adjust.brightness, state.adjust.contrast);
      shownNote = "Gray levels from " + levels.low + " (black) to " + levels.high +
        " (white) of the opened picture are shown; set by hand.";
    } else if (state.image) {
      shownNote = "The picture is shown as it was opened.";
    }
    $("contrast-note").textContent = shownNote;

    const findStatus = $("find-status");
    findStatus.hidden = !state.finding && !state.findNote;
    findStatus.textContent = state.finding ? "Looking for the points\u2026" : state.findNote || "";
  }

  function armedLabel() {
    const armed = state.armed;
    if (armed.type === "point") {
      for (const group of state.schema.groups) {
        for (const item of group.items) {
          if (item.id === armed.id) return item.label;
        }
      }
      return armed.id;
    }
    if (armed.id === FIND_BOX) {
      return armed.end === "a" ? "one corner of a box round the head" : "the opposite corner of the box";
    }
    const end = armed.end === "a" ? "first end of the line" : "second end of the line";
    if (armed.id === "calibration") return "calibration line, " + end;
    return titleFor(armed.id.split(":")[1]) + ", " + end;
  }

  // ------------------------------------------------------------ results

  function sourceLink(entry) {
    const detail = el("span", { class: "detail" });
    detail.append(entry.citation + " (evidence: " + entry.evidence + "); ");
    detail.append(el("a", { href: entry.url, target: "_blank", rel: "noopener noreferrer", text: "source" }));
    return detail;
  }

  // Rows of a lead that are for a set age or sex, when that was not given.
  function notGivenText(lead) {
    const entries = lead.age_or_sex_not_given;
    const past = entries.filter((entry) => entry.past).length;
    const whom = [];
    for (const entry of entries) {
      if (entry.for_whom && !whom.includes(entry.for_whom)) whom.push(entry.for_whom);
    }
    let text = entries.length + " row(s) for a set age or sex were not used, because the age or sex was not given";
    text += " (" + past + " of them past the cut-off of the row).";
    if (whom.length <= 4) text += " They are for: " + whom.join("; ") + ".";
    return text + " Fill in the age and sex above to use them.";
  }

  // A measured value of a lead with its margin and its cut-off.
  function leadValue(entry) {
    const margin = entry.margin_text ? marginText(entry.margin_text) : "";
    const beside = !margin ? "" : margin.startsWith("\u00b1") ? " " + margin : " (" + margin + ")";
    return titleFor(entry.measurement) + " = " + entry.value_text + beside + " (cut-off " + entry.cutoff_text + ")";
  }

  // Leads for the clinician: the findings grouped by the condition the
  // sources link them to. The grouping, the order and every sentence come
  // from the program; this only lays them out.
  function renderLeads() {
    const host = $("leads");
    host.textContent = "";
    if (state.resultError || !state.result) {
      host.append(el("p", { class: "muted", text: "Nothing measured yet." }));
      return;
    }
    const report = state.result.report;
    const leads = report.leads || [];
    host.append(el("p", { class: "leadnote", text: report.leads_note }));
    const found = leads.filter((lead) => lead.status === "lead");
    if (!found.length) {
      host.append(el("p", {
        class: "muted",
        text: "No measurement taken is past a cut-off that a source links to a condition.",
      }));
    } else {
      host.append(el("p", { class: "muted", text: state.result.leads_order_note }));
    }
    const leadBox = (lead, heading) => {
      const box = el("div", { class: "lead" }, [
        el("h3", { text: heading }),
        el("p", { class: "summary", text: lead.summary }),
      ]);
      box.setAttribute("data-lead", lead.condition);
      if (lead.past_cutoff.length) {
        box.append(el("h4", { text: "Past a published cut-off" }));
        const list = el("ul");
        for (const entry of lead.past_cutoff) {
          const item = el("li", {}, [
            el("span", {
              class: "finding",
              text: leadValue(entry),
            }),
          ]);
          if (entry.reading) item.append(readingLine(entry.reading));
          if (entry.source_wording) item.append(el("span", { class: "detail", text: "source wording: " + entry.source_wording }));
          if (entry.population) item.append(el("span", { class: "detail", text: "group studied: " + entry.population }));
          if (entry.notes) item.append(el("span", { class: "detail", text: "note: " + entry.notes }));
          item.append(sourceLink(entry));
          list.append(item);
        }
        box.append(list);
      }
      if (lead.judged_by_eye.length) {
        box.append(el("h4", { text: "Judged by eye and marked present" }));
        const list = el("ul");
        for (const entry of lead.judged_by_eye) {
          const item = el("li", {}, [el("span", { class: "finding", text: entry.label })]);
          item.append(el("span", { class: "detail", text: "source wording: " + entry.source_wording }));
          item.append(sourceLink(entry));
          list.append(item);
        }
        box.append(list);
      }
      if (lead.within_cutoff.length) {
        box.append(el("h4", { text: "Within the published cut-off" }));
        const list = el("ul");
        for (const entry of lead.within_cutoff) {
          const item = el("li", {
            text: leadValue(entry),
          });
          if (entry.reading) item.append(readingLine(entry.reading));
          item.append(sourceLink(entry));
          list.append(item);
        }
        box.append(list);
      }
      if (lead.not_measured.length) {
        box.append(el("h4", { text: "Not measured, so not ruled in or out" }));
        box.append(el("p", {
          class: "summary",
          text: lead.not_measured.map((item) => titleFor(item.measurement)).join("; "),
        }));
      }
      if (lead.not_for_this_person.length) {
        box.append(el("p", {
          class: "summary",
          text: lead.not_for_this_person.length + " row(s) for another age or sex were not applied.",
        }));
      }
      if (lead.age_or_sex_not_given.length) {
        box.append(el("p", { class: "summary", text: notGivenText(lead) }));
      }
      if (lead.bern) {
        box.append(el("p", {
          class: "summary",
          text: lead.bern.complete
            ? "Bern score: " + lead.bern.min_total + ". See the Bern score under Measurements."
            : "Bern score: between " + lead.bern.min_total + " and " + lead.bern.max_total +
              ". See the Bern score under Measurements.",
        }));
      }
      return box;
    };
    found.forEach((lead, index) => {
      host.append(leadBox(lead, (index + 1) + ". " + lead.condition));
    });
    const below = leads.filter((lead) => lead.status === "below_score");
    if (below.length) {
      const boxes = below.map((lead) => {
        const box = leadBox(lead, lead.condition);
        box.classList.add("below-score");
        box.querySelector("h3").after(el("p", { class: "summary", text: lead.score.note }));
        return box;
      });
      host.append(el("details", { class: "leadmore", open: true }, [
        el("summary", {
          text: "Findings below the threshold of a published score, not counted as a lead (" + below.length + ")",
        }),
        ...boxes,
      ]));
    }
    const within = leads.filter((lead) => lead.status === "within");
    const notChecked = leads.filter((lead) => lead.status === "not_checked");
    const waiting = notChecked.filter((lead) => lead.why_not_checked === "age_or_sex_not_given");
    const otherPerson = notChecked.filter((lead) => lead.why_not_checked === "other_age_or_sex");
    const unchecked = notChecked.filter((lead) => !waiting.includes(lead) && !otherPerson.includes(lead));
    if (within.length) {
      const list = el("ul", { class: "leadlist" });
      for (const lead of within) {
        let text = lead.condition + " (taken: " + lead.measurements_checked.map(titleFor).join("; ");
        if (lead.not_measured.length) {
          text += ". Not measured: " + lead.not_measured.map((item) => titleFor(item.measurement)).join("; ");
        }
        list.append(el("li", { text: text + ")" }));
      }
      host.append(el("details", { class: "leadmore", open: true }, [
        el("summary", { text: "Checked, with nothing past a published cut-off (" + within.length + ")" }),
        list,
      ]));
    }
    if (waiting.length) {
      const list = el("ul", { class: "leadlist" });
      for (const lead of waiting) {
        list.append(el("li", { text: lead.condition + ". " + notGivenText(lead) }));
      }
      host.append(el("details", { class: "leadmore", open: true }, [
        el("summary", { text: "Not checked, because the age or sex was not given (" + waiting.length + ")" }),
        el("p", { class: "muted", text: state.result.leads_not_given_note }),
        list,
      ]));
    }
    if (otherPerson.length) {
      const list = el("ul", { class: "leadlist" });
      for (const lead of otherPerson) list.append(el("li", { text: lead.condition }));
      host.append(el("details", { class: "leadmore" }, [
        el("summary", { text: "Not checked, because the rows are for another age or sex (" + otherPerson.length + ")" }),
        list,
      ]));
    }
    if (unchecked.length) {
      const list = el("ul", { class: "leadlist" });
      for (const lead of unchecked) {
        list.append(el("li", {
          text: lead.condition + " (needs: " + lead.measurements_in_table.map(titleFor).join("; ") + ")",
        }));
      }
      host.append(el("details", { class: "leadmore" }, [
        el("summary", { text: "Not checked, because none of their measurements was taken (" + unchecked.length + ")" }),
        list,
      ]));
    }
  }

  // The program writes "+/-" in plain text; the page has the sign for it.
  function marginText(text) {
    return text.replace("+/-", "\u00b1");
  }

  function valueWithMargin(entry) {
    const value = formatValue(entry.value, entry.unit);
    return entry.margin.value === null ? value : value + " " + marginText(entry.margin.text).replace(" deg", "\u00b0");
  }

  // Which of the three reasons is left for a value set against a cut-off:
  // a system error, the method's own error, or neither.
  function readingLine(reading) {
    return el("span", { class: "reading " + reading.code, text: marginText(reading.text) + "." });
  }

  // The checks of the placement and of the slice, and how to read a value past a cut-off.
  function checksBlock(report) {
    const checks = report.placement_checks;
    const list = el("ul");
    for (const [name, word] of [["failed", "Failed"], ["doubts", "In doubt"], ["passed", "Passed"], ["not_made", "Not made"]]) {
      for (const item of checks[name]) {
        list.append(el("li", { class: name === "failed" ? "check-failed" : "", text: word + ": " + item.text + "." }));
      }
    }
    if (checks.uncertain.length) {
      list.append(el("li", { text: "In doubt: the program was not certain of " + checks.uncertain.map(pointLabel).join("; ") + "." }));
    }
    const block = el("div", { class: "block" }, [
      el("h3", { text: "System errors: checks of the placement and the slice" }),
      list,
      el("h3", { text: "How to read a value past a cut-off" }),
      el("p", { text: report.margins_note }),
    ]);
    if (report.placed_by_program.length) block.append(el("p", { text: report.take_over_note }));
    return block;
  }

  // The places that do not look like the average (unlike.py). The section shows only when the program placed points.
  function renderUnlike() {
    const built = state.result && !state.resultError ? state.result.report.unlike_average : null;
    $("unlike-section").hidden = !built;
    const host = $("unlike");
    host.textContent = "";
    if (!built) return;
    $("unlike-title").textContent = built.title;
    const tell = (place, title) => {
      const box = el("div", { class: "unlike" }, [
        el("h3", { text: title }),
        el("p", { text: place.points.map((point) => point.title).join("; ") }),
        el("p", { text: place.why + (place.seen_in ? "; " + place.seen_in : "") + "." }),
      ]);
      if (place.measurements.length) {
        box.append(el("p", { text: "Measurements that rest on it: " + place.measurements.map((one) => one.title).join("; ") + "." }));
      }
      return box;
    };
    host.append(el("p", { class: "leadnote", text: built.note }));
    built.look_first.forEach((place, index) => host.append(tell(place, (index + 1) + ". " + place.structure)));
    if (built.often.length) {
      host.append(el("details", { class: "leadmore", open: true }, [
        el("summary", { text: "Also placed without the border expected (" + built.often.length + ")" }),
        el("p", { class: "muted", text: built.often_note }),
        ...built.often.map((place) => tell(place, place.structure)),
      ]));
    }
  }

  function renderResults() {
    renderUnlike();
    renderLeads();
    const host = $("results");
    host.textContent = "";
    $("report-text").textContent = state.result ? state.result.text : "";
    if (state.resultError) {
      host.append(el("p", { class: "error", text: state.resultError }));
      return;
    }
    if (!state.result) {
      host.append(el("p", { class: "muted", text: "Nothing measured yet." }));
      return;
    }
    const report = state.result.report;
    const outside = new Set(report.outside_published_cutoff);
    if (!report.measurements.length && !report.skipped.length) {
      host.append(el("p", { class: "muted", text: "Nothing measured yet." }));
    }
    for (const entry of report.measurements) {
      const rows = report.comparisons.filter((row) => row.measurement === entry.key);
      const hasCutoff = rows.some((row) => row.outside_cutoff !== null);
      const kind = outside.has(entry.key) ? " outside" : hasCutoff ? " within" : "";
      const known = entry.margin.value !== null;
      const box = el("div", { class: "result" + kind }, [
        el("div", { class: "head" }, [
          el("span", { text: titleFor(entry.key) }),
          el("span", { class: "number", text: valueWithMargin(entry) }),
        ]),
      ]);
      if (!known) box.append(el("div", { class: "margin", text: marginText(entry.margin.text) }));
      const how = {
        landmarks: "from the placed points",
        gap: "measured on the picture along the line; " + entry.detail,
        ruler: "straight line between two points",
        ratio: entry.landmarks.map(titleFor).join(" divided by "),
        supplied: "value given in the points file",
      }[entry.method];
      box.append(el("div", { class: "how", text: how || "" }));
      if (entry.unlike_average) box.append(el("div", { class: "how look-first", text: "Look first: " + entry.unlike_average + "." }));
      box.append(el("div", { class: "how", text: "Margin: " + entry.margin.basis + "." }));
      box.append(el("div", {
        class: entry.check.status === "failed" ? "how check-failed" : "how",
        text: "System check: " + entry.check.text + ".",
      }));
      if (rows.length) {
        const list = el("ul");
        // Rows for another age or sex, or for one that was not given, are
        // counted in one line each kind and not listed one by one.
        const used = rows.filter((row) => row.applies === true || row.applies === undefined);
        const other = rows.filter((row) => row.applies === false);
        const notGiven = rows.filter((row) => row.applies === null);
        for (const row of used) {
          const item = el("li", { class: row.outside_cutoff ? "outside-row" : "", text: row.statement });
          if (row.reading) item.append(readingLine(row.reading));
          const detail = el("span", { class: "detail" });
          const parts = [];
          const reference = row.reference;
          if (row.outside_cutoff && reference.meaning) parts.push("source wording: " + reference.meaning);
          if (row.z_score !== null) {
            let text = "z-score " + (row.z_score >= 0 ? "+" : "") + row.z_score.toFixed(2) +
              " against mean " + (reference.display.mean || reference.mean) +
              ", SD " + (reference.display.sd || reference.sd);
            if (reference.population) text += " (" + reference.population + ")";
            parts.push(text);
          }
          if (reference.notes) parts.push("note: " + reference.notes);
          parts.push("evidence: " + reference.evidence);
          detail.append(parts.join("; ") + "; ");
          detail.append(el("a", { href: reference.url, target: "_blank", rel: "noopener noreferrer", text: "source" }));
          item.append(detail);
          list.append(item);
        }
        if (other.length) {
          list.append(el("li", { text: other.length + " row(s) for another age or sex were not applied." }));
        }
        if (notGiven.length) {
          list.append(el("li", {
            text: notGiven.length + " row(s) for a set age or sex were not used, because the age or sex was not given. " +
              "Fill in the age and sex above to use them.",
          }));
        }
        box.append(list);
      } else {
        box.append(el("div", { class: "how", text: "No row in the reference table." }));
      }
      host.append(box);
    }
    if (report.measurements.length) host.append(checksBlock(report));
    if (report.skipped.length) {
      const list = el("ul");
      for (const skipped of report.skipped) {
        list.append(el("li", { text: titleFor(skipped.key) + ": " + skipped.reason }));
      }
      host.append(el("div", { class: "block" }, [el("h3", { text: "Not measured" }), list]));
    }
    if (state.result.bern_lines && state.result.bern_lines.length) {
      const lines = state.result.bern_lines;
      const list = el("ul");
      for (const line of lines.slice(1)) {
        const text = line.trim();
        if (text === "Caveats:") continue;
        list.append(el("li", { text: text.replace(/^- /, "") }));
      }
      host.append(el("div", { class: "block" }, [el("h3", { text: lines[0] }), list]));
    }
    const caveats = el("ul");
    for (const caveat of report.caveats) caveats.append(el("li", { text: caveat }));
    host.append(el("div", { class: "block" }, [el("h3", { text: "Caveats" }), caveats]));
  }

  // ------------------------------------------------------- the document

  // The pixel size of a points file: a number, or [across, down] when the two differ; null when it gives none.
  function spacingOf(given) {
    const usable = (value) => typeof value === "number" && Number.isFinite(value) && value > 0;
    if (usable(given)) return given;
    if (!Array.isArray(given) || given.length !== 2 || !given.every(usable)) return null;
    return given[0] === given[1] ? given[0] : [given[0], given[1]];
  }

  function buildDocument() {
    const data = {};
    if (state.spacing !== null) data.spacing_mm = state.spacing;
    if (state.extra.inferior_direction !== undefined) data.inferior_direction = state.extra.inferior_direction;
    data.landmarks = {};
    for (const [name, point] of Object.entries(state.points)) data.landmarks[name] = [point[0], point[1]];
    const gaps = [];
    const rulers = [];
    for (const group of state.schema.groups) {
      if (group.kind === "points") continue;
      const line = state.lines[lineId(group)];
      if (!lineComplete(line)) continue;
      const entry = { measurement: group.key, from: [line.a[0], line.a[1]], to: [line.b[0], line.b[1]] };
      if (group.kind === "gap") {
        entry.polarity = state.polarity[group.key] || "dark";
        gaps.push(entry);
      } else {
        rulers.push(entry);
      }
    }
    if (gaps.length) data.gaps = gaps;
    if (rulers.length) data.rulers = rulers;
    if (state.extra.values && Object.keys(state.extra.values).length) data.values = state.extra.values;
    const findings = {};
    let any = false;
    for (const item of state.schema.findings) {
      const value = state.findings[item.key];
      findings[item.key] = value === undefined ? null : value;
      if (findings[item.key] !== null) any = true;
    }
    if (any) data.findings = findings;
    if (state.age !== null) data.age_years = state.age;
    if (state.sex) data.sex = state.sex;
    const placed = Object.keys(state.auto).filter((name) => state.points[name]);
    // A gap line the program drew is named by its measurement key.
    for (const id of Object.keys(state.auto)) {
      if (id.startsWith("gap:") && lineComplete(state.lines[id])) placed.push(id.slice(4));
    }
    if (placed.length) {
      data.placed_by_program = placed;
      if (state.placement) data.placement = placementEntry();
    }
    const cut = sliceEntry();
    if (cut) data.slice = cut;
    return data;
  }

  // How the program's points came to be placed. Points left from an earlier
  // search can have been placed with the other average: then neither is named,
  // and the program counts the worse one.
  function placementEntry() {
    const averages = new Set();
    const uncertain = [];
    // What raises "this place does not look like the average": a point that was moved is no longer in state.auto.
    const noBorder = [];
    const lower = [];
    for (const [id, how] of Object.entries(state.auto)) {
      if (id.startsWith("gap:")) continue;
      if (!state.points[id]) continue;
      averages.add(how.average || "");
      if (!how.certain) uncertain.push(id);
      if (how.noBorder) noBorder.push(id);
      if (how.lower) lower.push(id);
    }
    return Object.assign({}, state.placement, {
      average: averages.size === 1 ? Array.from(averages)[0] : "",
      uncertain: uncertain,
      no_border: noBorder,
      reaches_lower: lower,
    });
  }

  // How far the slice the picture was cut from lies from the midline of its
  // scan: from the scan that is open, else as an opened points file has it.
  function sliceEntry() {
    if (state.scan && state.scanSlice) {
      const off = offMidline();
      if (off === null) return null;
      return { off_midline_mm: Number(off.toFixed(2)), off_midline_from_mm: state.scanMidline.from };
    }
    return state.extra.slice || null;
  }

  function hasAnything() {
    return Object.keys(state.points).length > 0 ||
      Object.values(state.lines).some(lineComplete) ||
      Object.values(state.findings).some((value) => value === true || value === false) ||
      Boolean(state.extra.values && Object.keys(state.extra.values).length);
  }

  function scheduleMeasure() {
    clearTimeout(state.measureTimer);
    state.measureTimer = setTimeout(measureNow, 120);
  }

  async function measureNow() {
    if (!state.schema) return;
    const seq = ++state.measureSeq;
    if (!hasAnything()) {
      state.result = null;
      state.resultError = "";
      refreshAll();
      return;
    }
    const send = () => api("/api/measure", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ document: buildDocument(), image_id: state.videoMode ? null : state.imageId }),
    });
    try {
      if (state.uploading) await state.uploading;
      let result;
      try {
        result = await send();
      } catch (error) {
        if (error.status !== 409) throw error;
        await uploadPicture();
        result = await send();
      }
      if (seq !== state.measureSeq) return;
      state.result = result;
      state.resultError = "";
    } catch (error) {
      if (seq !== state.measureSeq) return;
      state.result = null;
      state.resultError = error.message;
    }
    refreshAll();
  }

  function refreshAll() {
    refreshPanel();
    renderResults();
    draw();
  }

  // ------------------------------------------- points placed by the program

  function pointLabel(id) {
    for (const group of state.schema.groups) {
      if (group.kind !== "points") continue;
      for (const item of group.items) {
        if (item.id === id) return item.label;
      }
    }
    return id;
  }

  function lineLabel(key) {
    for (const group of state.schema.groups) {
      if (group.kind !== "points" && group.key === key) return group.title;
    }
    return key;
  }

  // Ask the program to propose the points; region is [x0, y0, x1, y1] or null.
  async function findPoints(region) {
    if (!state.image) {
      showStatus("Open a picture first.");
      return;
    }
    if (state.videoMode) {
      showStatus(state.scan ? "Choose \"Use this slice\" first." : "Choose \"Use this frame\" first.");
      return;
    }
    if (state.finding) return;
    cancelArmed();
    state.finding = true;
    state.findNote = null;
    refreshAll();
    try {
      if (state.uploading) await state.uploading;
      if (state.imageId === null) await uploadPicture();
      // When a person has placed both ends of the corpus callosum, the
      // program works from those two points.
      const anchorNames = state.schema.finder_anchors || [];
      const byHand = anchorNames.length > 0 &&
        anchorNames.every((name) => state.points[name] && !state.auto[name]);
      const anchors = {};
      if (byHand) for (const name of anchorNames) anchors[name] = state.points[name];
      const send = () => api("/api/find", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_id: state.imageId,
          region: region || null,
          anchors: byHand ? anchors : null,
          // with the pixel size the program also checks that the head it laid down is the size of a head
          spacing_mm: state.spacing,
          // a side view cut from a NIfTI file has the top of the head up
          upright: Boolean(state.scan && state.scanSlice && typeof state.scan.stack === "function" &&
            state.scan.stack(state.scanPlane).upright),
        }),
      });
      let found;
      try {
        found = await send();
      } catch (error) {
        if (error.status !== 409) throw error;
        await uploadPicture();
        found = await send();
      }
      let agreement = "agreement with the template: " + found.match.toFixed(2) + " of 1";
      if (typeof found.edge_agreement === "number") {
        agreement += "; second check, edges stepping the same way: " + found.edge_agreement.toFixed(2) + " of 1";
      }
      // A slice to one side of the midline: said first, whatever else is said.
      let aside = "";
      const off = state.scan && state.scanSlice ? offMidline() : null;
      if (off !== null && off >= state.scanMidline.from) {
        aside = "This slice lies " + off.toFixed(1) + " mm to one side of the midline of the scan (" +
          midlineSliceNumber() + "). The measurements are defined on the midline and may be wrong here. ";
      }
      if (!found.ok) {
        state.findNote = aside + "No points were placed. " + found.reason + " (" + agreement + ")";
        return;
      }
      pushUndo();
      // A point that a person placed or moved stays where they put it.
      const names = Object.keys(found.landmarks).filter((name) => !state.points[name] || state.auto[name]);
      for (const name of names) {
        state.points[name] = [found.landmarks[name][0], found.landmarks[name][1]];
        state.auto[name] = {
          certain: !found.uncertain.includes(name),
          average: found.template,
          noBorder: found.no_border.includes(name),
          lower: found.placement.reaches_lower.includes(name),
        };
      }
      state.placement = found.placement;
      // A gap line is drawn only where its gap could be measured, and never
      // over a line a person drew.
      const drawn = [];
      for (const line of found.lines || []) {
        const id = "gap:" + line.measurement;
        if (lineComplete(state.lines[id]) && !state.auto[id]) continue;
        state.lines[id] = { a: [line.from[0], line.from[1]], b: [line.to[0], line.to[1]] };
        state.polarity[line.measurement] = "dark";
        state.auto[id] = { certain: true };
        drawn.push(line.measurement);
      }
      state.selected = null;
      let text = found.anchored.length
        ? "Working from the two ends of the corpus callosum as you placed them, the program placed " +
          names.length + " more points. Check each one against the picture and drag it where it is off. " +
          "Undo takes them away again."
        : "The program placed " + names.length + " points (" + agreement + "). Check each one " +
          "against the picture and drag it where it is off. Undo takes them away again.";
      if (found.traced && found.traced.length) {
        text += " The points at the skull base and on C2 were found on the picture itself: by following " +
          "the brainstem down it, and by their likeness to the same points on marked scans of " +
          "healthy adults. They are often off, most of all on clinical scans with thick slices and where the " +
          "anatomy is unusual.";
      }
      if (found.uncertain.length) {
        text += " It was not sure of: " + found.uncertain.map(pointLabel).join("; ") + ".";
      }
      const missing = found.not_covered.filter((name) => !state.points[name]);
      if (missing.length) {
        text += " Not proposed, place by hand: " + missing.map((name) => found.titles[name] || name).join("; ") + ".";
      }
      if (drawn.length) {
        text += " It drew the gap line for: " + drawn.map(lineLabel).join("; ") + ".";
      }
      const notDrawn = (found.lines_not_proposed || []).filter((key) => !lineComplete(state.lines["gap:" + key]));
      if (notDrawn.length) {
        text += " It could not measure a gap for: " + notDrawn.map(lineLabel).join("; ") + ". Draw that by hand.";
      }
      text += " The ruler lines are drawn by hand.";
      for (const note of found.notes) {
        if (
          note.startsWith("The picture agrees only weakly") ||
          note.startsWith("Laid on the two points you gave") ||
          note.startsWith("Skull base:") ||
          note.startsWith("The head does not stand upright") ||
          note.startsWith("The head as a whole did not match") ||
          note.startsWith("The brightness of this picture differs from the average picture's") ||
          note.startsWith("The picture matched the program's average of scans made after a contrast agent")
        ) text += " " + note;
      }
      // "Below the line" follows the head: on a head lying on its side or
      // upside down, down is not the bottom of the picture.
      if (found.inferior_direction) state.extra.inferior_direction = found.inferior_direction;
      else delete state.extra.inferior_direction;
      state.findNote = aside + text;
      scheduleMeasure();
    } catch (error) {
      state.findNote = "No points were placed. " + error.message;
    } finally {
      state.finding = false;
      refreshAll();
    }
  }

  // -------------------------------------------------------- the picture

  function grayBytes(image) {
    const data = image.canvas.getContext("2d").getImageData(0, 0, image.width, image.height).data;
    const gray = new Uint8Array(image.width * image.height);
    for (let i = 0, j = 0; i < gray.length; i += 1, j += 4) {
      gray[i] = Math.round(0.299 * data[j] + 0.587 * data[j + 1] + 0.114 * data[j + 2]);
    }
    return gray;
  }

  function uploadPicture() {
    const image = state.image;
    state.imageId = null;
    const task = (async () => {
      const answer = await api("/api/image?width=" + image.width + "&height=" + image.height, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: grayBytes(image),
      });
      if (state.image === image) state.imageId = answer.image_id;
    })();
    state.uploading = task;
    task.catch((error) => showStatus(error.message)).finally(() => {
      if (state.uploading === task) state.uploading = null;
    });
    return task;
  }

  function pictureCanvas(source, width, height) {
    const holder = document.createElement("canvas");
    holder.width = width;
    holder.height = height;
    const c = holder.getContext("2d", { willReadFrequently: true });
    c.fillStyle = "#000";
    c.fillRect(0, 0, width, height);
    if (source) c.drawImage(source, 0, 0, width, height);
    return holder;
  }

  // The brightness and contrast rule, fetched once when the page starts.
  let contrastModule = null;
  import("./contrast.js").then((module) => {
    contrastModule = module;
  }).catch(() => {});

  // A copy of a picture with the contrast controls applied, or the picture
  // itself when they are at their middle.
  function adjustedCanvas(holder) {
    if (!contrastModule || !contrastModule.isAdjusted(state.adjust)) return holder;
    const from = holder.getContext("2d", { willReadFrequently: true });
    const pixels = from.getImageData(0, 0, holder.width, holder.height);
    const out = pictureCanvas(null, holder.width, holder.height);
    const changed = new ImageData(
      contrastModule.adjustPixels(pixels.data, state.adjust.brightness, state.adjust.contrast),
      holder.width, holder.height);
    out.getContext("2d").putImageData(changed, 0, 0);
    return out;
  }

  // A picture file, a video frame or the practice picture: kept as it was
  // opened, and shown with the contrast controls applied.
  function setPlainPicture(holder, name, keepView, source) {
    state.plain = { holder: holder, name: name, source: source };
    setPicture(adjustedCanvas(holder), name, keepView, source);
  }

  // Draw the picture again after a contrast control moved.
  function showAdjusted() {
    if (state.scan) {
      showScanSlice(state.scanIndex);
    } else if (state.plain) {
      setPicture(adjustedCanvas(state.plain.holder), state.plain.name, true, state.plain.source);
    }
  }

  function resetAdjust() {
    state.adjust = { brightness: 0, contrast: 0 };
    state.adjusting = false;
  }

  // ``source`` says where the picture came from, for the names of saved
  // files: { file: the name of the file, detail: which part of it }.
  function setPicture(holder, name, keepView, source) {
    state.image = {
      canvas: holder,
      width: holder.width,
      height: holder.height,
      name: name,
      source: source || { file: name, detail: "" },
    };
    $("picture-info").textContent = name + ", " + holder.width + " x " + holder.height + " pixels.";
    if (!keepView) {
      fit();
      state.findNote = null; // what was said about another picture
    }
    // While a contrast control is being dragged the picture is only drawn;
    // it goes to the program for the gap lines when the control is let go.
    if (!state.videoMode && !state.adjusting) {
      uploadPicture();
      scheduleMeasure();
    }
    refreshAll();
  }

  function openPictureFile(file) {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      URL.revokeObjectURL(url);
      leaveVideo(true);
      resetAdjust();
      $("practice-guide").hidden = true;
      setPlainPicture(pictureCanvas(image, image.naturalWidth, image.naturalHeight), file.name);
    };
    image.onerror = () => {
      URL.revokeObjectURL(url);
      showStatus("This file could not be opened as a picture.");
    };
    image.src = url;
  }

  async function openPractice() {
    try {
      const practice = await api("/api/practice");
      const bytes = atob(practice.pixels);
      const holder = pictureCanvas(null, practice.width, practice.height);
      const c = holder.getContext("2d");
      const pixels = c.createImageData(practice.width, practice.height);
      for (let i = 0, j = 0; i < bytes.length; i += 1, j += 4) {
        const value = bytes.charCodeAt(i);
        pixels.data[j] = value;
        pixels.data[j + 1] = value;
        pixels.data[j + 2] = value;
        pixels.data[j + 3] = 255;
      }
      c.putImageData(pixels, 0, 0);
      leaveVideo(true);
      resetAdjust();
      const guide = $("practice-guide");
      guide.textContent = "";
      for (const line of practice.guide) guide.append(el("li", { text: line }));
      guide.hidden = false;
      setPlainPicture(holder, "Practice picture", false, { file: "practice-picture", detail: "" });
    } catch (error) {
      showStatus(error.message);
    }
  }

  // ---------------------------------------------------------- the video

  function leaveVideo(forget) {
    state.videoMode = false;
    if (forget) {
      state.scanSeq += 1;
      if (state.scan) state.scan.close();
      state.scan = null;
      state.scanSlice = null;
      state.videoName = "";
      if (video.src) {
        URL.revokeObjectURL(video.src);
        video.removeAttribute("src");
        video.load();
      }
    }
  }

  function showVideoFrame() {
    if (!video.videoWidth) return;
    const first = !state.image || state.image.width !== video.videoWidth || state.image.height !== video.videoHeight;
    const holder = pictureCanvas(video, video.videoWidth, video.videoHeight);
    const seconds = video.currentTime.toFixed(3);
    $("video-time").textContent = seconds + " s of " + video.duration.toFixed(3) + " s";
    $("video-slider").max = String(video.duration);
    $("video-slider").value = String(video.currentTime);
    setPlainPicture(holder, state.videoName + " at " + seconds + " s", !first, {
      file: state.videoName,
      detail: "at-" + seconds + "s",
    });
  }

  function openVideoFile(file) {
    leaveVideo(true);
    resetAdjust();
    state.videoName = file.name;
    state.videoMode = true;
    $("practice-guide").hidden = true;
    video.src = URL.createObjectURL(file);
    video.load();
    refreshPanel();
  }

  function seekVideo(seconds) {
    if (!Number.isFinite(video.duration) || !video.duration) return;
    video.currentTime = Math.min(Math.max(seconds, 0), Math.max(video.duration - 0.001, 0));
  }

  // ----------------------------------------------------- the scan files

  // The reader for DICOM and NIfTI files is a separate set of files, fetched
  // from this program the first time scan files are opened.
  let scanReader = null;

  function loadScanReader() {
    if (!scanReader) {
      scanReader = import("./viewer/scan.js").catch((error) => {
        scanReader = null;
        throw error;
      });
    }
    return scanReader;
  }

  function grayCanvas(slice) {
    const holder = pictureCanvas(null, slice.width, slice.height);
    const c = holder.getContext("2d");
    const pixels = c.createImageData(slice.width, slice.height);
    for (let i = 0, j = 0; i < slice.gray.length; i += 1, j += 4) {
      const value = slice.gray[i];
      pixels.data[j] = value;
      pixels.data[j + 1] = value;
      pixels.data[j + 2] = value;
      pixels.data[j + 3] = 255;
    }
    c.putImageData(pixels, 0, 0);
    return holder;
  }

  function scanSliceName() {
    const scan = state.scan;
    const plane = state.scanPlane ? state.scanPlane + " " : "";
    return scan.name + ", " + plane + "slice " + (state.scanIndex + 1) + " of " + scan.count(state.scanPlane);
  }

  // The midline of the scan on show, when the program has found it for this view.
  function midlineKnown() {
    const found = state.scanMidline;
    return Boolean(found && found.scan === state.scan && found.plane === state.scanPlane);
  }

  // How far the slice on show lies from the midline, in millimetres; null when the midline is not known.
  function offMidline() {
    if (!midlineKnown()) return null;
    return Math.abs(state.scanIndex - state.scanMidline.position) * state.scanMidline.gap;
  }

  function midlineSliceNumber() {
    const position = state.scanMidline.position;
    return Number.isInteger(position)
      ? "slice " + (position + 1)
      : "between slices " + (Math.floor(position) + 1) + " and " + (Math.floor(position) + 2);
  }

  function midlineText() {
    const off = offMidline();
    if (off === null) return "";
    if (off < state.scanMidline.from) return " (the midline)";
    return " (" + off.toFixed(1) + " mm to one side of the midline)";
  }

  // The midline slice of a scan. The page takes the same few samples from
  // every slice; the program pairs the slices off, left against right, and
  // says where they mirror best. Only for slices that are side views.
  async function lookForMidline() {
    const scan = state.scan;
    const plane = state.scanPlane;
    const token = ++state.midlineSeq;
    state.scanMidline = null;
    if (!scan || typeof scan.stack !== "function") return;
    const stack = scan.stack(plane);
    const count = scan.count(plane);
    if (stack.sideView !== true || !(stack.gap > 0) || count < 8) return;
    const current = () => token === state.midlineSeq && state.scan === scan && state.scanPlane === plane;
    const started = state.scanIndex;
    showStatus("Looking for the midline slice of the scan...");
    try {
      let samples = null;
      let places = null;
      let width = 0;
      let height = 0;
      for (let index = 0; index < count; index += 1) {
        const slice = await scan.slice(index, plane, null);
        if (!current()) return;
        if (index === 0) {
          width = slice.width;
          height = slice.height;
          // one sample about every 5 mm, or 40 across when the file gives no pixel size
          const step = Math.max(1, Math.round(slice.spacing ? 5 / slice.spacing : width / 40));
          places = [];
          for (let y = Math.floor(step / 2); y < height; y += step) {
            for (let x = Math.floor(step / 2); x < width; x += step) places.push(y * width + x);
          }
          samples = new Uint8Array(count * places.length);
        } else if (slice.width !== width || slice.height !== height) {
          showStatus("");
          return; // slices of different sizes cannot be paired off
        }
        const base = index * places.length;
        for (let k = 0; k < places.length; k += 1) samples[base + k] = slice.gray[places[k]];
      }
      const answer = await api("/api/midline?slices=" + count + "&gap=" + stack.gap, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: samples,
      });
      if (!current()) return;
      state.scanMidline = {
        scan,
        plane,
        position: answer.position,
        gap: stack.gap,
        from: answer.off_midline_from_mm,
        symmetry: answer.symmetry,
        note: answer.note,
      };
      const told = "The midline of this scan is " + midlineSliceNumber() +
        ": the left and right halves of the head mirror each other best there." +
        (answer.note ? " " + answer.note : "");
      // Go there, unless the user has already moved to another slice or taken one.
      if (state.videoMode && state.scanIndex === started) await showScanSlice(Math.round(answer.position));
      else await refreshMidline();
      if (current()) showStatus(told);
    } catch (error) {
      if (current()) showStatus("The midline slice could not be looked for: " + error.message);
    }
  }

  function refreshMidline() {
    if (!state.scan) return;
    const count = state.scan.count(state.scanPlane);
    $("scan-position").textContent = "slice " + (state.scanIndex + 1) + " of " + count + midlineText();
    $("midline-slice").hidden = !midlineKnown();
    // Whether the slice in use is the midline is part of the report.
    if (!state.videoMode) scheduleMeasure();
  }

  async function showScanSlice(index) {
    const scan = state.scan;
    if (!scan) return;
    const count = scan.count(state.scanPlane);
    state.scanIndex = Math.min(Math.max(Math.round(index), 0), count - 1);
    const seq = ++state.scanSeq;
    const slider = $("scan-slider");
    slider.max = String(count - 1);
    slider.value = String(state.scanIndex);
    $("scan-position").textContent = "slice " + (state.scanIndex + 1) + " of " + count + midlineText();
    $("midline-slice").hidden = !midlineKnown();
    try {
      const slice = await scan.slice(state.scanIndex, state.scanPlane, state.adjust);
      if (seq !== state.scanSeq || state.scan !== scan) return;
      const first = !state.image || state.image.width !== slice.width || state.image.height !== slice.height;
      state.scanSlice = slice;
      state.plain = null;
      setPicture(grayCanvas(slice), scanSliceName(), !first, {
        file: scan.name,
        detail: (state.scanPlane ? state.scanPlane + "-" : "") + "slice-" + (state.scanIndex + 1),
      });
    } catch (error) {
      if (seq !== state.scanSeq) return;
      // The picture on show is of another slice or another file: take it
      // away, so that it cannot be measured as if it were this one.
      state.scanSlice = null;
      state.image = null;
      state.imageId = null;
      $("picture-info").textContent = scanSliceName() + ": could not be read.";
      draw();
      refreshPanel();
      showStatus("This slice could not be read: " + error.message);
    }
  }

  async function openScanFiles(files) {
    showStatus("Reading the scan files...");
    try {
      const reader = await loadScanReader();
      const scan = await reader.openFiles(files);
      leaveVideo(true);
      $("practice-guide").hidden = true;
      state.scan = scan;
      state.scanFresh = true;
      resetAdjust();
      state.videoMode = true;
      state.scanPlane = scan.plane;
      const select = $("scan-plane");
      select.textContent = "";
      for (const plane of scan.planes) select.append(el("option", { value: plane, text: plane }));
      select.value = scan.plane;
      $("scan-plane-box").hidden = scan.planes.length < 2;
      showStatus("");
      refreshPanel();
      await showScanSlice(scan.middle(state.scanPlane));
      lookForMidline();
    } catch (error) {
      showStatus("The scan files could not be opened: " + (error && error.message ? error.message : String(error)));
    }
  }

  function useScanSlice() {
    const slice = state.scanSlice;
    if (!state.image || !slice) return;
    state.videoMode = false;
    let message = "No pixel size was found in the file. Type it, or use a calibration line.";
    if (slice.spacing !== null) {
      if (slice.spacing !== state.spacing) pushUndo();
      state.spacing = slice.spacing;
      $("calibration-mm").value = "";
      message = "Pixel size taken from the file: " + slice.spacing + " mm.";
    } else if (state.scanFresh && state.spacing !== null) {
      // A pixel size left from an earlier picture does not belong to this one.
      pushUndo();
      state.spacing = null;
      $("calibration-mm").value = "";
      message = "No pixel size was found in the file, so the one left from the earlier picture was cleared. " +
        "Type it, or use a calibration line.";
    }
    state.scanFresh = false;
    showStatus([message].concat(slice.notes).join(" "));
    uploadPicture();
    scheduleMeasure();
    refreshAll();
  }

  // Some recordings (those made by a web browser, for one) do not state their
  // length. Seeking far past the end makes the browser work it out.
  let findingLength = false;
  video.addEventListener("loadeddata", () => {
    if (Number.isFinite(video.duration)) {
      showVideoFrame();
    } else {
      findingLength = true;
      video.currentTime = 1e9;
    }
  });
  video.addEventListener("durationchange", () => {
    if (findingLength && Number.isFinite(video.duration)) {
      findingLength = false;
      video.currentTime = 0;
    }
  });
  video.addEventListener("seeked", () => {
    if (state.videoMode && !findingLength && Number.isFinite(video.duration)) showVideoFrame();
  });
  video.addEventListener("error", () => {
    if (!state.videoName) return;
    leaveVideo(true);
    showStatus("This web browser could not play that video file.");
    refreshPanel();
  });

  // ---------------------------------------------------------- changes

  function snapshot() {
    return JSON.stringify({
      points: state.points,
      auto: state.auto,
      placement: state.placement,
      lines: state.lines,
      polarity: state.polarity,
      findings: state.findings,
      spacing: state.spacing,
      age: state.age,
      sex: state.sex,
      extra: state.extra,
      calibrationMm: $("calibration-mm").value,
    });
  }

  function pushUndo() {
    state.undo.push(snapshot());
    if (state.undo.length > 200) state.undo.shift();
  }

  function undo() {
    const saved = state.undo.pop();
    if (!saved) return;
    const data = JSON.parse(saved);
    state.points = data.points;
    state.auto = data.auto || {};
    state.placement = data.placement || null;
    // What the last search said no longer holds once its points are gone.
    if (!Object.keys(state.auto).length) state.findNote = null;
    state.lines = data.lines;
    state.polarity = data.polarity;
    state.findings = data.findings;
    state.spacing = data.spacing;
    state.age = data.age === undefined ? null : data.age;
    state.sex = data.sex || "";
    state.extra = data.extra;
    $("calibration-mm").value = data.calibrationMm;
    state.armed = null;
    state.selected = null;
    scheduleMeasure();
    refreshAll();
  }

  function applyCalibration() {
    const line = state.lines.calibration;
    const millimetres = Number($("calibration-mm").value);
    if (!lineComplete(line) || !(millimetres > 0)) return;
    const pixels = Math.hypot(line.b[0] - line.a[0], line.b[1] - line.a[1]);
    if (!(pixels > 0)) return;
    state.spacing = Number((millimetres / pixels).toPrecision(6));
  }

  function arm(target) {
    if (!state.image) {
      showStatus("Open a picture first.");
      return;
    }
    if (state.videoMode) {
      showStatus(state.scan ? "Choose \"Use this slice\" first." : "Choose \"Use this frame\" first.");
      return;
    }
    const same = state.armed && state.armed.type === target.type && state.armed.id === target.id;
    cancelArmed();
    state.armed = same ? null : target;
    refreshAll();
  }

  function cancelArmed() {
    const armed = state.armed;
    if (armed && armed.type === "line" && armed.end === "b") {
      // The line was started but not finished: put back what was there before.
      undo();
    }
    state.armed = null;
  }

  function nextUnplaced(pointId) {
    for (const group of state.schema.groups) {
      if (group.kind !== "points" || !group.items.some((item) => item.id === pointId)) continue;
      const open = group.items.filter((item) => !item.fallback && !state.points[item.id]);
      if (open.length) return { type: "point", id: open[0].id };
      const optional = group.items.filter((item) => item.fallback && !slotPoint(item));
      if (optional.length) return { type: "point", id: optional[0].id };
      return null;
    }
    return null;
  }

  function placeArmed(point) {
    const armed = state.armed;
    const at = clampToPicture(point);
    if (armed.type === "point") {
      pushUndo();
      state.points[armed.id] = at;
      delete state.auto[armed.id];
      state.selected = { type: "point", id: armed.id };
      state.armed = nextUnplaced(armed.id);
    } else if (armed.end === "a") {
      pushUndo();
      state.lines[armed.id] = { a: at, b: null };
      delete state.auto[armed.id];
      state.armed = { type: "line", id: armed.id, end: "b" };
    } else if (armed.id === FIND_BOX) {
      // The second corner of the box round the head: look inside it.
      const first = state.lines[FIND_BOX].a;
      delete state.lines[FIND_BOX];
      state.armed = null;
      state.undo.pop();
      refreshAll();
      findPoints([first[0], first[1], at[0], at[1]]);
      return;
    } else {
      state.lines[armed.id].b = at;
      state.selected = { type: "line", id: armed.id, end: "b" };
      state.armed = null;
      if (armed.id === "calibration") applyCalibration();
    }
    scheduleMeasure();
    refreshAll();
  }

  function positionOf(hit) {
    if (hit.type === "point") return state.points[hit.id];
    return state.lines[hit.id][hit.end];
  }

  function moveTo(hit, point) {
    const at = clampToPicture(point);
    if (hit.type === "point") {
      state.points[hit.id] = at;
      delete state.auto[hit.id];
    } else {
      state.lines[hit.id][hit.end] = at;
      delete state.auto[hit.id];
    }
    if (hit.type === "line" && hit.id === "calibration") applyCalibration();
  }

  function removeHit(hit) {
    pushUndo();
    if (hit.type === "point") {
      delete state.points[hit.id];
      delete state.auto[hit.id];
    } else {
      delete state.lines[hit.id];
      delete state.auto[hit.id];
    }
    state.selected = null;
    scheduleMeasure();
    refreshAll();
  }

  function hitTest(x, y) {
    let best = null;
    let bestDistance = HIT_RADIUS;
    const consider = (hit, point) => {
      if (!point) return;
      const at = toScreen(point);
      const distance = Math.hypot(at[0] - x, at[1] - y);
      if (distance <= bestDistance) {
        best = hit;
        bestDistance = distance;
      }
    };
    for (const [id, point] of Object.entries(state.points)) consider({ type: "point", id: id }, point);
    for (const [id, line] of Object.entries(state.lines)) {
      consider({ type: "line", id: id, end: "a" }, line.a);
      consider({ type: "line", id: id, end: "b" }, line.b);
    }
    return best;
  }

  // ----------------------------------------------------------- pointer

  function eventPosition(event) {
    const box = canvas.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  }

  canvas.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || !state.image) return;
    canvas.focus();
    const at = eventPosition(event);
    if (state.videoMode) return;
    if (state.armed) {
      placeArmed(toPicture(at.x, at.y));
      return;
    }
    const hit = hitTest(at.x, at.y);
    canvas.setPointerCapture(event.pointerId);
    if (hit) {
      state.selected = hit;
      state.drag = { kind: "handle", hit: hit, before: snapshot(), moved: false };
    } else {
      state.selected = null;
      state.drag = { kind: "pan", x: at.x, y: at.y, ox: state.view.ox, oy: state.view.oy };
      canvas.classList.add("panning");
    }
    draw();
  });

  canvas.addEventListener("pointermove", (event) => {
    const at = eventPosition(event);
    state.pointer = at;
    if (!state.image) return;
    const drag = state.drag;
    if (drag && drag.kind === "handle") {
      if (!drag.moved) {
        drag.moved = true;
        state.undo.push(drag.before);
      }
      moveTo(drag.hit, toPicture(at.x, at.y));
      scheduleMeasure();
      refreshPanel();
      draw();
    } else if (drag && drag.kind === "pan") {
      state.view.ox = drag.ox + (at.x - drag.x);
      state.view.oy = drag.oy + (at.y - drag.y);
      draw();
    } else {
      const hover = state.armed || state.videoMode ? null : hitTest(at.x, at.y);
      const changed = JSON.stringify(hover) !== JSON.stringify(state.hover);
      state.hover = hover;
      canvas.classList.toggle("over", Boolean(hover));
      if (changed || (state.armed && state.armed.type === "line" && state.armed.end === "b")) draw();
    }
  });

  function endDrag(event) {
    if (state.drag) {
      state.drag = null;
      canvas.classList.remove("panning");
      if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
      refreshAll();
    }
  }
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);
  canvas.addEventListener("pointerleave", () => {
    state.pointer = null;
    if (state.hover) {
      state.hover = null;
      draw();
    }
  });

  canvas.addEventListener("wheel", (event) => {
    if (!state.image) return;
    event.preventDefault();
    const at = eventPosition(event);
    zoomAt(at.x, at.y, event.deltaY < 0 ? 1.2 : 1 / 1.2);
  }, { passive: false });

  document.addEventListener("keydown", (event) => {
    const tag = (event.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "select" || tag === "textarea") return;
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
      event.preventDefault();
      undo();
      return;
    }
    if (event.key === "Escape") {
      if (state.armed) {
        cancelArmed();
        refreshAll();
      }
      return;
    }
    const hit = state.selected;
    if (!hit || state.videoMode || !positionOf(hit)) return;
    if (event.key === "Delete" || event.key === "Backspace") {
      event.preventDefault();
      removeHit(hit);
      return;
    }
    const moves = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (moves[event.key]) {
      event.preventDefault();
      const size = event.shiftKey ? 0.1 : 1;
      const now = positionOf(hit);
      pushUndo();
      moveTo(hit, [now[0] + moves[event.key][0] * size, now[1] + moves[event.key][1] * size]);
      scheduleMeasure();
      refreshAll();
    }
  });

  // ------------------------------------------------------------ files

  function saveMarkedPicture() {
    if (!state.image) {
      showStatus("Open a picture first.");
      return;
    }
    const scale = Math.min(4, Math.max(1, Math.round(1600 / state.image.width)));
    const holder = document.createElement("canvas");
    holder.width = state.image.width * scale;
    holder.height = state.image.height * scale;
    const saved = { selected: state.selected, hover: state.hover };
    state.selected = null;
    state.hover = null;
    drawScene(holder.getContext("2d"), { scale: scale, ox: 0, oy: 0 });
    state.selected = saved.selected;
    state.hover = saved.hover;
    holder.toBlob((blob) => {
      if (blob) saveAs("marked", "png", blob);
      else showStatus("The marked picture could not be made.");
    }, "image/png");
  }

  function openPointsFile(file) {
    file.text().then((text) => {
      const data = JSON.parse(text);
      if (typeof data !== "object" || data === null || Array.isArray(data)) {
        throw new Error("The file does not hold a points document.");
      }
      const isPoint = (value) => Array.isArray(value) && value.length === 2 && value.every(Number.isFinite);
      const points = {};
      for (const [name, value] of Object.entries(data.landmarks || {})) {
        if (!isPoint(value)) throw new Error("The point " + name + " is not a pair of numbers.");
        points[name] = [value[0], value[1]];
      }
      const end = (value) => (typeof value === "string" ? points[value] : isPoint(value) ? [value[0], value[1]] : null);
      const lines = {};
      const polarity = {};
      const kept = { gap: [], ruler: [] };
      for (const [kind, list] of [["gap", data.gaps || []], ["ruler", data.rulers || []]]) {
        for (const entry of list) {
          const known = state.schema.groups.some((group) => group.kind === kind && group.key === entry.measurement);
          const a = end(entry.from);
          const b = end(entry.to);
          if (!known || !a || !b) {
            kept[kind].push(entry.measurement);
            continue;
          }
          lines[kind + ":" + entry.measurement] = { a: a, b: b };
          if (kind === "gap") polarity[entry.measurement] = entry.polarity === "bright" ? "bright" : "dark";
        }
      }
      pushUndo();
      state.points = points;
      state.auto = {};
      const placement = data.placement && typeof data.placement === "object" ? data.placement : null;
      const unsure = placement && Array.isArray(placement.uncertain) ? placement.uncertain : [];
      // A points file of an earlier version has the wider mark only.
      const noBorder = placement && Array.isArray(placement.no_border) ? placement.no_border : unsure;
      const lower = placement && Array.isArray(placement.reaches_lower) ? placement.reaches_lower : [];
      state.placement = placement;
      for (const name of Array.isArray(data.placed_by_program) ? data.placed_by_program : []) {
        if (points[name]) {
          state.auto[name] = {
            certain: !unsure.includes(name),
            average: (placement && placement.average) || "",
            noBorder: noBorder.includes(name),
            lower: lower.includes(name),
          };
        } else if (lines["gap:" + name]) state.auto["gap:" + name] = { certain: true };
      }
      state.findNote = null;
      state.lines = lines;
      state.polarity = polarity;
      state.findings = {};
      for (const item of state.schema.findings) {
        const value = (data.findings || {})[item.key];
        if (value === true || value === false) state.findings[item.key] = value;
      }
      state.extra = {};
      if (data.values && typeof data.values === "object") state.extra.values = data.values;
      if (data.inferior_direction !== undefined) state.extra.inferior_direction = data.inferior_direction;
      if (data.slice && typeof data.slice === "object") state.extra.slice = data.slice;
      state.spacing = spacingOf(data.spacing_mm);
      state.age = typeof data.age_years === "number" && data.age_years >= 0 && data.age_years <= 130 ? data.age_years : null;
      state.sex = data.sex === "female" || data.sex === "male" ? data.sex : "";
      $("calibration-mm").value = "";
      state.armed = null;
      state.selected = null;
      const left = kept.gap.concat(kept.ruler);
      showStatus(left.length ? "Lines this screen cannot show were left out: " + left.join(", ") : "");
      scheduleMeasure();
      refreshAll();
    }).catch((error) => showStatus("The points file could not be opened: " + error.message));
  }

  // ---------------------------------------------------------- controls

  const actions = {
    "open-picture": () => $("file-picture").click(),
    "open-video": () => $("file-video").click(),
    "open-points": () => $("file-points").click(),
    "practice": openPractice,
    "zoom-in": () => setScale(state.view.scale * 1.25),
    "zoom-out": () => setScale(state.view.scale / 1.25),
    "fit": fit,
    "actual": () => setScale(1),
    "undo": undo,
    "calibrate": () => arm({ type: "line", id: "calibration", end: "a" }),
    "find-points": () => findPoints(null),
    "find-in-box": () => arm({ type: "line", id: FIND_BOX, end: "a" }),
    "frame-back": () => seekVideo(video.currentTime - FRAME_STEP),
    "frame-forward": () => seekVideo(video.currentTime + FRAME_STEP),
    "use-frame": () => {
      if (!state.image) return;
      state.videoMode = false;
      uploadPicture();
      scheduleMeasure();
      refreshAll();
    },
    "pick-frame": () => {
      cancelArmed();
      state.videoMode = true;
      showVideoFrame();
      refreshAll();
    },
    "open-scan": () => $("file-scan").click(),
    "slice-back": () => showScanSlice(state.scanIndex - 1),
    "slice-forward": () => showScanSlice(state.scanIndex + 1),
    "use-slice": useScanSlice,
    "midline-slice": () => {
      if (midlineKnown()) showScanSlice(Math.round(state.scanMidline.position));
    },
    "pick-slice": () => {
      if (!state.scan) return;
      cancelArmed();
      state.videoMode = true;
      refreshAll();
      showScanSlice(state.scanIndex);
    },
    "reset-contrast": () => {
      if (!state.image) return;
      resetAdjust();
      showAdjusted();
    },
    "clear-all": () => {
      if (!Object.keys(state.points).length && !Object.keys(state.lines).length) return;
      pushUndo();
      state.points = {};
      state.auto = {};
      state.lines = {};
      state.armed = null;
      state.selected = null;
      scheduleMeasure();
      refreshAll();
      showStatus("All points and lines were removed. Undo brings them back.");
    },
    "save-points": () => {
      let picture = state.image
        ? " Picture: " + state.image.name + ", " + state.image.width + " x " + state.image.height + " pixels."
        : "";
      if (state.image && (state.adjust.brightness || state.adjust.contrast)) {
        picture += " Shown with brightness " + state.adjust.brightness + " and contrast " + state.adjust.contrast +
          " on the screen's controls (each runs from -100 to 100).";
      }
      const data = Object.assign(
        {
          comment:
            "Made with the isophoricbrain measuring screen. Coordinates are [x, y] in pixels of the picture." + picture,
        },
        buildDocument()
      );
      saveAs("points", "json", new Blob([JSON.stringify(data, null, 2) + "\n"], { type: "application/json" }));
    },
    "save-report": () => {
      if (!state.result) {
        showStatus("There is nothing to report yet.");
        return;
      }
      saveAs("report", "txt", new Blob([state.result.text + "\n"], { type: "text/plain" }));
    },
    "save-marked": saveMarkedPicture,
  };

  document.addEventListener("click", (event) => {
    const target = event.target.closest("button");
    if (!target) return;
    const action = target.getAttribute("data-action");
    if (action && actions[action]) {
      actions[action]();
    } else if (target.hasAttribute("data-point")) {
      arm({ type: "point", id: target.getAttribute("data-point") });
    } else if (target.hasAttribute("data-line")) {
      arm({ type: "line", id: target.getAttribute("data-line"), end: "a" });
    } else if (target.hasAttribute("data-remove-point")) {
      const id = target.getAttribute("data-remove-point");
      if (state.points[id]) removeHit({ type: "point", id: id });
    } else if (target.hasAttribute("data-remove-line")) {
      const id = target.getAttribute("data-remove-line");
      if (state.armed && state.armed.id === id) cancelArmed();
      if (state.lines[id]) removeHit({ type: "line", id: id, end: "a" });
      else refreshAll();
    }
  });

  document.addEventListener("change", (event) => {
    const target = event.target;
    if (target.type === "file" && target.files) noteOpened(Array.from(target.files));
    if (target.id === "file-picture" && target.files[0]) {
      openPictureFile(target.files[0]);
      target.value = "";
    } else if (target.id === "file-video" && target.files[0]) {
      openVideoFile(target.files[0]);
      target.value = "";
    } else if (target.id === "file-points" && target.files[0]) {
      openPointsFile(target.files[0]);
      target.value = "";
    } else if (target.id === "file-scan" && target.files[0]) {
      openScanFiles(Array.from(target.files));
      target.value = "";
    } else if (target.id === "scan-plane") {
      if (!state.scan) return;
      state.scanPlane = target.value;
      showScanSlice(state.scan.middle(state.scanPlane)).then(lookForMidline);
    } else if (target.id === "sex") {
      pushUndo();
      state.sex = target.value;
      scheduleMeasure();
    } else if (target.id === "show-names") {
      state.showNames = target.checked;
      draw();
    } else if (target.hasAttribute("data-finding")) {
      pushUndo();
      const value = target.value;
      state.findings[target.getAttribute("data-finding")] = value === "yes" ? true : value === "no" ? false : null;
      scheduleMeasure();
    } else if (target.hasAttribute("data-polarity")) {
      pushUndo();
      state.polarity[target.getAttribute("data-polarity")] = target.value;
      scheduleMeasure();
    }
  });

  $("spacing").addEventListener("input", (event) => {
    const value = Number(event.target.value);
    const next = event.target.value !== "" && value > 0 && Number.isFinite(value) ? value : null;
    if (next === state.spacing) return;
    pushUndo();
    state.spacing = next;
    scheduleMeasure();
    refreshPanel();
  });

  $("calibration-mm").addEventListener("input", () => {
    const before = state.spacing;
    applyCalibration();
    if (state.spacing !== before) scheduleMeasure();
    refreshPanel();
  });

  $("age").addEventListener("input", (event) => {
    const value = Number(event.target.value);
    const next = event.target.value !== "" && Number.isFinite(value) && value >= 0 && value <= 130 ? value : null;
    if (next === state.age) return;
    pushUndo();
    state.age = next;
    scheduleMeasure();
  });

  $("video-slider").addEventListener("input", (event) => seekVideo(Number(event.target.value)));
  $("scan-slider").addEventListener("input", (event) => showScanSlice(Number(event.target.value)));

  // The contrast controls. Dragging redraws the picture; letting go sends it
  // to the program so the gap lines are measured again.
  for (const [id, key] of [["brightness", "brightness"], ["contrast-level", "contrast"]]) {
    $(id).addEventListener("input", (event) => {
      if (!state.image) return;
      const value = Number(event.target.value);
      state.adjust = Object.assign({}, state.adjust, { [key]: Number.isFinite(value) ? value : 0 });
      state.adjusting = true;
      showAdjusted();
    });
    $(id).addEventListener("change", () => {
      if (!state.image) return;
      state.adjusting = false;
      showAdjusted();
    });
  }

  new ResizeObserver(resizeCanvas).observe($("stage"));

  // --------------------------------------------------------------- start

  api("/api/schema").then((schema) => {
    state.schema = schema;
    $("notice").textContent = schema.notice + " The picture stays on this computer.";
    document.title = "IsophoricBrain measuring screen " + schema.version;
    buildGroups();
    refreshAll();
  }).catch((error) => {
    $("notice").textContent = "The screen could not reach the program: " + error.message;
  });
})();
