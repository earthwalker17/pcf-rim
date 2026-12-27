// SPDX-License-Identifier: MIT
"use strict";

// Run with node --test tests/inspect-proof.test.cjs. Everything fits in memory.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");
const renderer = require("../tools/inspect-render.js");
const proof = require("../tools/inspect-proof.js");
const {measure,render} = proof;

const front = [[1,0,0],[0,1,0],[0,0,1]];
const back = [[-1,0,0],[0,1,0],[0,0,-1]];
const left = [[0,0,-1],[0,1,0],[1,0,0]];
const top = [[1,0,0],[0,0,-1],[0,1,0]];
const half = [[-1,-1,0],[1,-1,0],[-1,1,0]];
const red = [1,.01,.01], blue = [.01,.01,1];

function primitive(points, {indices=null, normals=null, color=red, emission=[0,0,0]} = {}) {
  return {
    position:new Float32Array(points.flat()), indices,
    normal:normals && new Float32Array(normals.flat()),
    count:indices ? indices.length : points.length,
    mat:{name:"Paint",color,surface:[0,.8],emission},
  };
}

function part(parts, scale=[1,1,1], offset=[0,0,0]) {
  const [x,y,z] = scale;
  const transform = [x,0,0,0, 0,y,0,0, 0,0,z,0, ...offset,1];
  const normal = [1/x,0,0, 0,1/y,0, 0,0,1/z];
  return {row:{id:"plate"},mesh:{parts},transform,normal};
}

function plate() {
  return part([primitive([[-2,-1,0],[2,-1,0],[2,1,0],[-2,1,0]],
    {indices:new Uint16Array([0,1,2,0,2,3])})]);
}

function close(actual, expected) {
  assert.equal(actual.length, expected.length);
  actual.forEach((x,i) => assert.ok(Math.abs(x-expected[i]) < 1e-6,
    actual.join(",") + " != " + expected.join(",")));
}

function pixel(image, x, y) {
  const i = (y*image.width+x)*4;
  return Array.from(image.rgba.subarray(i,i+4));
}

const alpha = image => image.rgba.filter((_, i) => i%4 === 3);
const opaque = (image,x,y) => assert.equal(pixel(image,x,y)[3], 255);
const clear = (image,x,y) => assert.equal(pixel(image,x,y)[3], 0);

test("classic script and CommonJS both expose the CPU API without a DOM", () => {
  assert.equal(globalThis.PCFProof, proof);
  const context = {};
  vm.runInNewContext(fs.readFileSync(require.resolve("../tools/inspect-proof.js"), "utf8"), context);
  for (const name of ["measure","render"]) assert.equal(typeof context.PCFProof[name], "function");
});

test("spans use referenced vertices in installed coordinates, including oblique views", () => {
  const s = Math.SQRT1_2;
  const oblique = [[s,0,-s],[0,1,0],[s,0,s]];
  // The unused outlier and the empty corners of the projected box must not
  // enter the span. After scaling the three X-Z values are 0, 2 and 0.
  for (const Index of [Uint8Array,Uint16Array,Uint32Array]) {
    const points = [[0,0,0],[100,-300,30],[2,0,4],[1,2,4]];
    const obj = part([primitive(points,{indices:new Index([0,2,3])})], [2,3,.5], [5,-6,7]);
    close(measure(obj,front), [4,6]);
    close(measure(obj,left), [2,6]);
    close(measure(obj,top), [4,2]);
    close(measure(obj,oblique), [Math.SQRT2,6]);
    const image = render(obj,front,48,48);
    close(image.span, [4,6]);
    close([image.ppm], [.88*48/6]);
    opaque(image,24,30);
  }
});

test("auto fit uses the limiting dimension and a transparent, tightly packed RGBA buffer", () => {
  for (const [width,height,ppm] of [[64,48,14.08],[64,24,10.56]]) {
    const image = render(plate(),front,width,height);
    assert.equal(image.width,width);
    assert.equal(image.height,height);
    assert.ok(image.rgba instanceof Uint8ClampedArray);
    assert.equal(image.rgba.length,width*height*4);
    close(image.span,[4,2]);
    close([image.ppm],[ppm]);
    clear(image,0,0);
    clear(image,width-1,height-1);
    opaque(image,width/2-3,height/2);
  }
});

test("fixed scale stays centred, and triangles with all vertices offscreen can cover the frame", () => {
  const small = render(plate(),front,40,24,4);
  close([small.ppm,...small.span],[4,4,2]);
  opaque(small,13,9);
  opaque(small,26,14);
  for (const p of [[10,12],[29,12],[20,6],[20,17]]) clear(small,...p);
  const clipped = render(plate(),front,13,9,40);
  close([clipped.ppm,...clipped.span],[40,4,2]);
  for (const p of [[0,0],[12,0],[0,8],[12,8]]) opaque(clipped,...p);
});

test("right maps to increasing columns, up to decreasing rows, and either winding is visible", () => {
  const obj = part([primitive(half)]);
  const a = render(obj,front,32,32), b = render(obj,back,32,32);
  opaque(a,8,23);
  clear(a,23,8);
  opaque(b,23,23);
  clear(b,8,8);
  const reversed = part([primitive(half.slice().reverse())]);
  opaque(render(reversed,front,32,32),8,23);
  opaque(render(part([primitive(half)],[-1,1,1]),front,32,32),23,23);
});

test("intersecting surfaces resolve by interpolated eye depth in either draw order", () => {
  const slope = primitive([[-2,-2,-1],[2,-2,1],[0,2,0]],{color:red});
  const level = primitive([[-2,-2,0],[2,-2,0],[0,2,0]],{color:blue});
  for (const parts of [[slope,level],[level,slope]]) {
    // Looking from behind reverses both screen X and the winning depth.
    for (const view of [front,back]) {
      const image = render(part(parts),view,40,40,8);
      const a = pixel(image,13,28), b = pixel(image,26,28);
      assert.ok(a[2]>a[0] && b[0]>b[2], "blue at screen left, red at screen right");
      assert.equal(a[3],255);
      assert.equal(b[3],255);
    }
  }
});

test("indexed and non-indexed triangles share fit and coverage, including absent normals", () => {
  const first = primitive(half);
  delete first.normal;
  const second = primitive(half.map(([x,y,z]) => [x+4,y,z]), {color:blue});
  const pair = part([first,second]);
  const indexed = part([primitive(half.concat(half.map(([x,y,z]) => [x+4,y,z])),
    {indices:new Uint32Array([0,1,2,3,4,5])})]);
  const image = render(pair,front,60,24,8);
  close(image.span,[6,2]);
  assert.deepEqual(alpha(image),alpha(render(indexed,front,60,24,8)));
  opaque(image,10,16);
  opaque(image,42,16);
  clear(image,30,16);
});

test("vertex normals influence the finish and use the inverse transpose for unequal scales", () => {
  const face = [[-1,-1,0],[1,-1,0],[0,1,0]];
  const s = Math.SQRT1_2;
  const lit = primitive(face,{normals:face.map(() => [s,0,s])});
  const obj = part([lit],[2,1,.5]);
  const baked = face.map(([x,y,z]) => [x*2,y,z*.5]);
  const d = Math.hypot(.5,2);
  const transformed = part([primitive(baked,{normals:baked.map(() => [.5/d,0,2/d])})]);
  const flat = part([primitive(baked,{normals:baked.map(() => [0,0,1])})]);
  const image = render(obj,front,40,32);
  const a = pixel(image,20,16), b = pixel(render(transformed,front,40,32),20,16);
  assert.ok(a.every((c,i) => Math.abs(c-b[i]) <= 2), "baked and transformed normals agree");
  assert.notDeepEqual(image.rgba,render(flat,front,40,32).rgba);
});

test("emission is visible even with black base colour", () => {
  const lamp = part([primitive(half,{color:[0,0,0],emission:[0,.8,0]})]);
  const [r,g,b,a] = pixel(render(lamp,front,24,24),6,17);
  assert.ok(g>r && g>b);
  assert.equal(a,255);
});

test("point and edge-on projections are finite and clear", () => {
  const point = part([primitive([[1,2,3],[1,2,3],[1,2,3]])]);
  const dot = render(point,front,1,1);
  close([...dot.span,dot.ppm],[0,0,1]);
  clear(dot,0,0);
  for (const [view,span,ppm] of [[left,[0,2],.88*12/2],[top,[4,0],.88*16/4]]) {
    const line = render(plate(),view,16,12);
    close([...line.span,line.ppm],[...span,ppm]);
    assert.ok(alpha(line).every(a => a===0));
  }
});

test("invalid dimensions, scales and empty meshes are rejected before rendering", () => {
  const obj = plate();
  assert.throws(() => measure(part([]),front));
  for (const value of [0,-1,1.5,1537,Infinity,NaN,"12"]) {
    assert.throws(() => render(obj,front,value,8));
    assert.throws(() => render(obj,front,8,value));
  }
  for (const ppm of [0,-1,Infinity,NaN,"4"]) assert.throws(() => render(obj,front,8,8,ppm));
  assert.equal(render(obj,front,1536,1).rgba.length,1536*4);
});

// A translated mount rotates a nonuniformly scaled, shared tetrahedron.
// The fifth vertex is in the GLB bounds but unused by all triangles.
function fixture() {
  const data = Buffer.alloc(72);
  const xyz = [0,0,0, 2,0,0, 0,1,0, 0,0,5, 20,20,20];
  xyz.forEach((v,i) => data.writeFloatLE(v,i*4));
  data.set([0,2,1, 0,1,3, 0,3,2, 1,2,3],60);
  const s = Math.SQRT1_2;
  const doc = {
    asset:{version:"2.0"},scene:0,scenes:[{nodes:[0]}],
    nodes:[
      {extras:{pcf_id:"carrier"},children:[1,2],translation:[7,4,-2],
        rotation:[0,0,s,s],scale:[2,3,.5]},
      {extras:{pcf_id:"pad"},mesh:0},
      {extras:{pcf_id:"copy"},mesh:0,translation:[2,0,0],scale:[-.5,.5,.5]},
    ],
    buffers:[{byteLength:data.length}],
    bufferViews:[{buffer:0,byteLength:60},{buffer:0,byteOffset:60,byteLength:12}],
    accessors:[
      {bufferView:0,type:"VEC3",count:5,componentType:5126,min:[0,0,0],max:[20,20,20]},
      {bufferView:1,type:"SCALAR",count:12,componentType:5121},
    ],
    meshes:[{primitives:[{attributes:{POSITION:0},indices:1}]}],
  };
  const json = Buffer.from(JSON.stringify(doc));
  const start = 20+Math.ceil(json.length/4)*4;
  const glb = Buffer.alloc(start+8+data.length,32);
  glb.write("glTF");
  glb.writeUInt32LE(2,4);
  glb.writeUInt32LE(glb.length,8);
  glb.writeUInt32LE(start-20,12);
  glb.write("JSON",16);
  json.copy(glb,20);
  glb.writeUInt32LE(data.length,start);
  glb.write("BIN\0",start+4);
  data.copy(glb,start+8);
  return glb;
}

test("the viewer resolves six installed projections and individual shared instances without WebGL", () => {
  const view = renderer.create(null);
  assert.equal(view.available,false);
  const bytes = fixture(), original = Buffer.from(bytes);
  view.load(bytes);
  const expected = {front:[3,4],back:[3,4],left:[2.5,4],right:[2.5,4],top:[3,2.5]};
  for (const name of [...Object.keys(expected),"quarter"]) {
    const span = view.span("pad",name);
    if (expected[name]) close(span,expected[name]);
    assert.ok(span.every(n => Number.isFinite(n) && n>0));
    const copy = view.span("copy",name);
    // Mirroring the tetrahedron changes its oblique silhouette.
    if (name !== "quarter") close(copy,span.map(x => x*.5));
    close(view.proof("copy",name,32,32).span,copy);
    const image = view.proof("pad",name,43,37);
    close(image.span,span);
    close([image.ppm],[.88*Math.min(43/span[0],37/span[1])]);
    assert.ok(alpha(image).some(a => a>0));
  }
  assert.deepEqual(bytes,original);
  view.dispose();
});

test("proofs ignore the active selection, section and hidden set, and own their output", () => {
  const view = renderer.create(null);
  view.load(fixture());
  const image = view.proof("pad","front",32,32,5);
  const first = image.rgba.slice();
  assert.equal(image.ppm,5);
  image.rgba.fill(0);
  view.show({selected:"copy",only:true,hidden:["pad"],finish:"clay",section:{axis:0,level:1,side:1}});
  view.direction("back");
  assert.deepEqual(view.proof("pad","front",32,32,5).rgba,first);
  assert.ok(first.some(v => v>0));
  assert.deepEqual(view.members("carrier"),["pad","copy"]);
  view.dispose();
});

test("a proof requires a live viewer, exact mesh ID and known direction", () => {
  const view = renderer.create(null);
  assert.throws(() => view.span("pad","front"));
  view.load(fixture());
  for (const [id,name] of [["carrier","front"],["Pad","front"],["pad","unknown"]]) {
    assert.throws(() => view.span(id,name));
    assert.throws(() => view.proof(id,name,8,8));
  }
  view.dispose();
  assert.throws(() => view.proof("pad","front",8,8));
  assert.throws(() => view.span("pad","front"));
});
