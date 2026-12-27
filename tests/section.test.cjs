// SPDX-License-Identifier: MIT
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {spawnSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const cli = require.resolve("../tools/section.cjs");
const {argumentsFor,cut} = require(cli);

// A shared triangle, a translated mount and a second, unrelated mount.
function model(sheet = undefined) {
  const part = (id, extra = {}) => ({extras:{pcf_id:id}, ...extra});
  const data = Buffer.alloc(36);
  [-1,-1,0, 1,1,0, 1,-1,1].forEach((v,i) => data.writeFloatLE(v,4*i));
  if (sheet !== undefined) {
    for (const offset of [8,20,32]) data.writeFloatLE(sheet,offset);
  }
  const json = Buffer.from(JSON.stringify({
    asset:{version:"2.0"}, scenes:[{nodes:[0,3]}],
    nodes:[
      part("carrier",{children:[1,2],translation:[-1.123456789012,0,0]}),
      part("thin",{mesh:0}),
      part("offset",{mesh:0,translation:[0,0,2]}),
      part("carrier.outside",{mesh:0,translation:[-1,0,sheet === undefined ? 4 : -1]}),
    ],
    meshes:[{primitives:[{attributes:{POSITION:0}}]}],
    buffers:[{byteLength:data.length}], bufferViews:[{buffer:0,byteLength:data.length}],
    accessors:[{type:"VEC3",bufferView:0,count:3,componentType:5126}],
  }));
  const end = 20 + 4*Math.ceil(json.length/4);
  const file = Buffer.alloc(end + 8 + data.length,32);
  file.write("glTF");
  file.writeUInt32LE(2,4);
  file.writeUInt32LE(file.length,8);
  file.writeUInt32LE(end-20,12);
  file.write("JSON",16);
  json.copy(file,20);
  file.writeUInt32LE(data.length,end);
  file.write("BIN\0",end+4);
  data.copy(file,end+8);
  return file;
}

const args = (...options) => argumentsFor(["input.glb","new",...options]);
const request = (...options) => cut(model(),args("--axis","x",...options));

test("the centre uses scene bounds and the branch follows nodes, including a mesh root", () => {
  const {result,svg} = request("--branch","carrier","--through","offset");
  assert.equal(result.level,(-1.123456789012 - 1) + 1);
  assert.deepEqual(result.parts.map(p => p.id),["thin","offset"]);
  assert.deepEqual([result.axis,result.side,result.right,result.up],[0,-1,"-Z","+Y"]);
  assert.match(svg,/data-part="offset".*stroke="#ffb365"/);
  const single = request("--branch","offset","--through","offset","--keep","high").result;
  assert.equal(single.segments,1);
  assert.equal(single.right,"+Z");
  assert.equal(single.parts[0].segments[0][0] >= 2,true);
  assert.equal(single.level,result.level);
});

test("through retains an exact sheet coordinate between two other meshes", () => {
  const z = Math.fround(.123456789);
  const {result} = cut(model(z), args("--axis","Z","--through","thin"));
  assert.equal(result.level,z);
  assert.deepEqual(result.parts.map(p => p.id),["thin"]);
  assert.equal(result.segments,3);
});

test("explicit levels and highlights retain the underlying segment data", () => {
  const a = request("--at","-1.25e+0");
  const b = request("--at","-1.25","--highlight","thin");
  assert.equal(a.result.parts.length,3);
  assert.deepEqual(a.result,b.result);
  assert.notEqual(a.svg,b.svg);
  assert.match(a.svg,/RETAINED HALF-SPACE/);
  assert.match(b.svg,/data-part="thin".*stroke="#ffb365"/);
});

test("malformed or ambiguous options are rejected", () => {
  for (const bad of ["", "0x10", "1.3mm", "Infinity", "NaN", "1e500", " ", "+"]) {
    assert.throws(() => args("--axis","Y","--at",bad));
  }
  for (const extra of [["--axis","y"],["--through","thin"],["--keep","left"],
                       ["--x","1"],["--branch"],["--branch","--keep"]]) {
    assert.throws(() => args("--axis","Y","--at","1",...extra));
  }
  assert.throws(() => args("--axis","X"));
  assert.throws(() => args("--at","1"));
  assert.throws(() => args("--axis","XY","--at","1"));
});

test("empty planes, unknown branches and absent highlights fail before saving", () => {
  assert.throws(() => request("--through","unknown"), /visible mesh/);
  assert.throws(() => request("--branch","carrier","--through","carrier.outside"), /visible mesh/);
  assert.throws(() => request("--through","carrier"), /visible mesh/);
  assert.throws(() => request("--at","-1","--branch","unknown"), /Unknown node/);
  assert.throws(() => request("--at","555"), /No section/);
  assert.throws(() => request("--at","-1","--branch","offset","--highlight","thin"), /highlighted/);
});

test("a fresh directory contains both reproducible files and cannot be reused", t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(),"pcf-cut-"));
  t.after(() => fs.rmSync(root,{recursive:true,force:true}));
  const file = path.join(root,"pair.glb");
  const out = path.join(root,"with spaces");
  const bytes = model();
  fs.writeFileSync(file,bytes);
  const invoke = level => spawnSync(process.execPath,
    [cli,file,out,"--axis","X","--at",level],{encoding:"utf8"});
  assert.match(invoke("99").stderr,/No section/);
  assert.equal(fs.existsSync(out),false);
  const status = invoke("-1");
  assert.equal(status.status,0,status.stderr);
  assert.match(invoke("-1.5").stderr,/new output directory/);
  assert.deepEqual(fs.readdirSync(out).sort(),["section.json","section.svg"]);
  const expected = request("--at","-1");
  assert.equal(fs.readFileSync(path.join(out,"section.json"),"utf8"),JSON.stringify(expected.result)+"\n");
  assert.equal(fs.readFileSync(path.join(out,"section.svg"),"utf8"),expected.svg);
  assert.deepEqual(fs.readFileSync(file),bytes);
});
