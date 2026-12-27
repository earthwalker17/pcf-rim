// SPDX-License-Identifier: MIT
"use strict";

// The tool only changes the inspection view. Drawings are requested explicitly
// and reuse the parsed buffers, including when the device has no WebGL context.
(() => {
  const $ = id => document.getElementById("section-" + id);
  const axes = [...document.querySelectorAll("button[data-axis]")];
  const pressed = (node, yes) => node.setAttribute("aria-pressed", String(yes));
  const within = (x, low, high) => Math.min(high, Math.max(low, x));
  const axisName = i => "XYZ"[i];

  function create({viewer, t, select, redraw, resize, format}) {
    const controls = $("controls"), range = $("range"), coordinate = $("level");
    const dialog = $("dialog"), choices = $("parts"), message = $("status");
    let axis = 0, side = -1, level = null, low, high, midpoint;
    let lines = null, chosen = null;
    const urls = new Map();

    function active() {
      return !controls.hidden;
    }
    function attachFile(key, value, type) {
      const url = URL.createObjectURL(new Blob([value], {type}));
      $(key).href = url;
      $(key).download = "section-" + axisName(axis) + "-" + level + "." + key;
      if (urls.has(key)) URL.revokeObjectURL(urls.get(key));
      urls.set(key, url);
      return url;
    }
    function clearDrawing() {
      lines = null;
      for (const [key,url] of urls) {
        $(key).removeAttribute("href");
        URL.revokeObjectURL(url);
      }
      urls.clear();
      $("print").removeAttribute("src");
      choices.replaceChildren();
      $("paper").classList.remove("enlarged");
      pressed($("zoom"), false);
    }
    function close() {
      if (dialog.open) dialog.close();
      clearDrawing();
    }
    function failed() {
      close();
      message.textContent = t("Unable to draw the section. Try isolating a smaller branch.");
    }
    function print() {
      const svg = globalThis.PCFSection.svg(lines, choices.value);
      $("print").src = attachFile("svg", svg, "image/svg+xml");
    }
    function preview() {
      if (!active() || low > high) return;
      message.textContent = "";
      try {
        lines = viewer.sectionData();
        if (!lines?.segments) {
          clearDrawing();
          message.textContent = t("No lines at this level. Move the plane or show more parts.");
          return;
        }
        for (const {id} of lines.parts) {
          const item = document.createElement("option");
          item.value = item.textContent = id;
          if (id === chosen) item.selected = true;
          choices.append(item);
        }
        $("summary").textContent = axisName(axis) + " = " + level + " m  ·  " +
          format(lines.parts.length) + " " + t("parts") + "  ·  " +
          format(lines.segments) + " " + t("segments");
        attachFile("json", JSON.stringify(lines) + "\n", "application/json");
        print();
        dialog.showModal();
      } catch {
        failed();
      }
    }
    choices.onchange = () => {
      try { print(); }
      catch { failed(); }
    };
    $("zoom").onclick = () => {
      const paper = $("paper");
      const enlarged = paper.classList.toggle("enlarged");
      pressed($("zoom"), enlarged);
      if (enlarged) {
        paper.scrollLeft = (paper.scrollWidth - paper.clientWidth)/2;
        paper.scrollTop = (paper.scrollHeight - paper.clientHeight)/2;
      }
    };
    $("draw").onclick = preview;
    $("pick").onclick = () => {
      const id = choices.value;
      close();
      if (id) select(id);
    };
    dialog.oncancel = event => {
      event.preventDefault();
      close();
    };
    $("close").onclick = close;
    window.addEventListener("pagehide", close);

    function showLevel() {
      const symbol = axisName(axis) + (side < 0 ? " ≤" : " ≥");
      $("symbol").textContent = symbol;
      coordinate.value = String(level);
      range.value = high === low ? 500 : Math.round(1000*(level-low)/(high-low));
      range.setAttribute("aria-valuetext", symbol + " " + level + " m");
      message.textContent = "";
    }
    function sliderValue(value) {
      // Retain the exact bounds at both slider stops. Interior slider values
      // use ten significant digits. Never round an exact mesh midpoint or
      // a typed coordinate, as a thin leaf can lie between rounded levels.
      const center = Number(value.toPrecision(10));
      return value === low || value === high ? value : within(center, low, high);
    }
    function cut() {
      return {axis, level, side};
    }
    function update(value) {
      level = value;
      showLevel();
      viewer.show({section:cut()});
    }
    function refresh(rows, selected, only, hidden) {
      // History navigation can change the visible selection in this module
      // while the drawing is open. Retire its download URLs immediately.
      if (dialog.open) close();
      if (!active()) return null;
      chosen = selected;
      low = Infinity;
      high = -Infinity;
      let target = null;
      for (const {id, bounds} of rows) {
        if (hidden.has(id) || (only && id !== selected)) continue;
        const a = bounds[0][axis], b = bounds[1][axis];
        low = Math.min(low, a);
        high = Math.max(high, b);
        if (selected === id) target = a + (b-a)/2;
      }
      const empty = low > high;
      for (const element of [range, coordinate, $("center"), $("side"), $("draw")])
        element.disabled = empty;
      for (const b of axes) pressed(b, axis === Number(b.dataset.axis));
      if (empty) {
        coordinate.value = "";
        $("min").textContent = $("max").textContent = "—";
        message.textContent = t("All parts hidden.");
        return null;
      }
      midpoint = target ?? (low + (high-low)/2);
      if (level === null || level < low || level > high) level = midpoint;
      coordinate.min = String(low);
      coordinate.max = String(high);
      for (const [key,n] of [["min",low], ["max",high]]) {
        $(key).textContent = Number(n.toPrecision(5)) + " m";
        $(key).title = n + " m";
      }
      range.disabled = low === high;
      showLevel();
      return cut();
    }
    function reset() {
      close();
      axis = 0;
      side = -1;
      level = null;
      controls.hidden = true;
      pressed($("toggle"), false);
    }
    $("toggle").onclick = () => {
      controls.hidden = !controls.hidden;
      pressed($("toggle"), active());
      redraw();
      resize();
    };
    for (const b of axes) b.onclick = () => {
      axis = Number(b.dataset.axis);
      level = null;
      redraw();
    };
    range.oninput = () => {
      const tick = range.valueAsNumber;
      update(tick === 1000 ? high : sliderValue(low + (high-low)*tick/1000));
    };
    coordinate.onchange = () => {
      const value = coordinate.valueAsNumber;
      if (Number.isFinite(value) && low <= value && value <= high) update(value);
      else {
        coordinate.value = String(level);
        message.textContent = t("Enter a coordinate within the displayed range.");
      }
    };
    coordinate.onkeydown = event => {
      if (event.key === "Escape") {
        event.stopPropagation();
        coordinate.value = String(level);
        coordinate.blur();
      } else if (event.key === "Enter") coordinate.blur();
    };
    $("side").onclick = () => { side *= -1; update(level); };
    $("center").onclick = () => update(midpoint);
    return {refresh, reset};
  }

  globalThis.PCFPlane = Object.freeze({create});
})();
