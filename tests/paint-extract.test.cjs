// SPDX-License-Identifier: MIT
"use strict";

// All inputs are tiny synthetic GLBs. No canvas or WebGL implementation needed.
const assert = require("node:assert/strict");
const test = require("node:test");
const {one,branch,visible} = require("../tools/inspect-extract.js");
const {create} = require("../tools/inspect-render.js");
require("../tools/inspect-section.js");
require("../tools/inspect-proof.js");

const frame = z => [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,z,1];

// Two instances share a two-material indexed square. Its UV0 follows each
// normal, with non-finite padding after every V. A child triangle uses packed
// UVs right up to the end of the BIN chunk and has no normals or indices.
function fixture(change = () => {}, extraBytes = 0) {
  const data = Buffer.alloc(220+extraBytes,0xff);
  const floats = (at,values) => values.forEach((v,i) => data.writeFloatLE(v,at+4*i));
  const uv = [[-0,1],[.97,.92],[1,2**-24],[0,0]];
  [[-1,-1],[1,-1],[1,1],[-1,1]].forEach(([x,y],i) =>
    floats(4+36*i,[x,y,0,0,0,1,...uv[i]]));
  [0,1,2,0,2,3].forEach((v,i) => data.writeUInt16LE(v,148+2*i));
  floats(160,[-.5,-.5,0, .5,-.5,0, 0,.5,0]);
  floats(196,[.0625,.8, .91,.75, .5,2**-24]);
  const expected = {
    square:Buffer.concat([0,1,2,3].map(i => data.subarray(28+i*36,36+i*36))),
    badge:Buffer.from(data.subarray(196,220)),
  };
  const view = (byteOffset,byteLength) => ({buffer:0,byteOffset,byteLength});
  const vec = (bufferView,byteOffset,count,type = "VEC3") =>
    ({bufferView,byteOffset,count,type,componentType:5126});
  const face = (material,indices) => ({material,indices,attributes:{POSITION:3,NORMAL:4,TEXCOORD_0:1}});
  const node = (pcf_id,z,props) => ({extras:{pcf_id},matrix:frame(z),...props});
  const doc = {
    asset:{version:"2.0"},scene:0,scenes:[{nodes:[0]}],
    nodes:[node("frame",1,{children:[1,2]}),node("front",2,{mesh:0,children:[3]}),
      node("back",-2,{mesh:0}),node("badge",1,{mesh:1})],
    meshes:[
      {name:"square",primitives:[face(0,5),face(1,6)]},
      {name:"badge",primitives:[{material:1,attributes:{POSITION:2,TEXCOORD_0:0}}]},
    ],
    materials:[{name:"Blue"},{name:"Silver"}],
    buffers:[{byteLength:data.length}],
    bufferViews:[{...view(4,144),byteStride:36},view(148,12),view(160,36),view(196,24)],
    accessors:[
      vec(3,0,3,"VEC2"),vec(0,24,4,"VEC2"),
      {...vec(2,0,3),min:[-.5,-.5,0],max:[.5,.5,0]},
      {...vec(0,0,4),min:[-1,-1,0],max:[1,1,0]},vec(0,12,4),
      ...[0,6].map(byteOffset => ({bufferView:1,byteOffset,count:3,type:"SCALAR",componentType:5123})),
    ],
  };
  const row = (id,parent,z,absolute,materials) => ({
    id,parent,kind:materials.length ? "part" : "group",materials,evidence:"example",
    local:frame(z),world:frame(absolute),
  });
  const manifest = {schema_version:1,units:"m",basis:"glTF",parts:[
    row("frame",null,1,1,[]),row("front","frame",2,3,["Blue","Silver"]),
    row("back","frame",-2,-1,["Blue","Silver"]),row("badge","front",1,4,["Silver"]),
  ]};
  change(doc,data);
  const json = Buffer.from(JSON.stringify(doc));
  const size = Math.ceil(json.length/4)*4;
  const bytes = Buffer.alloc(28+size+data.length,32);
  [0x46546c67,2,bytes.length,size,0x4e4f534a].forEach((v,i) => bytes.writeUInt32LE(v,i*4));
  json.copy(bytes,20);
  bytes.writeUInt32LE(data.length,20+size);
  bytes.writeUInt32LE(0x004e4942,24+size);
  data.copy(bytes,28+size);
  return {glb:bytes.buffer,manifest,expected};
}

function decode(result) {
  const bytes = Buffer.from(result.glb), size = bytes.readUInt32LE(12);
  const doc = JSON.parse(bytes.toString("utf8",20,20+size)), data = bytes.subarray(28+size);
  return {doc,data};
}

function checkUV(result,expected,names) {
  const {doc,data} = decode(result);
  assert.deepEqual(doc.meshes.map(m => m.name).sort(),names);
  assert.equal(doc.accessors.filter(a => a.type === "VEC2").length,names.length);
  for (const {name,primitives} of doc.meshes) {
    const indices = new Set(primitives.map(p => p.attributes.TEXCOORD_0));
    assert.equal(indices.size,1);
    const acc = doc.accessors[primitives[0].attributes.TEXCOORD_0];
    assert.equal(acc.type,"VEC2");
    assert.equal(acc.componentType,5126);
    assert.equal(acc.count*8,expected[name].length);
    assert.equal(acc.byteOffset ?? 0,0);
    const view = doc.bufferViews[acc.bufferView];
    assert.equal(view.byteStride,undefined);
    assert.equal(view.target,34962);
    assert.deepEqual(data.subarray(view.byteOffset,view.byteOffset+view.byteLength),expected[name]);
  }
  return doc;
}

test("single and nested exports preserve UV0 bytes and shared accessors on re-extraction", () => {
  const {glb,manifest,expected} = fixture();
  const snapshot = glb.slice(0);
  const child = one(glb,manifest,"badge"), parent = one(glb,manifest,"front");
  checkUV(child,expected,["badge"]);
  checkUV(parent,expected,["square"]);
  const subtree = branch(glb,manifest,"front");
  checkUV(subtree,expected,["badge","square"]);
  assert.deepEqual(one(subtree.glb,subtree.manifest,"badge"),child);
  assert.deepEqual(one(subtree.glb,subtree.manifest,"front"),parent);
  assert.deepEqual(glb,snapshot);
});

test("shared positions can have a UV seam or a primitive without UVs", () => {
  const alternate = Buffer.alloc(32);
  [.12,.9, .45,.85, .6,.31, .1,.21].forEach((v,i) => alternate.writeFloatLE(v,4*i));
  for (const seam of [true,false]) {
    const {glb,manifest,expected} = fixture((doc,data) => {
      const fields = doc.meshes[0].primitives[1].attributes;
      if (seam) {
        alternate.copy(data,220);
        const bufferView = doc.bufferViews.push({buffer:0,byteOffset:220,byteLength:32})-1;
        fields.TEXCOORD_0 = doc.accessors.push({
          type:"VEC2",componentType:5126,count:4,bufferView,
        })-1;
      } else delete fields.TEXCOORD_0;
    },seam ? 32 : 0);
    const {doc,data} = decode(one(glb,manifest,"front"));
    const [a,b] = doc.meshes[0].primitives.map(p => p.attributes);
    assert.equal(a.POSITION,b.POSITION);
    function stream(index) {
      const view = doc.bufferViews[doc.accessors[index].bufferView];
      return data.subarray(view.byteOffset,view.byteOffset+view.byteLength);
    }
    assert.deepEqual(stream(a.TEXCOORD_0),expected.square);
    if (seam) assert.deepEqual(stream(b.TEXCOORD_0),alternate);
    else assert.ok(!("TEXCOORD_0" in b));
  }
});

test("combined and visible meshes retain UVs through hidden parents and shared placements", () => {
  const {glb,manifest,expected} = fixture();
  const selected = visible(glb,manifest,["badge","back"]);
  const doc = checkUV(selected,expected,["badge","square"]);
  assert.equal(doc.nodes.find(n => n.extras.pcf_id === "front").mesh,undefined);
  assert.deepEqual(one(selected.glb,selected.manifest,"badge"),one(glb,manifest,"badge"));
  const pair = visible(glb,manifest,["back","front"]);
  const shared = checkUV(pair,expected,["square"]);
  assert.deepEqual(shared.nodes.slice(1).map(n => n.mesh),[0,0]);
  assert.deepEqual(visible(pair.glb,pair.manifest,["front","back"]),pair);
});

test("optional UVs do not change picks, sections, proof images or part metadata", () => {
  const view = create({clientWidth:128,clientHeight:128,getContext:() => null});
  function inspect(glb) {
    const rows = view.load(glb);
    view.direction("front");
    assert.equal(view.pick(64,64),"badge");
    view.show({hidden:["badge"]});
    assert.equal(view.pick(64,64),"front");
    view.show({section:{axis:0,level:.25,side:1}});
    const section = view.sectionData();
    assert.equal(section.segments,4);
    return {rows,section,proof:view.proof("back","front",32,32)};
  }
  const {glb,manifest} = fixture();
  const before = inspect(glb);
  const plain = fixture(d => {
    for (const mesh of d.meshes) for (const p of mesh.primitives) delete p.attributes.TEXCOORD_0;
  });
  assert.deepEqual(inspect(plain.glb),before);
  assert.deepEqual(inspect(branch(glb,manifest,"frame").glb).proof,before.proof);
  view.dispose();
});

test("UV0 must be a finite dense float pair for every position in each primitive", () => {
  const view = create(null);
  view.load(fixture().glb);
  for (const change of [
    d => { d.accessors[1].type = "VEC3"; },
    d => { d.accessors[0].componentType = 5123; },
    d => { d.accessors[0].normalized = true; },
    d => { d.accessors[1].sparse = {}; },
    d => { d.accessors[1].count--; },
    d => { d.bufferViews[3].byteLength--; },
    d => { d.bufferViews[3].byteStride = 4; },
    d => { d.meshes[1].primitives[0].attributes.TEXCOORD_0 = 1; }, // cached but wrong count
    d => { d.meshes[0].primitives[1].attributes.TEXCOORD_0 = 3; },
    (_,bytes) => bytes.writeFloatLE(NaN,28),
    (_,bytes) => bytes.writeFloatLE(-Infinity,140),
    (_,bytes) => bytes.writeFloatLE(Infinity,216),
  ]) {
    const {glb,manifest} = fixture(change);
    assert.throws(() => view.load(glb));
    assert.throws(() => branch(glb,manifest,"frame"));
    assert.throws(() => visible(glb,manifest,["badge","back"]));
  }
  assert.deepEqual(view.members("front"),["front","badge"]);
  view.dispose();
});

test("export does not silently strip unsupported attributes or material textures", () => {
  for (const change of [
    d => { d.meshes[1].primitives[0].attributes.TEXCOORD_1 = 0; },
    d => { d.meshes[1].primitives[0].attributes.COLOR_0 = 2; },
    d => { d.materials[1].normalTexture = {index:0}; },
  ]) {
    const {glb,manifest} = fixture(change);
    assert.throws(() => one(glb,manifest,"badge"));
  }
});
