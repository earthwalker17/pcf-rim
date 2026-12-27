// SPDX-License-Identifier: MIT
"use strict";

// Synthetic glTF world coordinates. This suite has no dependency on a renderer.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");
const section = require("../tools/inspect-section.js");
const {trace,svg} = section;

const identity = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
const cut = {axis:2, level:0, side:-1};

function prim(points, ids) {
  const position = new Float32Array(points.flat());
  const indices = ids ? new Uint16Array(ids) : null;
  return {position,indices,count:indices ? indices.length : points.length};
}

function item(id, parts, transform = identity) {
  const bounds = [[Infinity,Infinity,Infinity], [-Infinity,-Infinity,-Infinity]];
  for (const {position:p} of parts) {
    for (let i = 0; i < p.length; i += 3) {
      for (let j = 0; j < 3; j++) {
        const m = transform;
        const q = m[j]*p[i] + m[j+4]*p[i+1] + m[j+8]*p[i+2] + m[j+12];
        bounds[0][j] = Math.min(bounds[0][j], q);
        bounds[1][j] = Math.max(bounds[1][j], q);
      }
    }
  }
  return {row:{id,bounds}, mesh:{parts}, transform};
}

function sample(id = "one") {
  return item(id, [prim([[0,0,-1],[4,0,1],[0,2,1]])]);
}

test("classic script and CommonJS support without DOM, graphics or a file reader", () => {
  assert.equal(globalThis.PCFSection, section);
  const context = {};
  vm.runInNewContext(fs.readFileSync(require.resolve("../tools/inspect-section.js"), "utf8"), context);
  const result = context.PCFSection.trace([sample()], cut);
  assert.equal(context.PCFSection.svg(result), svg(trace([sample()], cut)));
  assert.equal(JSON.stringify(result), JSON.stringify(trace([sample()], cut)));
});

test("the right and up axes look from the discarded side of each plane", () => {
  const cases = [
    [0, 1,"+Z","+Y",[3,2,6,4]], [0,-1,"-Z","+Y",[-6,4,-3,2]],
    [1, 1,"+X","+Z",[1,3,5,6]], [1,-1,"+X","-Z",[1,-3,5,-6]],
    [2, 1,"-X","+Y",[-5,4,-1,2]], [2,-1,"+X","+Y",[1,2,5,4]],
  ];
  for (const [axis,side,right,up,expected] of cases) {
    const a = [1,2,3], b = [5,4,6];
    a[axis] = b[axis] = 9;
    const obj = item("flat", [prim([a,b,[0,0,0]])]);
    const result = trace([obj], {axis,side,level:9});
    assert.deepEqual(result, {axis,side,level:9,right,up,segments:1,
      parts:[{id:"flat", segments:[expected]}]});
  }
});

test("crossing triangles, a vertex on the plane and isolated contacts", () => {
  const on = item("vertex", [prim([[2,3,0],[0,1,-1],[1,1,3]])]);
  const point = item("point", [prim([[3,0,0],[1,0,2],[0,0,1]])]);
  const zero = item("zero", [prim([[1,2,0],[1,2,0],[1,0,-1]])]);
  const line = item("line", [prim([[1,1,0],[2,2,0],[4,4,0]])]);
  const result = trace([sample(),on,point,zero,line],cut);
  assert.deepEqual(result.parts, [
    {id:"one",segments:[[0,1,2,0]]},
    {id:"vertex",segments:[[.25,1,2,3]]},
  ]);
  assert.equal(result.segments, 2);
});

test("coplanar rims survive across primitives and enclose an empty centre", () => {
  const p = [[-2,-2,0],[2,-2,0],[2,2,0],[-2,2,0],[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]];
  const parts = [];
  for (let i = 0; i < 4; i++) {
    const k = (i+1)%4;
    parts.push(prim(p,[i,k,k+4]), prim([p[i],p[i+4],p[k+4]]));
  }
  parts.push(prim(p,[5,1,0]), prim(p,[0,1,5])); // Reversed and coincident copies.
  const result = trace([item("ring",parts)],cut);
  assert.equal(result.segments,8);
  const segments = result.parts[0].segments;
  for (const r of [1,2]) {
    for (const t of [-r,r]) {
      assert.ok(segments.some(([x,y,u,v]) => x === t && u === t && y === -r && v === r));
      assert.ok(segments.some(([x,y,u,v]) => x === -r && u === r && y === t && v === t));
    }
  }
  const output = svg(result);
  const path = output.match(/<g data-part="ring">.*?<path d="([^"]+)"/)[1];
  assert.equal(path.split("M").length-1, 8);
  assert.doesNotMatch(path, /Z/i);
});

test("deduplicate matching intersections and whole plane edges only inside one part", () => {
  const points = [[1,1,-3],[-4,2,1],[5,3,2]];
  const parts = [prim(points),prim(points.slice().reverse()),prim(points,[1,0,2])];
  parts.push(prim([[1,2,0],[3,4,0],[0,0,2]]),prim([[3,4,0],[1,2,0],[0,0,-1]]));
  const a = item("a",parts), b = {...a,row:{...a.row,id:"b"}};
  const result = trace([a,b],cut);
  assert.equal(result.segments,4);
  assert.deepEqual(result.parts[0].segments, result.parts[1].segments);
  assert.deepEqual(result.parts[0].segments[1], [1,2,3,4]);
});

test("shared meshes retain identity under translated, scaled and reflected transforms", () => {
  const parts = [prim([[-1,0,-1],[1,0,-1],[0,1,1]], [0,1,2])];
  const m = [0,2,0,0, 3,0,0,0, 0,0,4,0, 7,9,11,1];
  const copy = new Float64Array(m);
  copy[12] = 17;
  const a = item("first",parts,m), b = item("second",parts,copy);
  b.mesh = a.mesh;
  for (const Indices of [Uint8Array, Uint16Array, Uint32Array]) {
    parts[0].indices = new Indices([0,1,2]);
    const before = JSON.stringify([a,b]);
    assert.deepEqual(trace([a,b],{...cut,level:11}).parts, [
      {id:"first",segments:[[8.5,8,8.5,10]]},
      {id:"second",segments:[[18.5,8,18.5,10]]},
    ]);
    assert.equal(JSON.stringify([a,b]),before);
  }
});

test("a translated sheet at the exact bound retains its three edges", () => {
  const z = Math.fround(.123456789);
  const m = identity.slice();
  m[10] = .01;
  m[14] = 1;
  const sheet = item("stop", [prim([[0,0,z],[1,0,z],[0,1,z]])], m);
  const level = sheet.row.bounds[0][2];
  assert.equal(trace([sheet], {...cut,level}).segments,3);
  assert.equal(trace([sheet], {...cut,level:level+Number.EPSILON}).segments,0);
});

test("small local features survive large axis translations without welding", () => {
  const m = identity.slice();
  m[14] = 1e10;
  const parts = [prim([[0,0,-1e-8],[1,0,1e-8],[0,2e-8,1e-8]])];
  const result = trace([item("fine",parts,m)],{...cut,level:1e10});
  const [x,y,u,v] = result.parts[0].segments[0];
  assert.equal(x,0);
  assert.equal(u,.5);
  assert.ok(Math.abs(y-1e-8)<1e-14);
  assert.equal(v,0);
});

test("in-plane stretch cannot move the cut through a thin normal axis", () => {
  const m = [1e12,0,0,0, 0,1,0,0, 0,0,1e-6,0, 0,0,0,1];
  const plate = item("wide",sample().mesh.parts,m);
  assert.deepEqual(trace([plate],cut).parts[0].segments, [[0,1,2e12,0]]);
  const points = prim([[1,0,0],[2,0,0],[2,1,0]]);
  const large = item("translated",[points],identity);
  const c = Math.cos(Math.PI/2);
  const rotated = item("rotated",[points],[c,0,-1,0, 0,1,0,0, 1,0,c,0, 0,0,0,1]);
  assert.equal(trace([rotated],{...cut,axis:0}).segments, trace([large],cut).segments);
});

test("world bounds reject distant objects before visiting their primitives", () => {
  const far = sample("far");
  far.row.bounds = [[4,4,4],[8,8,8]];
  far.mesh = {get parts() { throw new Error("Unexpected primitive access"); }};
  const result = trace([far],cut);
  assert.deepEqual(result.parts,[]);
  assert.equal(result.segments,0);
  assert.deepEqual(result,trace([],cut));
  assert.throws(() => svg(result), /nonempty/);
});

test("malformed cuts, object records, triangles and nonfinite inputs fail", () => {
  for (const props of [{axis:3},{axis:-1},{axis:"2"},{axis:.5},{level:NaN},
    {level:Infinity},{level:"0"},{side:true},{side:0},{side:-3}]) {
    assert.throws(() => trace([],{...cut,...props}));
  }
  assert.throws(() => trace([sample(),sample()],cut), /duplicate/);
  for (const alter of [
    a => a.row.bounds[0][0] = 10,
    a => a.row.bounds[0][0] = NaN,
    a => a.row.id = "",
    a => a.row.id = "\u0000",
    a => a.transform = Array(16).fill(0),
    a => a.transform = [...identity.slice(0,15),2],
    a => a.mesh.parts = [],
    a => a.mesh.parts[0].position[0] = Infinity,
    a => a.mesh.parts[0].position = ["0",0,1,0,0,2,0,0,3],
    a => a.mesh.parts[0].position = [0,1,0],
    a => a.mesh.parts[0].count = 6,
    a => a.mesh.parts[0].indices = [0,1,3],
    a => a.mesh.parts[0].indices = [0,-1,2],
    a => a.mesh.parts[0].indices = [0,.5,2],
  ]) {
    const a = sample();
    alter(a);
    assert.throws(() => trace([a],cut));
  }
});

test("a metric drawing preserves equal scale, orientation and the selected layer", () => {
  const data = trace([sample("active"),sample("other")],cut);
  const before = JSON.stringify(data);
  const out = svg(JSON.parse(before),"active");
  assert.equal(JSON.stringify(data),before);
  assert.ok(out.indexOf('data-part="active"') > out.indexOf('data-part="other"'));
  assert.match(out, /<g data-part="active"><title>active<\/title><path .*?stroke="#ffb365"/);
  assert.match(out, /<g data-part="other"><title>other<\/title><path .*?stroke="#8ecce6"/);
  assert.match(out, /Section at Z = 0 m, viewed from \+Z/);
  assert.match(out, /SCALE +[.0-9]+ m/);
  const ppm = Number(out.match(/data-scale-px-per-m="([^"]+)"/)[1]);
  const path = out.match(/<g data-part="active">.*?<path d="M([^"]+)"/)[1];
  const [x,y,u,v] = path.split(/[ L]/).map(Number);
  assert.equal(u-x,2*ppm);
  assert.equal(v-y,ppm); // Drawing Y points down.
  assert.doesNotMatch(out,/NaN|Infinity/);
});

test("part identifiers cannot create executable or external SVG content", () => {
  const id = '\"><script>alert(1)</script><image href="local"/>&\'';
  const out = svg(trace([sample(id)],cut),id);
  assert.match(out,/data-part="&quot;&gt;&lt;script&gt;/);
  assert.match(out,/&amp;&apos;/);
  assert.doesNotMatch(out, /<script|<image|<foreignObject|<style|<use\b|\son\w+="|url\(/i);
});

test("reject inconsistent counts, malformed JSON and oversized segment lists", () => {
  const data = trace([sample()],cut);
  assert.throws(() => svg({...data,segments:2}));
  assert.throws(() => svg({...data,segments:65537}));
  assert.throws(() => svg({...data,right:"-X"}));
  assert.throws(() => svg(data,{}));
  for (const bad of [[0,0,0,0],[1,2,3],[1,2,3,Infinity],[0,0,1,'0"/>']]) {
    assert.throws(() => svg({...data, parts:[{id:"x",segments:[bad]}]}));
  }
});
