// SPDX-License-Identifier: MIT
/* Static plane intersections for the offline inspector. No DOM or GPU required.
 * All coordinates are glTF world metres. The observer is in the discarded
 * half-space, so the drawing's right vector crossed with up points to the eye.
 * These lines describe triangle surfaces. They do not infer solids or caps.
 */
(function (root) {
  "use strict";

  // Count pending edges too, since a large planar patch can have a small rim.
  const MAX_LINES = 65536;
  const ROUND = 16 * Number.EPSILON;
  const AXES = "XYZ";
  const array = a => Array.isArray(a) || (ArrayBuffer.isView(a) && Number.isInteger(a.length));

  function check(ok, message) {
    if (!ok) throw new Error(message);
  }

  function vector(a, n) {
    check(array(a) && a.length === n, "Invalid section vector");
    for (let i = 0; i < n; i++) check(Number.isFinite(a[i]), "Nonfinite section coordinate");
    return a;
  }

  function frame(section) {
    const {axis,level,side} = section ?? {};
    check([0,1,2].includes(axis) && Number.isFinite(level) && (side === 1 || side === -1),
      "Expected a world axis, a finite cutting level and side +1 or -1");
    // For retained sign s, (right, up) is (sZ, Y), (X, sZ) or (-sX, Y).
    const u = axis === 0 ? 2 : 0, v = axis === 1 ? 2 : 1;
    const su = axis === 0 ? side : axis === 2 ? -side : 1;
    const sv = axis === 1 ? side : 1;
    const right = (su > 0 ? "+" : "-") + AXES[u], up = (sv > 0 ? "+" : "-") + AXES[v];
    return {axis,level,side,u,v,su,sv,right,up};
  }

  function identifiers() {
    const seen = new Set();
    let size = 0;
    return id => {
      check(typeof id === "string" && id.trim() && !seen.has(id) &&
        !/[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/u.test(id),
      "Missing, invalid or duplicate section part ID");
      size += id.length;
      check(size <= 1024*1024, "Section part ID budget exceeded");
      seen.add(id);
    };
  }

  function candidate(bounds, axis, level) {
    check(Array.isArray(bounds) && bounds.length === 2, "Missing world bounds");
    const lo = vector(bounds[0], 3), hi = vector(bounds[1], 3);
    let scale = Math.abs(level);
    for (let i = 0; i < 3; i++) {
      check(lo[i] <= hi[i], "Invalid world bounds");
      scale = Math.max(scale, Math.abs(lo[i]), Math.abs(hi[i]));
    }
    return level >= lo[axis] - ROUND*scale && level <= hi[axis] + ROUND*scale;
  }

  function projector(matrix, {axis,level,u,v,su,sv}) {
    const m = vector(matrix, 16);
    const det = m[0]*(m[5]*m[10]-m[6]*m[9]) - m[4]*(m[1]*m[10]-m[2]*m[9]) +
      m[8]*(m[1]*m[6]-m[2]*m[5]);
    check(!m[3] && !m[7] && !m[11] && m[15] === 1 && Number.isFinite(det) && det !== 0,
      "Expected a nonsingular affine world transform");
    // A long in-plane axis must not flatten the cut through a much thinner
    // axis. Allow for residual cosine terms at nominal right angles only.
    const rowScale = Math.max(Math.abs(m[axis]), Math.abs(m[axis+4]), Math.abs(m[axis+8]));
    const [sx,sy,sz] = [0,4,8].map(i => {
      const d = Math.abs(m[i+axis]);
      const scale = Math.min(rowScale, Math.max(Math.abs(m[i]), Math.abs(m[i+1]), Math.abs(m[i+2])));
      return d && d < ROUND*scale ? scale : d;
    });
    // Subtract before adding local displacements to preserve small features
    // near a large translation. No fixed, metre-sized welding tolerance.
    const shift = m[axis+12] - level;
    return (p, i, out) => {
      const x = p[i], y = p[i+1], z = p[i+2];
      const d = shift + m[axis]*x + m[axis+4]*y + m[axis+8]*z;
      const eps = ROUND*Math.max(Math.abs(shift), sx*Math.abs(x), sy*Math.abs(y), sz*Math.abs(z));
      out[0] = su*(m[u]*x + m[u+4]*y + m[u+8]*z + m[u+12]);
      out[1] = sv*(m[v]*x + m[v+4]*y + m[v+8]*z + m[v+12]);
      check(Number.isFinite(out[0]) && Number.isFinite(out[1]) && Number.isFinite(d) &&
        Number.isFinite(eps), "Invalid world vertex");
      // A translated sheet at a slider stop can exactly match its world
      // bound but differ by an ulp when the translation is subtracted first.
      // At the local origin preserve details smaller than one world ulp.
      const onBound = shift !== 0 &&
        m[axis]*x + m[axis+4]*y + m[axis+8]*z + m[axis+12] === level;
      out[2] = onBound || Math.abs(d) <= eps ? 0 : d;
    };
  }

  function crossing(a, b) {
    // Always interpolate in the same direction for an edge shared by faces
    // with opposite winding. Prefer the closer endpoint for shallow cuts.
    if (Math.abs(a[2]) > Math.abs(b[2]) || a[2] === -b[2] && a[2] > 0) [a,b] = [b,a];
    const ratio = Math.abs(a[2]/b[2]), t = ratio/(1+ratio);
    return [a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1])];
  }

  function triangle(a, b, c, add) {
    const x = a[2], y = b[2], z = c[2];
    if (Math.min(x,y,z) > 0 || Math.max(x,y,z) < 0) return;

    // Work with local differences for the area test. Ignore zero-area
    // triangles and isolated point contacts, including collapsed seams.
    const dx = b[0]-a[0], dy = b[1]-a[1], ex = c[0]-a[0], ey = c[1]-a[1];
    const area = dx*ey - dy*ex;
    if (!area && dx*(z-x) === ex*(y-x) && dy*(z-x) === ey*(y-x)) return;
    if (!x && !y && !z) {
      // For each common edge remember which side the face occupies in 2D.
      // Unlike a parity count this also survives duplicate reversed faces.
      const occupied = area > 0 ? 1 : 2;
      add(a,b,occupied);
      add(b,c,occupied);
      add(c,a,occupied);
      return;
    }
    // A whole edge touching the plane is drawn once, from either cut side.
    if (!x || !y || !z) {
      const p = !x ? a : !y ? b : c;
      const q = !x ? b : !y ? c : a;
      const r = !x ? c : !y ? a : b;
      if (!q[2] || !r[2]) add(p, !q[2] ? q : r);
      else if ((q[2] > 0) !== (r[2] > 0)) add(p, crossing(q,r));
      return;
    }
    if ((x > 0) === (y > 0)) add(crossing(a,c), crossing(b,c));
    else if ((x > 0) === (z > 0)) add(crossing(a,b), crossing(c,b));
    else add(crossing(a,b), crossing(a,c));
  }

  function outline(parts, project, remaining) {
    const edges = new Map();
    function add(a, b, mask = 4) {
      if (a[0] === b[0] && a[1] === b[1]) return;
      if (a[0] > b[0] || a[0] === b[0] && a[1] > b[1]) {
        [a,b] = [b,a];
        if (mask !== 4) mask = 3 ^ mask;
      }
      check(Number.isFinite(a[0]) && Number.isFinite(a[1]) &&
        Number.isFinite(b[0]) && Number.isFinite(b[1]), "Out-of-range section edge");
      // Match the actual endpoints across material primitives, without
      // snapping nearby contours or merging different installed instances.
      const key = a[0]+","+a[1]+","+b[0]+","+b[1];
      const existing = edges.get(key);
      if (existing) existing.mask |= mask;
      else {
        check(edges.size < remaining, "Section edge limit exceeded. Isolate fewer parts.");
        edges.set(key, {mask, line:[a[0] || 0, a[1] || 0, b[0] || 0, b[1] || 0]});
      }
    }

    const a = [0,0,0], b = a.slice(), c = a.slice();
    for (const part of parts) {
      const {position:p,indices:idx} = part;
      check(array(p) && p.length > 0 && p.length%3 === 0, "Invalid section vertex data");
      vector(p, p.length);
      const n = p.length/3;
      const count = idx == null ? n : idx.length;
      check((idx == null || array(idx)) && count > 0 && count%3 === 0 &&
        (part.count === undefined || part.count === count), "Expected complete triangles");
      if (idx != null) {
        for (let i = 0; i < count; i++) {
          check(Number.isSafeInteger(idx[i]) && idx[i] >= 0 && idx[i] < n, "Invalid section index");
        }
      }
      for (let i = 0; i < count; i += 3) {
        project(p, 3*(idx == null ? i : idx[i]), a);
        project(p, 3*(idx == null ? i+1 : idx[i+1]), b);
        project(p, 3*(idx == null ? i+2 : idx[i+2]), c);
        triangle(a,b,c,add);
      }
    }
    const lines = [];
    for (const edge of edges.values()) {
      if (edge.mask !== 3) lines.push(edge.line);
    }
    return lines;
  }

  function trace(visible, section) {
    const f = frame(section);
    const {axis,level,side,right,up} = f;
    check(Array.isArray(visible), "Expected visible mesh instances");
    const unique = identifiers(), parts = [];
    let segments = 0;
    for (const object of visible) {
      const {row,mesh,transform} = object;
      unique(row.id);
      if (!candidate(row.bounds, axis, level)) continue;
      check(Array.isArray(mesh.parts) && mesh.parts.length, "Missing triangle primitives");
      const lines = outline(mesh.parts, projector(transform,f), MAX_LINES-segments);
      if (lines.length) {
        parts.push({id:row.id, segments:lines});
        segments += lines.length;
      }
    }
    return {axis,level,side,right,up,segments,parts};
  }

  // SVG accepts JSON read back from disk as well as a fresh trace. Recheck
  // coordinates and derive all axis labels before putting anything in markup.
  function limits(result) {
    check(Number.isSafeInteger(result.segments) && result.segments > 0 &&
      result.segments <= MAX_LINES && Array.isArray(result.parts), "Expected a nonempty bounded section");
    const unique = identifiers();
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, count = 0;
    for (const {id,segments} of result.parts) {
      unique(id);
      check(Array.isArray(segments) && segments.length && count + segments.length <= result.segments,
        "Invalid section part size");
      count += segments.length;
      for (const line of segments) {
        const [x,y,u,v] = vector(line, 4);
        check(x !== u || y !== v, "Empty section line");
        x0 = Math.min(x0,x,u);
        x1 = Math.max(x1,x,u);
        y0 = Math.min(y0,y,v);
        y1 = Math.max(y1,y,v);
      }
    }
    check(count === result.segments, "Section count mismatch");
    const width = x1-x0, height = y1-y0;
    const scale = Math.min(1192/width, 632/height);
    check(Number.isFinite(scale) && scale > 0, "Section extent outside drawing range");
    return {cx:x0 + width/2, cy:y0 + height/2, scale};
  }

  const escapes = {"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&apos;",
    "\t":"&#9;", "\n":"&#10;", "\r":"&#13;"};
  const xml = text => text.replace(/[&<>"'\t\n\r]/g, c => escapes[c]);

  function interval(scale) {
    const desired = 177/scale;
    const unit = 10 ** Math.floor(Math.log10(desired));
    const step = (desired >= 5*unit ? 5 : desired >= 2*unit ? 2 : 1)*unit;
    check(Number.isFinite(step) && step > 0, "Section outside metric drawing range");
    return step;
  }

  function svg(result, selected = null) {
    const {axis,level,side,right,up} = frame(result);
    check((result.right === undefined || result.right === right) &&
      (result.up === undefined || result.up === up), "Inconsistent drawing axes");
    const {cx,cy,scale} = limits(result);
    check(selected === null || typeof selected === "string", "Expected a selected part ID");
    const layer = result.parts.find(p => p.id === selected);
    const plane = AXES[axis], from = (side === 1 ? "-" : "+") + plane;
    const keep = plane + (side === 1 ? " ≥ " : " ≤ ") + level + " m";
    const step = interval(scale), pitch = step*scale;
    const ink = "#e1eef3", dim = "#95acbd", cyan = "#8ecce6", gold = "#ffb365";
    const out = [
      '<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="1000" viewBox="0 0 1440 1000"',
      ' data-axis="'+plane+'" data-level-m="'+level+'" data-side="'+side+'"',
      ' role="img" font-family="monospace" data-scale-px-per-m="'+scale+'" data-origin-u="'+cx+
        '" data-origin-v="'+cy+'">',
      '<title>Section at '+plane+' = '+level+' m, viewed from '+from+'</title>',
      '<desc>glTF world metres. Retain '+keep+'. Grid coordinates are relative to the marked centre. '+
        'Lines show surface intersections only. No closing faces were added.</desc>',
      '<rect width="1440" height="1000" fill="#091017"/>',
      '<rect x="108" y="139" width="1280" height="720" fill="#0b1924"/>',
    ];
    function text(x, y, label, color = dim, size = 17, anchor = "start", tracking = 0) {
      out.push('<text x="'+x+'" y="'+y+'" fill="'+color+'" font-size="'+size+
        '" text-anchor="'+anchor+'" letter-spacing="'+tracking+'">'+xml(label)+'</text>');
    }
    function line(x, y, u, v, color, width = 1) {
      out.push('<path d="M'+x+' '+y+'L'+u+' '+v+'" stroke="'+color+'" stroke-width="'+width+'"/>');
    }

    line(49,36,49,98,gold,5);
    text(72,49,"SECTION  /  glTF WORLD", cyan,16,"start",1.8);
    const heading = plane+" = "+level+" m";
    text(72,95,heading,ink,Math.min(32,Math.floor(840/heading.length)));
    text(654,49,"VIEW FROM",dim,15,"start",1.5);
    text(654,93,from,ink,30);
    text(860,49,"RIGHT  /  UP",dim,15,"start",1.5);
    text(860,93,right+" / "+up,ink,27);
    text(1388,49,"SURFACE INTERSECTIONS",dim,15,"end",1.5);
    const quantity = (n, unit) => n+" "+unit+(n === 1 ? "" : "s");
    text(1388,91,quantity(result.parts.length,"part")+" · "+quantity(result.segments,"line"),
      ink,19,"end");

    // Relative ticks keep small features legible even far from the world
    // origin. The absolute origin and scale are also stored at full precision.
    const X = u => 748 + (u-cx)*scale;
    const Y = v => 499 - (v-cy)*scale;
    const tick = i => {
      const value = Number((i*step).toPrecision(7));
      return String(value).length > 7 ? value.toExponential() : String(value);
    };
    for (let i = -Math.floor(602/pitch); i <= Math.floor(602/pitch); i++) {
      const x = 748+i*pitch;
      line(x,139,x,859,i ? "#18313f" : "#315365");
      line(x,859,x,867,"#587481");
      text(x,890,tick(i),dim,16,"middle");
    }
    for (let i = -Math.floor(337/pitch); i <= Math.floor(337/pitch); i++) {
      const y = 499-i*pitch;
      line(108,y,1388,y,i ? "#18313f" : "#315365");
      line(100,y,108,y,"#587481");
      text(88,y+6,tick(i),dim,16,"end");
    }
    out.push('<rect x="108" y="139" width="1280" height="720" fill="none" stroke="#416072"/>');
    text(87,135,"V",cyan,19,"end");
    text(1388,890,"U",cyan,19,"end");
    for (const x of [108,1388]) {
      for (const y of [139,859]) {
        line(x,y,x+(x === 108 ? 18 : -18),y,cyan,2);
        line(x,y,x,y+(y === 139 ? 18 : -18),cyan,2);
      }
    }

    // A new moveto for every segment preserves gaps and disconnected loops.
    // The selected part is drawn last, even on coincident surface outlines.
    function draw(part) {
      const active = part === layer;
      const id = xml(part.id);
      const path = part.segments.map(([x,y,u,v]) =>
        "M"+X(x)+" "+Y(y)+"L"+X(u)+" "+Y(v)).join("");
      out.push('<g data-part="'+id+'"><title>'+id+'</title><path d="'+path+
        '" fill="none" stroke="'+(active ? gold : cyan)+'" stroke-width="'+(active ? 2.9 : 1.65)+
        '" stroke-linecap="round"/></g>');
    }
    for (const part of result.parts) if (part !== layer) draw(part);
    if (layer) draw(layer);

    line(50,914,1390,914,"#2b424f");
    text(50,945,"SCALE   "+Number(step.toPrecision(7))+" m",ink,17);
    line(50,968,50+pitch,968,cyan,3);
    for (let i = 0; i <= 4; i++) {
      const x = 50+pitch*i/4, length = i%2 === 0 ? 8 : 4;
      line(x,968-length,x,968+length,cyan,2);
    }
    text(292,945,"GRID ZERO  /  U, V  ·  METRES",dim,14,"start",1.1);
    // Round centre labels below 0.001 grid intervals. The data attributes and
    // the JSON keep the original doubles for measurement and registration.
    const rounded = value => {
      const places = Math.max(0, 3 - Math.floor(Math.log10(step)));
      const label = Number(value.toFixed(Math.min(100,places)));
      return places <= 100 && String(label).length <= 18 ? label : value.toExponential(10);
    };
    text(292,976,rounded(cx)+", "+rounded(cy),ink,17);
    if (layer) {
      const letters = Array.from(layer.id.slice(0,90));
      const short = letters.length <= 43 ? layer.id : letters.slice(0,40).join("")+"…";
      text(1388,945,"SELECTED PART",gold,14,"end",1.1);
      text(1388,976,short,gold,17,"end");
    } else {
      text(1388,945,"RETAINED HALF-SPACE",dim,14,"end",1.1);
      text(1388,976,keep,ink,17,"end");
    }
    out.push("</svg>");
    return out.join("\n");
  }

  root.PCFSection = Object.freeze({trace,svg});
  if (typeof module === "object" && module.exports) module.exports = root.PCFSection;
})(globalThis);
