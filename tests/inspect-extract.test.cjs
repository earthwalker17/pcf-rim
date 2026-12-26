// SPDX-License-Identifier: MIT
"use strict";

// Run with node --test tests/inspect-extract.test.cjs. All triangles are synthetic.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");
const api = require("../tools/inspect-extract.js");
const {one} = api;

const I = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
const mount = [0,1,0,0, -1,0,0,0, 0,0,1,0, 10,20,30,1];
const local = [2,0,0,0, 0,1,0,0, 0,0,1,0, 2,3,4,1];
const world = [0,2,0,0, -1,0,0,0, 0,0,1,0, 7,22,34,1];
const emission = "KHR_materials_emissive_strength";
const points = z => [[-1,0,z],[1,0,z],[0,1,z]];

function encode(doc, binary) {
  const bytes = Buffer.from(JSON.stringify(doc));
  const size = Math.ceil(bytes.length/4)*4;
  const result = Buffer.alloc(28+size+binary.length, 32);
  [0x46546c67,2,result.length,size,0x4e4f534a].forEach((v,i) => result.writeUInt32LE(v,4*i));
  bytes.copy(result,20);
  result.writeUInt32LE(binary.length,20+size);
  result.writeUInt32LE(0x004e4942,24+size);
  binary.copy(result,28+size);
  return result.buffer;
}

function decode(glb) {
  const raw = Buffer.from(glb);
  const size = raw.readUInt32LE(12);
  assert.equal(raw.readUInt32LE(8),raw.length);
  assert.equal(raw.readUInt32LE(20+size),raw.length-28-size);
  assert.equal(raw.length%4,0);
  const doc = JSON.parse(raw.toString("utf8",20,20+size));
  const bin = raw.subarray(28+size);
  assert.equal(doc.buffers[0].byteLength,bin.length);
  return {doc,bin};
}

// Two copies share a two-material mesh. The selected one also has a mesh child.
// The two primitives reuse normals. A third, unrelated triangle shares the
// second position view, so copying entire views would leak unrelated bytes.
function fixture(mutate = () => {}, indexBytes = 2) {
  const bin = Buffer.alloc(196,0xdd);
  const vertex = (p,v) => v.forEach((n,j) => bin.writeFloatLE(n,p+j*4));
  for (let i=0; i<3; i++) {
    vertex(12+32*i,points(0)[i]);
    vertex(24+32*i,[0,0,1]);
    vertex(104+12*i,points(8)[i]);
    vertex(140+12*i,points(2)[i]);
    bin.writeUIntLE(i,176+indexBytes*(i+1),indexBytes);
  }
  const pos = (bufferView,byteOffset,z) => ({
    type:"VEC3",componentType:5126,count:3,bufferView,byteOffset,min:[-1,0,z],max:[1,1,z],
  });
  const extras = (pcf_id,pcf_parent) => ({pcf_id,pcf_parent,pcf_evidence:"example"});
  const doc = {
    asset:{version:"2.0"}, scene:0, scenes:[{nodes:[2]}], extensionsUsed:[emission],
    buffers:[{byteLength:bin.length}],
    bufferViews:[
      {buffer:0,byteOffset:8,byteLength:96,byteStride:32},
      {buffer:0,byteOffset:104,byteLength:72},
      {buffer:0,byteOffset:176,byteLength:4*indexBytes},
    ],
    accessors:[
      pos(1,0,8),pos(0,4,0),pos(1,36,2),
      {type:"VEC3",componentType:5126,count:3,bufferView:0,byteOffset:16},
      {type:"SCALAR",componentType:({1:5121,2:5123,4:5125})[indexBytes],
        count:3,bufferView:2,byteOffset:indexBytes},
    ],
    materials:[
      {name:"other"}, {name:"paint",pbrMetallicRoughness:{metallicFactor:0.35}},
      {name:"café",extensions:{[emission]:{emissiveStrength:1.5}},emissiveFactor:[1,0,0]},
    ],
    meshes:[
      {primitives:[{attributes:{POSITION:0},material:0}]},
      {name:"pair",primitives:[
        {attributes:{POSITION:1,NORMAL:3},indices:4,material:2},
        {attributes:{POSITION:2,NORMAL:3},mode:4,material:1},
      ]},
    ],
    nodes:[
      {name:"copy",extras:extras("piece","fixture"),mesh:1,matrix:[...local],children:[3]},
      {name:"copy",extras:extras("twin","fixture"),mesh:1},
      {extras:extras("fixture",""),translation:[10,20,30],children:[1,0],
        rotation:[0,0,Math.SQRT1_2,Math.SQRT1_2]},
      {extras:extras("stud","piece"),mesh:0},
    ],
  };
  const row = (id,parent,matrix,absolute,materials) => ({
    id,parent,materials,kind:materials.length ? "part" : "group",evidence:"example",
    local:[...matrix],world:[...absolute],
  });
  const manifest = {schema_version:1,units:"m",basis:"glTF",parts:[
    row("stud","piece",I,world,["other"]),
    {...row("piece","fixture",local,world,["paint","café"]),bounds:[[6,20,34],[7,24,36]],
      contact_points:[[6,22,34]],notes:{tag:"keep"}},
    row("fixture",null,mount,mount,[]),
    row("twin","fixture",I,mount,["paint","café"]),
  ]};
  mutate(doc,manifest.parts,bin);
  return [encode(doc,bin),manifest];
}

test("the classic script and CommonJS expose only the synchronous one method", () => {
  assert.strictEqual(globalThis.PCFExtract,api);
  assert.deepEqual(Object.keys(api),["one"]);
  const browser = {TextEncoder,TextDecoder};
  vm.runInNewContext(fs.readFileSync(require.resolve("../tools/inspect-extract.js"),"utf8"),browser);
  const args = fixture();
  const result = browser.PCFExtract.one(...args,"piece");
  assert.deepEqual(Buffer.from(result.glb),Buffer.from(one(...args,"piece").glb));
  assert.equal(result.manifest.parts[0].id,"piece");
});

test("isolate one node, keep its mounting record and express bounds and contacts locally", () => {
  const [glb,manifest] = fixture();
  const snapshot = JSON.stringify(manifest), bytes = glb.slice(0);
  const result = one(glb,manifest,"piece");
  assert.ok(result.glb instanceof ArrayBuffer);
  const {doc} = decode(result.glb);
  assert.deepEqual(doc.scenes,[{nodes:[0]}]);
  assert.deepEqual(doc.nodes,[{name:"copy",mesh:0,extras:decode(glb).doc.nodes[0].extras}]);
  assert.equal(doc.meshes.length,1);
  assert.equal(doc.meshes[0].name,"pair");
  assert.deepEqual(result.manifest.parts,[{
    ...manifest.parts[1],parent:null,installed_parent:"fixture",installed_world:world,
    local:I,world:I,bounds:[[-1,0,0],[1,1,2]],contact_points:[[0,1,0]],
  }]);
  const again = one(result.glb,result.manifest,"piece");
  assert.deepEqual(again,result);
  result.manifest.parts[0].notes.tag = "new";
  result.manifest.parts[0].installed_world[0] = 99;
  assert.equal(JSON.stringify(manifest),snapshot);
  assert.deepEqual(glb,bytes);
});

for (const width of [1,2,4]) {
  test("exact primitive bytes, shared fields and " + (8*width) + "-bit indices", () => {
    const [source,m] = fixture(undefined,width);
    const before = decode(source);
    const {doc,bin} = decode(one(source,m,"piece").glb);
    const primitives = doc.meshes[0].primitives;
    assert.equal(primitives.length,2);
    assert.equal(doc.accessors.length,4);
    assert.equal(doc.bufferViews.length,4);
    assert.equal(primitives[0].attributes.NORMAL,primitives[1].attributes.NORMAL);
    assert.ok(!("indices" in primitives[1]));
    assert.deepEqual(doc.materials,[before.doc.materials[2],before.doc.materials[1]]);
    assert.deepEqual(doc.extensionsUsed,[emission]);
    assert.deepEqual(primitives.map(p => p.material),[0,1]);
    function data(index) {
      const a = doc.accessors[index], view = doc.bufferViews[a.bufferView];
      assert.equal(view.byteOffset%4,0);
      return bin.subarray(view.byteOffset,view.byteOffset+view.byteLength);
    }
    const stream = off => Buffer.concat([0,32,64].map(i => before.bin.subarray(i+off,i+off+12)));
    assert.deepEqual(data(primitives[0].attributes.POSITION),stream(12));
    assert.deepEqual(data(primitives[0].attributes.NORMAL),stream(24));
    assert.deepEqual(data(primitives[0].indices),before.bin.subarray(176+width,176+4*width));
    assert.deepEqual(data(primitives[1].attributes.POSITION),before.bin.subarray(140,176));
    assert.ok(!bin.includes(0xdd));
    assert.equal(bin.length,108+Math.ceil(3*width/4)*4);
  });
}

test("select a child without carrying over its parent's geometry or extensions", () => {
  const result = one(...fixture(),"stud");
  const {doc,bin} = decode(result.glb);
  assert.deepEqual(doc.materials,[{name:"other"}]);
  assert.ok(!("extensionsUsed" in doc));
  assert.equal(bin.length,36);
  assert.deepEqual(result.manifest.parts[0].installed_world,world);
  assert.deepEqual(result.manifest.parts[0].bounds,[[-1,0,8],[1,1,8]]);
  assert.deepEqual(one(...fixture(),"twin").manifest.parts[0].installed_world,mount);
});

test("a detached module preserves its original mount and parent outside the file", () => {
  const input = fixture((d,rows) => {
    for (const r of rows) {
      r.installed_world = r.world;
      r.installed_parent = r.parent;
      r.world = [...(["piece","stud"].includes(r.id) ? local : I)];
    }
    rows[2].local = [...I];
    rows[2].installed_parent = "base";
    rows[1].bounds = [[0,3,4],[4,4,6]];
    rows[1].contact_points = [[2,4,4]];
    d.nodes[2] = {extras:{pcf_id:"fixture",pcf_parent:"base"},children:[1,0]};
  });
  assert.deepEqual(one(...input,"piece"),one(...fixture(),"piece"));
});

test("an installed scene root remains parentless after extraction", () => {
  const input = fixture((d,rows) => {
    d.nodes[2].mesh = 0;
    rows[2].kind = "part";
    rows[2].materials = ["other"];
    rows[2].installed_parent = null;
    rows[2].installed_world = [...mount];
  });
  const {glb,manifest} = one(...input,"fixture");
  assert.equal(manifest.parts[0].installed_parent,null);
  assert.deepEqual(manifest.parts[0].installed_world,mount);
  assert.deepEqual(manifest.parts[0].bounds,[[-1,0,8],[1,1,8]]);
  assert.deepEqual(Object.keys(decode(glb).doc.nodes[0]).sort(),["extras","mesh"]);
});

test("missing sidecars, malformed containers, groups and unknown IDs fail", () => {
  const [glb,m] = fixture();
  for (const id of [undefined,null,"","fixture","copy","missing"]) {
    assert.throws(() => one(glb,m,id),/mesh ID/);
  }
  for (const bad of [null,{},m.parts,{...m,units:"cm"},{...m,basis:"other"},
    {...m,schema_version:2},{...m,parts:m.parts.slice(1)}]) {
    assert.throws(() => one(glb,bad,"piece"),/manifest/);
  }
  for (const bad of [new Uint8Array(glb),null,glb.slice(1),glb.slice(0,24)]) {
    assert.throws(() => one(bad,m,"piece"),/GLB/);
  }
  for (const offset of [0,4,8,12,16,20+new DataView(glb).getUint32(12,true)]) {
    const bad = glb.slice(0);
    new DataView(bad).setUint32(offset,0xffffffff,true);
    assert.throws(() => one(bad,m,"piece"),/GLB|BIN/);
  }
});

test("check the complete pair, including sibling metadata and graph integrity", () => {
  for (const mutate of [
    (d,r) => { r[3].id = "wrong"; },
    (d,r) => { r[3].id = "piece"; },
    (d,r) => { r[3].parent = "stud"; },
    (d,r) => { r[0].materials = ["paint"]; },
    (d,r) => { r[3].world[12]++; },
    (d,r) => { r[3].local[5]++; },
    (d,r) => { r[3].installed_world = I; },
    (d,r) => { r[1].installed_parent = "other"; },
    (d,r) => { r[1].bounds[0][0]++; },
    (d,r) => { r[1].evidence = "inferred"; },
    (d,r) => { r[1].kind = "batch"; },
    d => { d.nodes[2].children = [0]; },
    d => { d.nodes[2].children.push(0); },
    d => { d.nodes[3].children = [2]; },
    d => { d.nodes[2].rotation[0] = 1; },
    d => { d.nodes[0].translation = [0,0,0]; },
  ]) assert.throws(() => one(...fixture(mutate),"piece"));
});

test("reject external, textured, animated and unsupported compressed resources", () => {
  for (const mutate of [
    d => { d.buffers[0].uri = "other.bin"; },
    d => { d.images = [{uri:"image.png"}]; },
    d => { d.materials[1].pbrMetallicRoughness.baseColorTexture = {index:0}; },
    d => { d.extensionsRequired = ["KHR_draco_mesh_compression"]; },
    d => { d.nodes[3].extensions = {EXT_mesh_gpu_instancing:{}}; },
    d => { d.animations = [{}]; },
    d => { d.nodes[1].skin = 0; },
    d => { d.meshes[1].weights = [1]; },
    d => { d.meshes[0].primitives[0].targets = [{POSITION:0}]; },
    d => { d.meshes[0].primitives[0].mode = 1; },
    d => { d.meshes[1].primitives[0].attributes.JOINTS_0 = 0; },
    d => { d.accessors[3].sparse = {}; },
  ]) assert.throws(() => one(...fixture(mutate),"piece"));
});

test("reject invalid material parameters without changing a valid required extension", () => {
  const required = fixture(d => { d.extensionsRequired = [emission]; });
  assert.deepEqual(decode(one(...required,"piece").glb).doc.extensionsRequired,[emission]);
  assert.ok(!("extensionsRequired" in decode(one(...required,"stud").glb).doc));
  for (const mutate of [
    d => { d.materials[1].pbrMetallicRoughness.metallicFactor = 1.01; },
    d => { d.materials[1].alphaMode = "unknown"; },
    d => { d.materials[2].emissiveFactor = [0,-1,0]; },
    d => { d.materials[2].extensions[emission].emissiveStrength = -1; },
  ]) assert.throws(() => one(...fixture(mutate),"piece"),/material/);
});

test("detect out-of-range streams, non-finite vertices, false extrema and bad indices", () => {
  for (const mutate of [
    d => { d.buffers[0].byteLength += 4; },
    d => { d.bufferViews[0].byteStride = 8; },
    d => { d.bufferViews[1].byteLength = 71; },
    d => { d.accessors[3].count = 2; },
    d => { d.accessors[1].byteOffset = 5; },
    d => { d.accessors[4].normalized = true; },
    (d,r,bin) => { bin.writeFloatLE(NaN,24); },
    (d,r,bin) => { bin.writeFloatLE(-5,12); },
    (d,r,bin) => { bin.writeUInt16LE(3,178); },
  ]) assert.throws(() => one(...fixture(mutate),"piece"));
});
