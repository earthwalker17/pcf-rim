// SPDX-License-Identifier: MIT
"use strict";

// Run with node --test tests/inspect-extract.test.cjs. All triangles are synthetic.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");
const api = require("../tools/inspect-extract.js");
const {one,branch,visible} = api;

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

test("the classic script and CommonJS expose the same synchronous extraction methods", () => {
  assert.strictEqual(globalThis.PCFExtract,api);
  assert.deepEqual(Object.keys(api).sort(),["branch","inspect","one","visible"]);
  const browser = {TextEncoder,TextDecoder};
  vm.runInNewContext(fs.readFileSync(require.resolve("../tools/inspect-extract.js"),"utf8"),browser);
  const args = fixture();
  const result = browser.PCFExtract.one(...args,"piece");
  assert.deepEqual(Buffer.from(result.glb),Buffer.from(one(...args,"piece").glb));
  assert.equal(result.manifest.parts[0].id,"piece");
  const tree = browser.PCFExtract.branch(...args,"piece");
  assert.deepEqual(Buffer.from(tree.glb),Buffer.from(branch(...args,"piece").glb));
  assert.equal(tree.manifest.parts.length,2);
  const view = browser.PCFExtract.visible(...args,["stud","twin"]);
  assert.deepEqual(Buffer.from(view.glb),Buffer.from(visible(...args,["twin","stud"]).glb));
  assert.equal(view.manifest.parts.length,4);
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

test("reject external, dangling texture, animated and unsupported compressed resources", () => {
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

// A rotated, translated stud under a scaled mesh. Its two accessors for
// normals and indices are shared across distinct meshes, not just nodes.
const studLocal = [0,1,0,0, -2,0,0,0, 0,0,1,0, 1,2,-1,1];
const studWorld = [-1,0,0,0, 0,-4,0,0, 0,0,1,0, 5,24,33,1];
function assembly() {
  return fixture((doc,rows) => {
    Object.assign(doc.nodes[3],{
      translation:[1,2,-1],scale:[1,2,1],rotation:[0,0,Math.SQRT1_2,Math.SQRT1_2],
    });
    const p = doc.meshes[0].primitives[0];
    p.attributes.NORMAL = 3;
    p.indices = 4;
    Object.assign(rows[0],{
      local:[...studLocal],world:[...studWorld],bounds:[[4,20,41],[6,24,41]],
      role:"sole",support_group:"pad",contact_points:[[6,24,41],[5,20,41],[4,24,41]],
    });
    rows[2].bounds = [[4,19,30],[10,24,41]];
    doc.extensionsRequired = [emission];
  });
}

// Check the actual scene hierarchy independently of manifest or node ordering.
function inspectBranch({glb,manifest},root,parents) {
  assert.ok(glb instanceof ArrayBuffer);
  const {doc,bin} = decode(glb);
  const key = i => doc.nodes[i].extras.pcf_id;
  assert.deepEqual(doc.scenes[0].nodes.map(key),[root]);
  const ids = Object.keys(parents).sort();
  assert.deepEqual(doc.nodes.map((_,i) => key(i)).sort(),ids);
  assert.deepEqual(manifest.parts.map(row => row.id).sort(),ids);
  const rows = Object.fromEntries(manifest.parts.map(row => [row.id,row]));
  const nodes = Object.fromEntries(doc.nodes.map(node => [node.extras.pcf_id,node]));
  for (const id of ids) {
    assert.equal(rows[id].parent,parents[id]);
    assert.deepEqual((nodes[id].children ?? []).map(key).sort(),ids.filter(k => parents[k] === id));
    assert.equal(nodes[id].extras.pcf_parent,rows[id].installed_parent ?? "");
  }
  assert.deepEqual(rows[root].world,I);
  assert.deepEqual(rows[root].local,I);
  return {rows,nodes,doc,bin};
}

test("a group keeps shared mesh data, child frames, original mounts and subtree bounds", () => {
  const [glb,m] = assembly();
  const before = glb.slice(0), snapshot = JSON.stringify(m);
  const result = branch(glb,m,"fixture");
  const {rows,nodes,doc,bin} = inspectBranch(result,"fixture",{
    fixture:null,piece:"fixture",twin:"fixture",stud:"piece",
  });
  for (const original of m.parts) {
    const r = rows[original.id];
    assert.equal(r.installed_parent,original.parent);
    assert.deepEqual(r.installed_world,original.world);
    if (r.id !== "fixture") assert.deepEqual(r.local,original.local);
  }
  assert.deepEqual(rows.piece.world,local);
  assert.deepEqual(rows.stud.world,[0,1,0,0, -4,0,0,0, 0,0,1,0, 4,5,3,1]);
  assert.deepEqual(rows.twin.world,I);
  // The group encloses the stud even though its mesh parent does not.
  assert.deepEqual(rows.fixture.bounds,[[-1,0,0],[4,6,11]]);
  assert.deepEqual(rows.piece.bounds,[[0,3,4],[4,4,6]]);
  assert.deepEqual(rows.stud.bounds,[[0,4,11],[4,6,11]]);
  assert.deepEqual(rows.piece.contact_points,[[2,4,4]]);
  assert.deepEqual(rows.stud.contact_points,[[4,4,11],[0,5,11],[4,6,11]]);
  assert.equal(rows.stud.support_group,"pad");
  assert.equal(rows.stud.role,"sole");
  assert.ok(!("mesh" in nodes.fixture));
  assert.equal(nodes.twin.mesh,nodes.piece.mesh);
  assert.notEqual(nodes.stud.mesh,nodes.piece.mesh);
  assert.equal(doc.meshes.length,2);
  const a = doc.meshes[nodes.piece.mesh].primitives[0];
  const b = doc.meshes[nodes.stud.mesh].primitives[0];
  assert.equal(a.indices,b.indices);
  assert.equal(a.attributes.NORMAL,b.attributes.NORMAL);
  assert.equal(doc.accessors.length,5);
  assert.equal(doc.bufferViews.length,5);
  assert.equal(bin.length,4*36+8);
  assert.ok(!bin.includes(0xdd));
  assert.deepEqual(doc.extensionsRequired,[emission]);
  // Independent re-read validates the rewritten GLB transforms and resources.
  for (const id of ["piece","stud","twin"]) {
    assert.deepEqual(one(result.glb,result.manifest,id),one(glb,m,id));
  }
  rows.piece.notes.tag = "changed";
  rows.stud.installed_world[12] = 0;
  rows.stud.contact_points[0][0] = 0;
  assert.equal(JSON.stringify(m),snapshot);
  assert.deepEqual(glb,before);
});

test("extract a mesh branch directly or from a detached group, then extract its child", () => {
  const [glb,m] = assembly();
  const detached = branch(glb,m,"fixture");
  const result = branch(detached.glb,detached.manifest,"piece");
  const {rows} = inspectBranch(result,"piece",{piece:null,stud:"piece"});
  assert.deepEqual(rows.piece.installed_world,world);
  assert.equal(rows.piece.installed_parent,"fixture");
  assert.deepEqual(rows.piece.bounds,[[-1,0,0],[1,1,2]]);
  assert.deepEqual(rows.piece.contact_points,[[0,1,0]]);
  assert.deepEqual(rows.stud.installed_world,studWorld);
  assert.equal(rows.stud.installed_parent,"piece");
  assert.deepEqual(rows.stud.world,studLocal);
  assert.deepEqual(rows.stud.local,studLocal);
  assert.deepEqual(rows.stud.bounds,[[-1,1,7],[1,3,7]]);
  assert.deepEqual(rows.stud.contact_points,[[1,1,7],[-1,2,7],[1,3,7]]);
  assert.deepEqual(result,branch(glb,m,"piece"));
  const leaf = branch(result.glb,result.manifest,"stud");
  assert.deepEqual(leaf,one(glb,m,"stud"));
  assert.deepEqual(leaf.manifest.parts[0].contact_points,[[-1,0,8],[0,1,8],[1,0,8]]);
  assert.ok(!("extensionsUsed" in decode(leaf.glb).doc));
});

test("follow current parents across an omitted mount and discard a similarly named sibling", () => {
  const input = fixture((d,r) => {
    // The original twin mount is absent from this partial assembly.
    d.nodes[2].children = [3,0];
    d.nodes[0].children = [1];
    d.nodes[1].extras.pcf_parent = "omitted";
    Object.assign(r[3],{parent:"piece",world:[...world],installed_world:[...world],
      installed_parent:"omitted"});
    Object.assign(d.nodes[3].extras,{pcf_id:"piece.unrelated",pcf_parent:"fixture"});
    Object.assign(r[0],{id:"piece.unrelated",parent:"fixture",world:[...mount]});
  });
  const result = branch(...input,"piece");
  const {rows,nodes,doc,bin} = inspectBranch(result,"piece",{piece:null,twin:"piece"});
  assert.equal(rows.twin.installed_parent,"omitted");
  assert.deepEqual(rows.twin.installed_world,world);
  assert.deepEqual(rows.twin.world,I);
  assert.equal(nodes.twin.mesh,nodes.piece.mesh);
  assert.equal(doc.meshes.length,1);
  assert.equal(doc.accessors.length,4);
  assert.deepEqual(doc.materials.map(m => m.name).sort(),["café","paint"]);
  // The discarded positions shared a source buffer view with the retained mesh.
  assert.equal(bin.length,116);
  assert.ok(!bin.includes(decode(input[0]).bin.subarray(104,140)));
  assert.deepEqual(one(result.glb,result.manifest,"twin"),one(...input,"twin"));
});

test("recompute a nested group's bounds after removing an oblique mount", () => {
  // Inverting an already axis-aligned world box would inflate this local box.
  const oblique = [-.8,.6,0,0, -.6,-.8,0,0, 0,0,1,0, 7,22,34,1];
  const input = fixture((d,r) => {
    delete d.nodes[0].mesh;
    d.nodes[0].matrix = [.6,.8,0,0, -.8,.6,0,0, 0,0,1,0, 2,3,4,1];
    delete r[1].contact_points;
    Object.assign(r[1],{kind:"group",materials:[],local:d.nodes[0].matrix,world:oblique,
      bounds:[[5.6,20.6,42],[7.8,22.6,42]]});
    Object.assign(r[0],{world:[...oblique],bounds:r[1].bounds});
  });
  const result = branch(...input,"piece");
  const {rows,doc} = inspectBranch(result,"piece",{piece:null,stud:"piece"});
  assert.equal(rows.piece.installed_parent,"fixture");
  assert.deepEqual(rows.piece.installed_world,oblique);
  assert.deepEqual(rows.piece.bounds,[[-1,0,8],[1,1,8]]);
  assert.deepEqual(rows.stud.bounds,rows.piece.bounds);
  assert.deepEqual(doc.materials,[{name:"other"}]);
  assert.deepEqual(branch(result.glb,result.manifest,"piece"),result);
});

test("keep an empty mount in a branch but reject selecting it on its own", () => {
  const input = fixture((d,r) => {
    d.nodes[2].children.push(d.nodes.length);
    d.nodes.push({extras:{pcf_id:"idle",pcf_parent:"fixture"}});
    r.push({...r[2],id:"idle",parent:"fixture",local:[...I]});
  });
  const {rows} = inspectBranch(branch(...input,"fixture"),"fixture",{
    fixture:null,piece:"fixture",twin:"fixture",stud:"piece",idle:"fixture",
  });
  assert.ok(!("bounds" in rows.idle));
  assert.deepEqual(rows.idle.world,I);
  assert.deepEqual(rows.idle.installed_world,mount);
  assert.throws(() => branch(...input,"idle"),/mesh|geometry/i);
});

test("branch rejects bad selections, broken links, stale bounds and corrupt child data", () => {
  const [glb,m] = assembly();
  for (const id of [null,undefined,""," ","copy","missing"]) {
    assert.throws(() => branch(glb,m,id));
  }
  assert.throws(() => branch(glb,null,"fixture"),/manifest/);
  assert.throws(() => branch(glb.slice(0,-4),m,"fixture"),/GLB|BIN/);
  m.parts[2].bounds[1][2] = 36;
  assert.throws(() => branch(glb,m,"fixture"),/bounds/);
  for (const mutate of [
    d => { d.nodes[3].children = [2]; },
    (d,r) => { r[3].parent = "stud"; },
    (d,r) => { r[0].installed_world = I; },
    (d,r) => { r[0].contact_points = [[1,2]]; },
    (d,r) => { r[0].contact_points = [[1,NaN,3]]; },
    (d,r,bin) => { bin.writeFloatLE(NaN,104); },
    (d,r,bin) => { bin.writeFloatLE(9,112); },
    (d,r,bin) => { bin.writeUInt16LE(3,178); },
  ]) assert.throws(() => branch(...fixture(mutate),"piece"));
});

test("a hidden mesh stays as an empty mounting frame with only its retained subtree's bounds", () => {
  const [input,m] = assembly(), source = decode(input);
  m.notes = {units:"metres"};
  Object.assign(m.parts[1],{role:"sole",support_group:"pad",weight:3});
  Object.assign(source.doc.nodes[0].extras,{
    pcf_role:"sole",pcf_support_group:"pad",pcf_weight:3,pcf_contacts:[0,1,0],
    pcf_axis:[0,1,0],pcf_kind:"part",pcf_contact_points:m.parts[1].contact_points,
    contact_points:m.parts[1].contact_points,pcf_bounds:m.parts[1].bounds,
  });
  Object.assign(source.doc.nodes[3].extras,{pcf_support_group:"pad",pcf_contacts:[1,1,7]});
  source.doc.scenes[0].name = "Bench";
  source.doc.extras = {revision:4};
  const glb = encode(source.doc,source.bin), before = glb.slice(0), snapshot = JSON.stringify(m);
  const result = visible(glb,m,["stud"]);
  const {doc,bin} = decode(result.glb);
  const [root,frame,stud] = result.manifest.parts;
  assert.deepEqual(result.manifest.parts.map(r => r.id),["fixture","piece","stud"]);
  assert.deepEqual(doc.scenes,[{nodes:[0],name:"Bench"}]);
  assert.deepEqual(doc.extras,{revision:4});
  assert.deepEqual(doc.nodes[0],{...source.doc.nodes[2],children:[1]});
  assert.deepEqual(doc.nodes[1],{name:"copy",matrix:local,children:[2],extras:{
    pcf_id:"piece",pcf_parent:"fixture",pcf_evidence:"example",pcf_role:"sole",pcf_axis:[0,1,0],
    pcf_kind:"group",
  }});
  assert.deepEqual(doc.nodes[2].extras,source.doc.nodes[3].extras);
  assert.deepEqual(root.world,mount);
  assert.deepEqual(frame.local,local);
  assert.deepEqual(frame.world,world);
  assert.deepEqual(frame.installed_world,world);
  assert.equal(frame.installed_parent,"fixture");
  assert.equal(frame.kind,"group");
  assert.deepEqual(frame.materials,[]);
  for (const key of ["contact_points","support_group","weight"]) assert.ok(!(key in frame));
  assert.deepEqual(stud,{...m.parts[0],installed_parent:"piece",installed_world:studWorld});
  assert.deepEqual(root.bounds,stud.bounds);
  assert.deepEqual(frame.bounds,stud.bounds);
  assert.notStrictEqual(frame.bounds[0],stud.bounds[0]);
  assert.notStrictEqual(root.bounds[1],frame.bounds[1]);
  assert.deepEqual(doc.materials,[{name:"other"}]);
  assert.equal(doc.meshes.length,1);
  assert.equal(bin.length,80);
  assert.ok(!("extensionsUsed" in doc || "extensionsRequired" in doc));
  assert.deepEqual(one(result.glb,result.manifest,"stud"),one(glb,m,"stud"));
  assert.deepEqual(visible(result.glb,result.manifest,["stud"]),result);
  assert.deepEqual(result.manifest.notes,m.notes);
  frame.notes.tag = "changed";
  frame.world[0] = 5;
  result.manifest.notes.units = "changed";
  stud.contact_points[0][0] = 8;
  assert.equal(JSON.stringify(m),snapshot);
  assert.deepEqual(glb,before);
});

test("scene order is independent of selection order and an excluded child leaves no geometry", () => {
  const [glb,m] = assembly(), ids = Object.freeze(["piece","twin"]);
  const result = visible(glb,m,ids);
  assert.deepEqual(visible(glb,m,["twin","piece"]),result);
  const {doc,bin} = decode(result.glb);
  assert.deepEqual(doc.nodes.map(n => n.extras.pcf_id),["fixture","twin","piece"]);
  assert.deepEqual(doc.nodes[0].children,[1,2]);
  assert.ok(!("children" in doc.nodes[2]));
  assert.equal(doc.nodes[1].mesh,doc.nodes[2].mesh);
  assert.equal(doc.meshes.length,1);
  assert.equal(doc.accessors.length,4);
  assert.deepEqual(doc.materials.map(m => m.name),["café","paint"]);
  assert.deepEqual(doc.extensionsRequired,[emission]);
  assert.equal(bin.length,116);
  assert.ok(!bin.includes(decode(glb).bin.subarray(104,140)));
  const [root,twin,piece] = result.manifest.parts;
  assert.deepEqual(root.bounds,[[6,19,30],[10,24,36]]);
  assert.deepEqual(twin.bounds,[[9,19,30],[10,21,32]]);
  assert.deepEqual(piece.bounds,m.parts[1].bounds);
  assert.deepEqual(piece.contact_points,m.parts[1].contact_points);
  const full = visible(glb,m,["stud","piece","twin"]);
  assert.deepEqual(full.manifest.parts[0].bounds,m.parts[2].bounds);
  assert.deepEqual(visible(full.glb,full.manifest,ids),result);
  assert.deepEqual(branch(full.glb,full.manifest,"piece"),branch(glb,m,"piece"));
});

test("retain distinct scene roots, shared geometry and an external installation parent", () => {
  const pair = fixture((doc,rows) => {
    for (const [id,x] of [["free",13],["unused",100]]) {
      const frame = [...I];
      frame[12] = x;
      doc.nodes.push({extras:{pcf_id:id,pcf_parent:""},mesh:0,translation:[x,0,0]});
      rows.push({...rows[0],id,parent:null,world:frame,local:frame});
    }
    doc.scenes[0].nodes = [4,5,2];
    doc.nodes[1].extras.pcf_parent = rows[3].installed_parent = "omitted";
  });
  const result = visible(...pair,["stud","twin","free"]);
  const {doc} = decode(result.glb), rows = result.manifest.parts;
  assert.deepEqual(doc.scenes[0].nodes,[0,1]);
  assert.deepEqual(doc.nodes.map(n => n.extras.pcf_id),["free","fixture","twin","piece","stud"]);
  assert.deepEqual(rows.map(r => r.id),doc.nodes.map(n => n.extras.pcf_id));
  assert.deepEqual(doc.nodes[0].translation,[13,0,0]);
  assert.deepEqual(doc.nodes[1].translation,[10,20,30]);
  assert.deepEqual(doc.nodes[1].children,[2,3]);
  assert.deepEqual(doc.nodes[3].children,[4]);
  assert.ok(!("mesh" in doc.nodes[3]));
  assert.equal(doc.nodes[0].mesh,doc.nodes[4].mesh);
  assert.equal(doc.meshes.length,2);
  assert.deepEqual(rows[0].bounds,[[12,0,8],[14,1,8]]);
  assert.deepEqual(rows[1].bounds,[[6,19,30],[10,24,42]]);
  assert.equal(rows[2].parent,"fixture");
  assert.equal(rows[2].installed_parent,"omitted");
  assert.deepEqual(rows[2].installed_world,mount);
  assert.deepEqual(visible(result.glb,result.manifest,["free"]),visible(...pair,["free"]));
  assert.deepEqual(one(result.glb,result.manifest,"twin"),one(...pair,"twin"));
});

test("a detached module keeps its scene coordinates, contacts and original installation records", () => {
  const detached = branch(...assembly(),"piece");
  const result = visible(detached.glb,detached.manifest,["stud"]);
  const {rows} = inspectBranch(result,"piece",{piece:null,stud:"piece"});
  assert.equal(rows.piece.kind,"group");
  assert.equal(rows.piece.installed_parent,"fixture");
  assert.deepEqual(rows.piece.installed_world,world);
  assert.deepEqual(rows.piece.bounds,rows.stud.bounds);
  assert.deepEqual(rows.stud,detached.manifest.parts[1]);
  assert.deepEqual(rows.stud.world,studLocal);
  assert.deepEqual(rows.stud.installed_world,studWorld);
  assert.deepEqual(rows.stud.contact_points,[[1,1,7],[-1,2,7],[1,3,7]]);
  assert.deepEqual(one(result.glb,result.manifest,"stud"),one(...assembly(),"stud"));
  assert.deepEqual(branch(result.glb,result.manifest,"piece"),result);
});

test("visible requires unique mesh IDs, complete source metadata and valid retained streams", () => {
  const pair = fixture();
  for (const ids of [undefined,null,"stud",new Set(["stud"]),[],[null],[" "],["stud",3],
                     ["stud","stud"],["stud","missing"],["fixture"],["fixture","stud"]]) {
    assert.throws(() => visible(...pair,ids),/mesh ID/);
  }
  const partial = visible(...pair,["stud"]);
  assert.throws(() => visible(partial.glb,partial.manifest,["piece"]),/mesh ID/);
  assert.throws(() => visible(pair[0],null,["stud"]),/manifest/);
  assert.throws(() => visible(...fixture((d,r) => { r[3].world[12]++; }),["stud"]),/world/);
  assert.throws(() => visible(...fixture((d,r) => { r[1].bounds[0][0]++; }),["stud"]),/bounds/);
  const corrupt = fixture((d,r,bin) => { bin.writeFloatLE(NaN,12); });
  assert.throws(() => visible(...corrupt,["stud","twin"]),/vertex/);
  assert.deepEqual(visible(...corrupt,["stud"]),partial);
});
