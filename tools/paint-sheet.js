// SPDX-License-Identifier: MIT
// GlTF texture coordinates start at the upper left. Keep the same convention
// for hit tests, transparent PNGs and SVGs. Blender handles its own V flip.
(function (root) {
  'use strict';

  const edge = (ax, ay, bx, by, x, y) => (bx - ax) * (y - ay) - (by - ay) * (x - ax);

  function inside(p, u, v) {
    const [a, b, c, d, e, f] = p;
    const x = edge(a, b, c, d, u, v);
    const y = edge(c, d, e, f, u, v);
    const z = edge(e, f, a, b, u, v);
    return (x <= 0 && y <= 0 && z <= 0) || (x >= 0 && y >= 0 && z >= 0);
  }

  // The rasterizer finds islands across glTF primitive splits. The sheet uses
  // those same labels so faces of a shared mesh keep identical numbers.
  function prepare(mesh, prepared) {
    const { uv, slot, index, materials } = mesh;
    const { chart, charts } = prepared;
    if (chart.length !== slot.length || index.length !== slot.length * 3 || !charts) {
      throw new Error('Invalid island table');
    }
    const islands = Array.from({ length: charts }, () => ({
      faces: [], area: 0, largest: -1, bounds: [1, 1, 0, 0],
    }));
    const fills = materials.map(() => []);
    const points = [], areas = [], segments = new Map();
    let coverage = 0;
    for (let t = 0; t < slot.length; ++t) {
      const id = chart[t], island = islands[id];
      const i = 2 * index[t * 3], j = 2 * index[t * 3 + 1], k = 2 * index[t * 3 + 2];
      const p = [uv[i], uv[i + 1], uv[j], uv[j + 1], uv[k], uv[k + 1]];
      if (!p.every(n => Number.isFinite(n) && n >= 0 && n <= 1)) {
        throw new RangeError('Invalid UV coordinates');
      }
      const area = 0.5 * Math.abs(edge(...p));
      if (!(area > 0)) throw new RangeError('Empty UV triangle');
      areas.push(area);
      coverage += area;
      island.faces.push(t);
      island.area += area;
      if (island.largest < 0 || area > areas[island.largest]) island.largest = t;
      points.push(p);
      fills[slot[t]].push(t);
      for (let v = 0; v < 6; v += 2) {
        const w = (v + 2) % 6;
        let a = p[v], b = p[v + 1], c = p[w], d = p[w + 1];
        const box = island.bounds;
        box[0] = Math.min(box[0], a);
        box[1] = Math.min(box[1], b);
        box[2] = Math.max(box[2], a);
        box[3] = Math.max(box[3], b);
        if (a > c || (a === c && b > d)) [a, b, c, d] = [c, d, a, b];
        const key = [a, b, c, d].join(',');
        const old = segments.get(key);
        if (old) {
          old.rim = old.id !== id || old.material !== slot[t];
        } else {
          segments.set(key, { line: [a, b, c, d], id, material: slot[t], rim: true });
        }
      }
    }
    const rim = [], seams = [];
    for (const { rim: boundary, line } of segments.values()) {
      (boundary ? rim : seams).push(line);
    }
    return { points, fills, islands, rim, seams, chart, areas, coverage, materials };
  }

  function pick(sheet, u, v) {
    if (!(u >= 0 && v >= 0 && u <= 1 && v <= 1)) return -1;
    for (const { bounds: [x, y, right, bottom], faces } of sheet.islands) {
      if (u < x || v < y || u > right || v > bottom) continue;
      for (const t of faces) if (inside(sheet.points[t], u, v)) return t;
    }
    return -1;
  }

  function centre(sheet, t) {
    const [a, b, c, d, e, f] = sheet.points[t];
    return [(a + c + e) / 3, (b + d + f) / 3];
  }

  // The edit mask contains only pixel centres inside the specified island.
  // Do not paint across a gutter to catch sub-pixel geometry. Use a higher
  // resolution or the editable vector file if this returns an empty set.
  function pixels(sheet, id, size) {
    if (!Number.isSafeInteger(size) || size < 1 || size > 4096 || !sheet.islands[id]) {
      throw new RangeError('Unsupported template or missing island');
    }
    const { faces, bounds: [x, y, right, bottom] } = sheet.islands[id];
    const left = Math.floor(x * size), top = Math.floor(y * size);
    const width = Math.ceil(right * size) - left;
    const height = Math.ceil(bottom * size) - top;
    const seen = new Uint8Array(width * height);
    let count = 0;
    for (const t of faces) {
      const p = sheet.points[t].map(n => n * size);
      const [a, b, c, d, e, f] = p;
      const u0 = Math.ceil(Math.min(a, c, e) - 0.5), u1 = Math.floor(Math.max(a, c, e) - 0.5);
      const v0 = Math.ceil(Math.min(b, d, f) - 0.5), v1 = Math.floor(Math.max(b, d, f) - 0.5);
      for (let py = v0; py <= v1; ++py) {
        for (let px = u0; px <= u1; ++px) {
          const n = (py - top) * width + px - left;
          if (!seen[n] && inside(p, px + 0.5, py + 0.5)) {
            seen[n] = 1;
            ++count;
          }
        }
      }
    }
    const indices = new Uint32Array(count);
    let at = 0;
    for (let v = 0, i = 0; v < height; ++v) {
      for (let u = 0; u < width; ++u, ++i) {
        if (seen[i]) indices[at++] = (top + v) * size + left + u;
      }
    }
    return indices;
  }

  const xml = s => String(s)
    .replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, '')
    .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&apos;');

  function svg(sheet, id, size = 2048, triangles = false) {
    if (!Number.isSafeInteger(size) || size < 1 || size > 16384) throw new RangeError('Bad size');
    // With a 2^24 viewBox, the PCF UV lattice converts to exact integers.
    const units = 2 ** 24;
    const px = units / size;
    const value = v => String(v * units);
    const paths = rows => rows.map(([a,b,c,d]) =>
      'M' + value(a) + ' ' + value(b) + 'L' + value(c) + ' ' + value(d)).join('');
    const content = [
      '<?xml version="1.0" encoding="UTF-8"?>',
      '<svg xmlns="http://www.w3.org/2000/svg" width="' + size + '" height="' + size +
        '" viewBox="0 0 ' + units + ' ' + units + '">',
      '<title>' + xml(id) + ' · UV0</title>',
      '<desc>PCF. Keep the canvas square. Texture origin at top left. Hide the guides and export your own layer as a transparent PNG.</desc>',
      '<g id="base-colours" display="none">',
    ];
    sheet.fills.forEach((faces, i) => {
      const mat = sheet.materials[i];
      if (!/^#[a-f0-9]{6}$/i.test(mat.color)) throw new Error('Invalid base colour');
      const d = faces.map(t => 'M' + sheet.points[t].map(value).join(' ') + 'Z').join('');
      content.push('<path id="base-' + (i + 1) + '" fill="' + mat.color +
        '" d="' + d + '"><title>' + xml(mat.name) + '</title></path>');
    });
    content.push('</g>', '<g id="artwork"/>',
      '<g id="guides" fill="none" stroke="#173d53" stroke-linecap="round">');
    if (triangles) {
      content.push('<path id="interior" stroke-width="' + px * .6 +
        '" opacity=".50" d="' + paths(sheet.seams) + '"/>');
    }
    content.push('<path id="boundaries" stroke-width="' + px + '" d="' +
      paths(sheet.rim) + '"/>', '</g>', '</svg>');
    return content.join('\n') + '\n';
  }

  const api = { prepare, pick, centre, pixels, svg };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.PcfPaintSheet = api;
})(globalThis);
