// SPDX-License-Identifier: MIT
"use strict";

/**
 * Pixel-centre visibility for opaque, static PCF triangle meshes.
 *
 * node tools/pick.cjs CAMERA.lens.json OUT.json FILE1.glb [FILE2.glb] [--omit OMIT.json]
 *
 * Camera.world is a Blender camera-to-world matrix stored as rows. Camera.plane
 * is the unmodified four-corner view_frame() in local camera space. The map
 * describes the uncropped frame before filters, compositing or lens effects.
 * All distances are metres. Faces are visible from both sides.
 *
 * The public pick(lens, files, omit) API accepts paths or in-memory GLB buffers.
 * Only the default glTF scene is traversed. Omission acts on exact object IDs,
 * so children retain their transforms even when a parent mesh is omitted.
 * The optional JSON array must contain known extras.pcf_id strings. Duplicate
 * IDs across inputs are refused. The command only writes a new output path.
 *
 * The result is {width, height, ids, rle}. Decode rle from base64 as a stream
 * of little-endian uint16 (runLength, index) pairs. Runs start at the top left,
 * continue across row boundaries and split at 65535 pixels. Index zero maps
 * to the empty string. Visible IDs follow in order of first occurrence.
 *
 * The supported GLB profile uses embedded data, float32 POSITION vectors and
 * optional unsigned triangle indices. The near plane is 32 mm. No far plane,
 * transparency, shading, depth of field or antialiasing enters the map.
 */

const fs = require("node:fs");
const path = require("node:path");

const NEAR = 0.032;
const MAX_INDEX = 0xffff;
const MAX_PIXELS = 4096 * 2160;
const MAX_CHUNK = 16 * 1024 * 1024;
const ID = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,59}$/;
const validID = (value) => typeof value === "string" && ID.test(value);
const natural = (n) => Number.isSafeInteger(n) && n >= 0;

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function entry(array, index, label) {
  check(Array.isArray(array) && natural(index) && index < array.length, "Invalid " + label);
  return array[index];
}

function vector(list, count) {
  check(Array.isArray(list) && list.length === count && list.every(Number.isFinite),
    "Expected a finite " + count + "-vector");
  return list;
}

// Internally each affine transform has three rows of four coefficients.
function compose(a, b) {
  const c = new Float64Array(12);
  for (let i = 0; i < 12; i += 4) {
    for (let j = 0; j < 4; j++) {
      c[i+j] = a[i]*b[j] + a[i+1]*b[4+j] + a[i+2]*b[8+j] + (j === 3 ? a[i+3] : 0);
    }
  }
  return c;
}

function local(node) {
  if (node.matrix !== undefined) {
    const m = vector(node.matrix, 16);
    check(!("translation" in node || "rotation" in node || "scale" in node) &&
      m[3] === 0 && m[7] === 0 && m[11] === 0 && m[15] === 1,
    "Expected an affine glTF matrix without TRS");
    return [m[0],m[4],m[8],m[12], m[1],m[5],m[9],m[13], m[2],m[6],m[10],m[14]];
  }
  const [tx,ty,tz] = vector(node.translation ?? [0,0,0], 3);
  const [a,b,c] = vector(node.scale ?? [1,1,1], 3);
  const [x,y,z,w] = vector(node.rotation ?? [0,0,0,1], 4);
  const length2 = x*x+y*y+z*z+w*w;
  check(Math.abs(length2-1) < 1e-4, "Invalid glTF rotation");
  const k = 2 / length2;
  return [
    a*(1-k*(y*y+z*z)), b*k*(x*y-z*w),     c*k*(x*z+y*w),     tx,
    a*k*(x*y+z*w),     b*(1-k*(x*x+z*z)), c*k*(y*z-x*w),     ty,
    a*k*(x*z-y*w),     b*k*(y*z+x*w),     c*(1-k*(x*x+y*y)), tz,
  ];
}

function camera(lens) {
  const {width, height, world, plane, type} = lens;
  check(natural(width) && natural(height) && width*height > 0 && width*height <= MAX_PIXELS,
    "Unsupported camera resolution");
  check(type === "ORTHO" || type === "PERSP", "Unsupported camera type");
  check(Array.isArray(world) && world.length === 4, "Expected four camera matrix rows");
  world.forEach((row) => vector(row, 4));
  check(world[3].every((v,i) => v === +(i === 3)), "Invalid camera matrix");
  const [[a,b,c,x],[d,e,f,y],[g,h,i,z]] = world;
  const det = a*(e*i-f*h) - b*(d*i-f*g) + c*(d*h-e*g);
  check(Number.isFinite(det) && Math.abs(det) > 1e-12, "Singular camera matrix");
  // Inverse camera transform, including glTF (x,y,z) -> Blender (x,-z,y).
  function row(u, v, w) {
    return [u/det, w/det, -v/det, -(u*x+v*y+w*z)/det];
  }
  const right = row(e*i-f*h, c*h-b*i, b*f-c*e);
  const up = row(f*g-d*i, a*i-c*g, c*d-a*f);
  const depth = row(e*g-d*h, a*h-b*g, b*d-a*e); // camera looks down -Z

  check(Array.isArray(plane) && plane.length === 4, "Expected four view-frame corners");
  plane.forEach((p) => vector(p, 3));
  const xs = plane.map(p => p[0]), ys = plane.map(p => p[1]);
  const left = Math.min(...xs), top = Math.max(...ys);
  const spanX = Math.max(...xs)-left, spanY = top-Math.min(...ys);
  const perspective = type === "PERSP";
  const distance = perspective ? -plane[0][2] : 1;
  check(spanX > 0 && spanY > 0 && distance > 0 && new Set(xs).size === 2 &&
    new Set(ys).size === 2 && new Set(plane.map(p => p.join(","))).size === 4 &&
    plane.every(p => p[2] === plane[0][2]), "Invalid camera view frame");

  // The first two rows yield homogeneous pixel coordinates. Divide by depth
  // only after clipping perspective triangles. This also preserves lens shift.
  const projection = new Float64Array(12);
  for (let j = 0; j < 4; j++) {
    const scale = perspective ? depth[j] : +(j === 3);
    projection[j] = width*(distance*right[j]-left*scale)/spanX;
    projection[4+j] = height*(top*scale-distance*up[j])/spanY;
    projection[8+j] = depth[j];
  }
  return {width, height, perspective, projection};
}

// A GLB file stays on disk. Only its JSON and the current primitive's two
// attribute ranges are read. No resource URI is ever fetched or opened.
function withGLB(source, visit) {
  const memory = Buffer.isBuffer(source);
  const fd = memory ? null : fs.openSync(source, "r");
  try {
    const size = memory ? source.length : fs.fstatSync(fd).size;
    function read(offset, count, buffer = Buffer.allocUnsafe(count)) {
      check(offset >= 0 && offset+count <= size, "Truncated GLB");
      if (memory) {
        source.copy(buffer, 0, offset, offset+count);
      } else {
        let n = 0;
        while (n < count) {
          const got = fs.readSync(fd, buffer, n, count-n, offset+n);
          check(got > 0, "Truncated GLB");
          n += got;
        }
      }
      return buffer;
    }
    const header = read(0, 20);
    check(header.readUInt32LE() === 0x46546c67 && header.readUInt32LE(4) === 2 &&
      header.readUInt32LE(8) === size && header.readUInt32LE(16) === 0x4e4f534a,
    "Expected a glTF 2.0 binary with a JSON first chunk");
    const len = header.readUInt32LE(12);
    check(len > 0 && len <= MAX_CHUNK && len % 4 === 0, "Invalid GLB JSON size");
    const bin = read(20+len, 8);
    const start = 28+len, bytes = bin.readUInt32LE();
    check(bin.readUInt32LE(4) === 0x004e4942 && bytes % 4 === 0 && start+bytes === size,
      "Expected a single embedded BIN chunk");
    const doc = JSON.parse(read(20, len).toString("utf8"));
    const data = entry(doc.buffers, 0, "buffer");
    check(doc.asset?.version === "2.0" && doc.buffers.length === 1 && !("uri" in data) &&
      natural(data.byteLength) && data.byteLength <= bytes && data.byteLength > bytes-4,
    "Expected one local glTF buffer");
    check(!doc.animations?.length && !doc.skins?.length, "Expected a static GLB");
    const pool = [null, null];
    function accessor(index, position) {
      const a = entry(doc.accessors, index, "accessor");
      const view = entry(doc.bufferViews, a.bufferView, "buffer view");
      const type = a.componentType;
      const size = type === 5121 ? 1 : type === 5123 ? 2 : 4;
      const supported = position ? a.type === "VEC3" && type === 5126 :
        a.type === "SCALAR" && (type === 5121 || type === 5123 || type === 5125);
      check(supported && !a.sparse && !a.normalized && view.buffer === 0 &&
        !view.extensions && natural(a.count) && a.count > 0, "Unsupported mesh accessor");
      const base = view.byteOffset ?? 0, offset = a.byteOffset ?? 0;
      const item = position ? 12 : size, stride = view.byteStride ?? item;
      const length = (a.count-1)*stride + item;
      check(natural(stride) && stride >= item && stride <= 252 && stride % size === 0 &&
        natural(base) && natural(offset) && (base+offset)%size === 0 &&
        natural(view.byteLength) && base+view.byteLength <= data.byteLength &&
        length <= MAX_CHUNK && offset+length <= view.byteLength, "Accessor outside its buffer");
      const slot = +position;
      if (!pool[slot] || pool[slot].length < length) {
        pool[slot] = Buffer.allocUnsafe(2**Math.ceil(Math.log2(length)));
      }
      const buf = read(start+base+offset, length, pool[slot]);
      return {data: new DataView(buf.buffer, buf.byteOffset, length), stride, size, count: a.count};
    }
    visit(doc, accessor);
  } finally {
    if (!memory) fs.closeSync(fd);
  }
}

function boundary(edge, x, y, depth, w, width, height) {
  switch (edge) {
    case 1: return depth-NEAR;
    case 2: return x;
    case 4: return width*w-x;
    case 8: return y;
    case 16: return height*w-y;
  }
}

// Half-open fill rule. A shared edge belongs to exactly one neighbour.
function edgeMin(a, b) {
  return a > 0 || (a === 0 && b > 0) ? 0 : Number.MIN_VALUE;
}

function readIndex(data, start, size) {
  if (size === 1) return data.getUint8(start);
  return size === 2 ? data.getUint16(start, true) : data.getUint32(start, true);
}

class Raster {
  constructor(lens, omit) {
    Object.assign(this, camera(lens));
    check(Array.isArray(omit) && omit.every(validID), "Omissions must be an array of PCF IDs");
    this.omit = new Set(omit);
    this.seen = new Set();
    this.ids = [""];
    this.pixels = new Uint16Array(this.width*this.height);
    this.depth = new Float64Array(this.pixels.length).fill(-Infinity);
    this.points = new Float64Array(0);
    this.codes = new Uint8Array(0);
    this.clipA = new Float64Array(27);
    this.clipB = new Float64Array(27);
  }

  add(doc, accessor) {
    const scene = entry(doc.scenes, doc.scene ?? 0, "scene");
    check(Array.isArray(scene.nodes), "Missing scene roots");
    const todo = scene.nodes.map(index => [index, this.projection]).reverse();
    const visited = new Set();
    while (todo.length) {
      const [index, parent] = todo.pop();
      check(!visited.has(index), "Cyclic or repeated scene node");
      visited.add(index);
      const node = entry(doc.nodes, index, "node");
      const uid = node.extras?.pcf_id;
      check(validID(uid) && !this.seen.has(uid), "Missing or duplicate PCF ID: " + uid);
      this.seen.add(uid);
      check(node.skin === undefined && !node.weights && !node.extensions?.EXT_mesh_gpu_instancing,
        "Unsupported node deformation or instancing");
      const transform = compose(parent, local(node));
      const children = node.children ?? [];
      check(Array.isArray(children), "Invalid node children");
      for (let i = children.length-1; i >= 0; i--) todo.push([children[i], transform]);
      if (node.mesh === undefined || this.omit.has(uid)) continue;
      const mesh = entry(doc.meshes, node.mesh, "mesh");
      check(Array.isArray(mesh.primitives) && mesh.primitives.length > 0, "Missing primitives");
      check(this.ids.length <= MAX_INDEX, "Too many mesh objects for 16-bit picking");
      const id = this.ids.push(uid)-1;
      for (const primitive of mesh.primitives) {
        check((primitive.mode ?? 4) === 4 && !primitive.targets &&
          !primitive.extensions?.KHR_draco_mesh_compression, "Expected plain triangles");
        const positions = accessor(primitive.attributes?.POSITION, true);
        const indices = primitive.indices === undefined ? null : accessor(primitive.indices, false);
        this.draw(positions, indices, transform, id);
      }
    }
  }

  draw(vertices, indices, m, id) {
    const {count, data, stride} = vertices;
    if (this.codes.length < count) {
      const capacity = 2**Math.ceil(Math.log2(count));
      this.points = new Float64Array(3*capacity);
      this.codes = new Uint8Array(capacity);
    }
    const {points, codes, width, height, perspective} = this;
    for (let i = 0, j = 0, k = 0; i < count; i++, j += stride, k += 3) {
      const x = data.getFloat32(j,true), y = data.getFloat32(j+4,true), z = data.getFloat32(j+8,true);
      const u = m[0]*x+m[1]*y+m[2]*z+m[3];
      const v = m[4]*x+m[5]*y+m[6]*z+m[7];
      const d = m[8]*x+m[9]*y+m[10]*z+m[11];
      if (!Number.isFinite(u+v+d)) throw new Error("Non-finite projected position");
      points[k] = u;
      points[k+1] = v;
      points[k+2] = d;
      const w = perspective ? d : 1;
      codes[i] = (d < NEAR ? 1 : 0) | (u < 0 ? 2 : 0) | (u > width*w ? 4 : 0) |
        (v < 0 ? 8 : 0) | (v > height*w ? 16 : 0);
    }
    const length = indices ? indices.count : count;
    check(length % 3 === 0, "Incomplete triangle");
    for (let i = 0; i < length; i += 3) {
      let a = i, b = i+1, c = i+2;
      if (indices) {
        const {data, stride, size} = indices;
        a = readIndex(data, a*stride, size);
        b = readIndex(data, b*stride, size);
        c = readIndex(data, c*stride, size);
        if (a >= count || b >= count || c >= count) throw new Error("Triangle index out of range");
      }
      if (codes[a] & codes[b] & codes[c]) continue;
      const mask = codes[a] | codes[b] | codes[c];
      if (mask) this.clip(points, a*3, b*3, c*3, mask, id);
      else this.fill(points, a*3, b*3, c*3, id);
    }
  }

  // Sutherland-Hodgman clipping in homogeneous pixel space. A clipped triangle
  // has at most eight vertices here, even if one starts behind the eye.
  clip(points, a, b, c, mask, id) {
    let src = this.clipA, dst = this.clipB, size = 9;
    for (let i = 0; i < 3; i++) {
      src[i] = points[a+i];
      src[i+3] = points[b+i];
      src[i+6] = points[c+i];
    }
    const {width, height, perspective} = this;
    for (let edge = 1; edge <= 16; edge *= 2) {
      if (!(mask & edge)) continue;
      let written = 0;
      let x = src[size-3], y = src[size-2], d = src[size-1];
      let first = boundary(edge, x, y, d, perspective ? d : 1, width, height);
      for (let i = 0; i < size; i += 3) {
        const u = src[i], v = src[i+1], z = src[i+2];
        const last = boundary(edge, u, v, z, perspective ? z : 1, width, height);
        if ((first < 0 && last > 0) || (first > 0 && last < 0)) {
          const t = first/(first-last);
          dst[written++] = x+t*(u-x);
          dst[written++] = y+t*(v-y);
          dst[written++] = edge === 1 ? NEAR : d+t*(z-d);
        }
        if (last >= 0) {
          dst[written++] = u;
          dst[written++] = v;
          dst[written++] = z;
        }
        x = u;
        y = v;
        d = z;
        first = last;
      }
      if (written < 9) return;
      size = written;
      const tmp = src;
      src = dst;
      dst = tmp;
    }
    for (let i = 3; i+3 < size; i += 3) this.fill(src, 0, i, i+3, id);
  }

  fill(p, a, b, c, id) {
    const {width, height, perspective, depth, pixels} = this;
    // Reciprocal distance varies linearly across a perspective image.
    const qa = perspective ? 1/p[a+2] : -p[a+2];
    const qb = perspective ? 1/p[b+2] : -p[b+2];
    const qc = perspective ? 1/p[c+2] : -p[c+2];
    const ax = perspective ? p[a]*qa : p[a], ay = perspective ? p[a+1]*qa : p[a+1];
    const bx = perspective ? p[b]*qb : p[b], by = perspective ? p[b+1]*qb : p[b+1];
    const cx = perspective ? p[c]*qc : p[c], cy = perspective ? p[c+1]*qc : p[c+1];
    const x0 = Math.max(0, Math.ceil(Math.min(ax,bx,cx)-.5));
    const x1 = Math.min(width-1, Math.floor(Math.max(ax,bx,cx)-.5));
    const y0 = Math.max(0, Math.ceil(Math.min(ay,by,cy)-.5));
    const y1 = Math.min(height-1, Math.floor(Math.max(ay,by,cy)-.5));
    if (x1 < x0 || y1 < y0) return;
    const area = (bx-ax)*(cy-ay)-(by-ay)*(cx-ax);
    if (!area) return;
    const side = area < 0 ? -1 : 1;
    const ux = side*(by-cy), uy = side*(cx-bx), uz = side*(bx*cy-cx*by);
    const vx = side*(cy-ay), vy = side*(ax-cx), vz = side*(cx*ay-ax*cy);
    const wx = side*(ay-by), wy = side*(bx-ax), wz = side*(ax*by-bx*ay);
    const au = edgeMin(ux,uy), av = edgeMin(vx,vy), aw = edgeMin(wx,wy);
    const dv = (qb-qa)/Math.abs(area), dw = (qc-qa)/Math.abs(area);
    for (let y = y0; y <= y1; y++) {
      let u = ux*(x0+.5)+uy*(y+.5)+uz;
      let v = vx*(x0+.5)+vy*(y+.5)+vz;
      let w = wx*(x0+.5)+wy*(y+.5)+wz;
      let pixel = y*width+x0;
      for (let x = x0; x <= x1; x++, pixel++, u += ux, v += vx, w += wx) {
        if (u < au || v < av || w < aw) continue;
        const q = qa + v*dv + w*dw;
        if (q > depth[pixel]) {
          depth[pixel] = q;
          pixels[pixel] = id;
        }
      }
    }
  }

  result() {
    const {width, height, ids, pixels} = this;
    // Give the compact table only visible IDs, in row-major first-hit order.
    const visible = [""], map = new Uint16Array(ids.length);
    let runs = 0;
    for (let start = 0; start < pixels.length;) {
      const value = pixels[start++];
      if (value && !map[value]) map[value] = visible.push(ids[value])-1;
      while (start < pixels.length && pixels[start] === value) start++;
      runs++;
    }
    // A long run can require extra records. Reserve no more than one additional
    // pair per 65535 pixels across the entire frame.
    const out = Buffer.allocUnsafe(4*(runs+Math.floor(pixels.length/MAX_INDEX)));
    let n = 0;
    for (let start = 0; start < pixels.length;) {
      let end = start+1;
      while (end < pixels.length && end-start < MAX_INDEX && pixels[end] === pixels[start]) end++;
      out.writeUInt16LE(end-start, n);
      out.writeUInt16LE(map[pixels[start]], n+2);
      n += 4;
      start = end;
    }
    return {width, height, ids: visible, rle: out.toString("base64", 0, n)};
  }
}

function pick(lens, files, omit = []) {
  check(Array.isArray(files) && files.length >= 1 && files.length <= 2, "Provide one or two GLBs");
  const raster = new Raster(lens, omit);
  for (const file of files) withGLB(file, (doc, accessor) => raster.add(doc, accessor));
  for (const id of raster.omit) check(raster.seen.has(id), "Unknown omitted ID: " + id);
  return raster.result();
}

function json(file) {
  return JSON.parse(fs.readFileSync(file, "utf8").replace(/^\uFEFF/, ""));
}

function main(args) {
  const [input, output, ...files] = args;
  const usage = "Usage: node tools/pick.cjs CAMERA.lens.json OUT.json FILE1.glb [FILE2.glb] [--omit OMIT.json]";
  let omit = [];
  if (files.length >= 3 && files.at(-2) === "--omit") omit = json(files.splice(-2)[1]);
  check(input && output && /\.json$/i.test(output) && [1,2].includes(files.length) &&
    files.every(f => /\.glb$/i.test(f)), usage);
  check(!fs.existsSync(output), "Choose a new output JSON path");
  const result = pick(json(input), files, omit);
  fs.mkdirSync(path.dirname(output), {recursive:true});
  fs.writeFileSync(output, JSON.stringify(result)+"\n", {flag:"wx"});
  console.log("PICK_OK", result.width, result.height, result.ids.length-1, "visible IDs");
}

module.exports = {pick, main};
if (require.main === module) {
  try {
    main(process.argv.slice(2));
  } catch (error) {
    console.error("pick:", error.message);
    process.exitCode = 1;
  }
}
