// SPDX-License-Identifier: MIT
// A single installed mesh supplies all six views. Keep the full part even
// when the assembly is sectioned and do not disturb the current camera.
(function (root) {
  "use strict";
  const angles = [
    ["front", "Front", "+Z"], ["left", "Left", "+X"], ["back", "Back", "−Z"],
    ["right", "Right", "−X"], ["top", "Top", "+Y"], ["quarter", "Oblique", "3D"],
  ];
  const ink = "#ecf3f6", dim = "#a5bccb", orange = "#ffb067", frost = "#8dd2ec";
  const mono = 'Consolas, "SFMono-Regular", monospace', ui = '"Segoe UI", system-ui, sans-serif';
  const $ = id => document.getElementById(id);
  const metric = n => {
    if (n === 0) return "0";
    return Number(n.toPrecision(5)).toString();
  };
  const size = pair => pair.map(metric).join(" × ") + " m";

  function pixels(canvas, raster) {
    canvas.width = raster.width;
    canvas.height = raster.height;
    const g = canvas.getContext("2d");
    g.putImageData(new ImageData(raster.rgba, raster.width, raster.height), 0, 0);
  }

  function plate(viewer, row, t, evidence) {
    const {id} = row, W = 2400, H = 1670;
    const canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext("2d", {alpha:false});
    const part = document.createElement("canvas");
    function rect(x, y, w, h, color) {
      ctx.fillStyle = color;
      ctx.fillRect(x, y, w, h);
    }
    function words(text, x, y, style, color, max, right = false) {
      ctx.fillStyle = color;
      ctx.font = style;
      ctx.textAlign = right ? "right" : "left";
      const value = String(text);
      let shown = value.slice(0,256);
      if (value !== shown || ctx.measureText(shown).width > max) {
        let a = 0, b = shown.length;
        while (b > a + 1) {
          const n = (a+b) >> 1;
          if (ctx.measureText(shown.slice(0,n) + "…").width < max) a = n;
          else b = n;
        }
        shown = shown.slice(0,a) + "…";
      }
      ctx.fillText(shown, x, y);
    }

    // Centre each projection on the extrema of the referenced vertices.
    // Decouple this drawing's single scale from the auto-fit display.
    const width = 724, height = 534;
    const spans = angles.map(([view]) => viewer.span(id, view));
    const ratio = Math.max(...spans.map(([u,v]) => Math.max(u/width, v/height)));
    const ppm = ratio > 0 ? .9 / ratio : 1;
    const limit = 515/ppm;
    const power = 10 ** Math.floor(Math.log10(limit));
    const step = (limit >= 5*power ? 5 : limit >= 2*power ? 2 : 1) * power;
    const unit = step * ppm / 5;

    rect(0,0,W,H,"#09121b");
    rect(52,52,8,95,orange);
    words("PCF    /    " + t("Part study").toUpperCase(), 88,76, "600 28px " + ui, frost, 820);
    words(id,88,139,"bold 48px " + mono, ink, 1790);
    words(t("Evidence") + "   /   " + evidence, W-52,76, "600 26px " + ui, orange, 980, true);
    words("glTF    ·    Y ↑    ·    m", W-52,135, "28px " + mono, dim, 445, true);
    for (let i = 0; i < angles.length; i++) {
      const [view, label, dir] = angles[i];
      const x = 52 + (i % 3) * 772, y = 191 + Math.floor(i/3)*647;
      rect(x,y,752,628,"#152631");
      rect(x,y,752,2,"#3a5666");
      words("0" + (i+1), x+22,y+46,"bold 26px " + mono, orange, 46);
      words(t(label), x+83,y+46,"600 28px " + ui, ink, 230);
      words(dir, x+724,y+46,"bold 25px " + mono, frost, 60,true);
      // Use the same centre marks on all six projections.
      const cx = x+376, cy = y+335;
      for (let k = -1; k <= 1; k += 2) {
        rect(cx + k*344,cy-1,16,2,"#527081");
        rect(cx-1,cy + k*244,2,15,"#527081");
      }
      const image = viewer.proof(id, view, width, height, ppm);
      pixels(part, image);
      ctx.drawImage(part,x+14,y+68);
      words(size(image.span), x+640,y+46,"25px " + mono, dim, 335, true);
    }
    part.width = part.height = 1;
    const kinds = row.materials.join("  ·  ");
    words(t("Parent") + "   /   " + (row.parent || "—"), 54,1532,"27px " + mono, ink, 1540);
    words(t("Materials") + "   /   " + kinds, 54,1590,"26px " + ui, dim, 1540);
    const start = W-54-5*unit;
    words(t("Shared scale") + "    " + metric(step) + " m",W-54,1535,"600 27px " + ui, frost, 650,true);
    rect(start,1574,5*unit,2,ink);
    for (let j = 0; j < 5; j++) {
      if (j % 2 === 0) rect(start+j*unit,1559,unit,17,ink);
    }
    return canvas;
  }

  function create({viewer, t, notice, sendFile, evidence}) {
    const surface = $("proof-image"), output = $("proof-span"), sheet = $("sheet");
    let lastPart = null, lastAngle, busy = false;
    function show(row, angle) {
      const selected = Boolean(row && !viewer.available);
      $("workspace").classList.toggle("proofing", selected);
      $("fallback").hidden = selected || viewer.available;
      $("proof").hidden = !selected;
      sheet.hidden = !row;
      if (!selected) {
        if (lastPart) surface.width = surface.height = 1;
        lastPart = null;
        return;
      }
      if (lastPart === row && lastAngle === angle) return;
      lastPart = row;
      lastAngle = angle;
      surface.hidden = true;
      try {
        const rendered = viewer.proof(row.id, angle, 900, 700);
        pixels(surface, rendered);
        const label = t(angles.find(([k]) => k === angle)[1]);
        surface.setAttribute("aria-label", row.id + " · " + label);
        output.textContent = label + "   ·   " + size(rendered.span);
        surface.hidden = false;
      } catch {
        // Leave the list, parts, placements and section exports available.
        output.textContent = t("No still view for this part.");
      }
    }
    function save(row) {
      if (!row || busy) return;
      busy = sheet.disabled = true;
      notice("");
      let canvas;
      function done() {
        if (canvas) canvas.width = canvas.height = 1;
        busy = sheet.disabled = false;
      }
      try {
        canvas = plate(viewer, row, t, evidence(row.evidence));
        canvas.toBlob(file => {
          try {
            if (!file) throw new Error("PNG");
            const id = row.id.replace(/[^A-Za-z0-9_.-]+/g, "_").slice(0,160);
            sendFile(file, "views-" + id + ".png");
          } catch (error) {
            notice("Could not save the views.", error);
          } finally { done(); }
        }, "image/png");
      } catch (error) {
        done();
        notice("Could not save the views.", error);
      }
    }
    return {show, save};
  }

  root.PCFSheet = Object.freeze({create});
})(globalThis);
