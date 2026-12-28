// SPDX-License-Identifier: MIT
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");
const {deflateSync} = require("node:zlib");
const api = require("../tools/inspect-extract.js");
const {one,branch,visible} = api;
const light = "KHR_materials_emissive_strength";
const coat = "KHR_materials_clearcoat";
const move = x => [1,0,0,0, 0,1,0,0, 0,0,1,0, x,0,0,1];
const align = n => Math.ceil(n / 4) * 4;

function encode(doc,bin) {
  const json = Buffer.from(JSON.stringify(doc)), n = align(json.length);
  const file = Buffer.alloc(28+n+align(bin.length));
  [0x46546c67,2,file.length,n,0x4e4f534a].forEach((v,i) => file.writeUInt32LE(v,4*i));
  file.fill(32,20,20+n);
  json.copy(file,20);
  file.writeUInt32LE(align(bin.length),20+n);
  file.writeUInt32LE(0x004e4942,24+n);
  bin.copy(file,28+n);
  return file.buffer;
}

function decode(glb) {
  const file = Buffer.from(glb), n = file.readUInt32LE(12);
  const doc = JSON.parse(file.toString("utf8",20,20+n)), bin = file.subarray(28+n);
  assert.equal(file.length,file.readUInt32LE(8));
  assert.equal(bin.length,file.readUInt32LE(20+n));
  assert.equal(bin.length,align(doc.buffers[0].byteLength));
  const view = index => {
    const {byteOffset:p=0,byteLength:n} = doc.bufferViews[index];
    assert.equal(p % 4,0);
    assert.ok(p+n <= bin.length);
    return bin.subarray(p,p+n);
  };
  return {doc,bin,view};
}

// Build tiny original PNGs in memory. The two IDATs cover split streams
// from the strip-based writer, including a split inside the zlib header.
function chunk(tag,bytes) {
  const buf = Buffer.alloc(12+bytes.length);
  buf.writeUInt32BE(bytes.length);
  buf.write(tag,4,"ascii");
  bytes.copy(buf,8);
  let value = -1;
  for (const b of buf.subarray(4,-4)) {
    value ^= b;
    for (let i=0; i<8; i++) value = value & 1 ? (value >>> 1)^0xedb88320 : value >>> 1;
  }
  buf.writeUInt32BE(~value >>> 0,buf.length-4);
  return buf;
}

function png(seed,width=2,height=2,alter=()=>{}) {
  const header = Buffer.from([0,0,0,0, 0,0,0,0, 8,2,0,0,0]);
  header.writeUInt32BE(width);
  header.writeUInt32BE(height,4);
  const row = Buffer.alloc(1+3*width,seed);
  row[0] = 0;
  const zip = deflateSync(Buffer.concat(Array(height).fill(row)));
  alter(header,zip);
  return Buffer.concat([
    Buffer.from("89504e470d0a1a0a","hex"),chunk("IHDR",header),
    chunk("IDAT",zip.subarray(0,1)),chunk("IDAT",zip.subarray(1)),chunk("IEND",Buffer.alloc(0)),
  ]);
}

function fixture(change=()=>{}) {
  const views = [], pieces = [], accessors = [], images = [];
  let n = 0;
  function add(blob,props={}) {
    const index = views.length;
    pieces.push(Buffer.alloc(align(n)-n,0xbc),blob);
    views.push({buffer:0,byteOffset:align(n),byteLength:blob.length,...props});
    n = align(n) + blob.length;
    return index;
  }
  function picture(name,bytes) {
    images.push({name,mimeType:"image/png",bufferView:add(bytes)});
  }
  function array(bufferView,type,byteOffset=0,other={}) {
    accessors.push({bufferView,componentType:5126,type,count:3,byteOffset,...other});
  }
  picture("blue",png(31));
  picture("overlay",png(79,3,2));
  picture("unselected",png(191));
  const interleaved = Buffer.alloc(3*52,0xaa);
  for (let i=0; i<3; i++) {
    [+(i===1),+(i===2),0, 0,0,1, i-1.25,i*2, 1,0,0,-1]
      .forEach((value,j) => interleaved.writeFloatLE(value,i*52+j*4));
  }
  const v = add(interleaved,{byteStride:52,target:34962});
  array(v,"VEC3",0,{min:[0,0,0],max:[1,1,0]});
  array(v,"VEC3",12);
  array(v,"VEC2",24);
  array(v,"VEC4",32);
  array(add(Buffer.from([0,0,1,0,2,0]),{target:34963}),"SCALAR",0,{componentType:5123});
  for (const z of [1,9]) {
    const verts = Buffer.alloc(36);
    [0,0,z, 1,0,z, 0,1,z].forEach((f,i) => verts.writeFloatLE(f,i*4));
    array(add(verts,{target:34962}),"VEC3",0,{min:[0,0,z],max:[1,1,z]});
  }
  picture("orange",png(67));
  picture("mr",png(28));
  picture("normal",png(149));
  const ref = index => ({index});
  const finish = (name,index) => ({
    name,pbrMetallicRoughness:{baseColorTexture:ref(index),metallicRoughnessTexture:ref(2),
      roughnessFactor:.72,metallicFactor:.84},
    normalTexture:{index:5,scale:.46},
  });
  const decal = name => ({name,pbrMetallicRoughness:{
    baseColorTexture:{index:1,texCoord:0},baseColorFactor:[1,1,1,.86],
  },alphaMode:"BLEND"});
  const prim = (material,POSITION,mapped) => ({
    material,indices:4,attributes:{POSITION,NORMAL:1,
      ...mapped && {TEXCOORD_0:2},...mapped==="tile" && {TANGENT:3}},
  });
  const doc = {
    asset:{version:"2.0"},scene:0,scenes:[{nodes:[0]}],nodes:[],
    extensionsUsed:[light,coat],extensionsRequired:[coat],
    accessors,bufferViews:views,buffers:[{byteLength:n}],images,
    samplers:[
      {wrapS:10497,wrapT:10497,minFilter:9987,magFilter:9729},
      {wrapS:33648,wrapT:33648},{wrapS:33071,wrapT:33071,minFilter:9729,magFilter:9729},
    ],
    textures:[{source:2,sampler:1},{source:1,sampler:2},{source:4,sampler:0},
      {source:0,sampler:0},{source:3,sampler:0},{source:5,sampler:0}],
    materials:[
      {name:"outside",pbrMetallicRoughness:{baseColorTexture:ref(0)}},
      {name:"light",extensions:{[light]:{emissiveStrength:3}}},
      {...finish("blue",3),extensions:{[coat]:{clearcoatFactor:.3,clearcoatRoughnessFactor:.2}}},
      finish("orange",4),decal("ink"),decal("paper"),
    ],
    meshes:[
      {primitives:[prim(2,0,"tile"),prim(3,5,"tile")]},
      {primitives:[prim(4,5,"decal"),prim(5,0,"decal")]},
      {primitives:[prim(0,6,"decal")]},
      {primitives:[prim(1,0)]},
    ],
  };
  const manifest = {schema_version:1,units:"m",basis:"glTF",parts:[]};
  function part(id,parent,mesh,x) {
    const node = {extras:{pcf_id:id,pcf_parent:parent ?? ""},translation:[x,0,0]};
    const materials = [];
    if (mesh != null) {
      node.mesh = mesh;
      for (const p of doc.meshes[mesh].primitives) materials.push(doc.materials[p.material].name);
    }
    const ancestor = manifest.parts.findIndex(row => row.id===parent);
    const world = x + (ancestor < 0 ? 0 : manifest.parts[ancestor].world[12]);
    if (ancestor>=0) (doc.nodes[ancestor].children ??= []).push(doc.nodes.length);
    doc.nodes.push(node);
    manifest.parts.push({id,parent,kind:mesh==null ? "group" : "part",
      local:move(x),world:move(world),evidence:"example",materials});
  }
  part("frame",null,null,7);
  part("panel","frame",0,2);
  part("label","panel",1,3);
  part("twin","frame",0,-2);
  part("spare","frame",2,5);
  part("pin","frame",3,1);
  const bin = Buffer.concat(pieces);
  change(doc,bin,manifest);
  return [encode(doc,bin),manifest];
}

function streams(model,accessor) {
  const {type,count,byteOffset=0,bufferView} = model.doc.accessors[accessor];
  const width = {VEC3:12,VEC2:8,VEC4:16,SCALAR:2}[type];
  const raw = model.view(bufferView), step = model.doc.bufferViews[bufferView].byteStride ?? width;
  return Buffer.concat(Array.from({length:count},(_,i) =>
    raw.subarray(byteOffset+i*step,byteOffset+i*step+width)));
}

function checkData(input,result,names) {
  const src = decode(input), out = decode(result.glb);
  const {doc,bin} = out;
  assert.deepEqual((doc.images ?? []).map(row=>row.name).sort(),names.slice().sort());
  assert.equal(bin.indexOf(src.view(src.doc.images[2].bufferView)),-1);
  const retained = new Set();
  for (const image of doc.images ?? []) {
    const original = src.doc.images.find(row => row.name===image.name);
    assert.deepEqual(out.view(image.bufferView),src.view(original.bufferView));
    retained.add(image.bufferView);
  }
  for (const mesh of doc.meshes) for (const p of mesh.primitives) {
    const name = doc.materials[p.material].name;
    const original = src.doc.meshes.flatMap(m=>m.primitives).find(
      q => src.doc.materials[q.material].name===name);
    for (const key of [...Object.keys(original.attributes),"indices"]) {
      const a = key==="indices" ? p.indices : p.attributes[key];
      const b = key==="indices" ? original.indices : original.attributes[key];
      assert.deepEqual(streams(out,a),streams(src,b));
      retained.add(doc.accessors[a].bufferView);
    }
  }
  assert.equal(retained.size,doc.bufferViews.length);
  let end = 0;
  for (const v of doc.bufferViews) {
    assert.equal(v.byteOffset,align(end));
    assert.ok(bin.subarray(end,v.byteOffset).every(b=>b===0));
    end = v.byteOffset+v.byteLength;
  }
  assert.equal(align(end),bin.length);
  assert.ok(bin.subarray(end).every(b=>b===0));
  return doc;
}

const tiles = ["blue","mr","normal","orange"];
const all = [...tiles,"overlay"];

test("preflight checks embedded resources, and checks mounting metadata when supplied", () => {
  const [bytes,manifest] = fixture();
  const summary = {mapped:true,images:6,materials:6};
  assert.deepEqual(api.inspect(bytes),summary);
  assert.deepEqual(api.inspect(bytes,manifest),summary);
  const stale = structuredClone(manifest);
  stale.parts[1].world[12]++;
  assert.throws(() => api.inspect(bytes,stale),/world/);
  const mismatched = structuredClone(manifest);
  mismatched.parts[1].materials.pop();
  assert.throws(() => api.inspect(bytes,mismatched),/materials/);
  const browser = {TextDecoder,TextEncoder};
  vm.runInNewContext(fs.readFileSync(require.resolve("../tools/inspect-extract.js"),"utf8"),browser);
  assert.equal(browser.PCFExtract.inspect(bytes).images,6);
  const output = browser.PCFExtract.branch(bytes,manifest,"panel");
  assert.deepEqual(Buffer.from(output.glb),Buffer.from(branch(bytes,manifest,"panel").glb));
});

test("tiled base, roughness and normal maps survive a single export with shared streams", () => {
  const pair = fixture();
  const source = pair[0].slice(0), meta = JSON.stringify(pair[1]);
  const result = one(...pair,"panel");
  const d = checkData(source,result,tiles);
  assert.deepEqual(pair[0],source);
  assert.equal(JSON.stringify(pair[1]),meta);
  assert.deepEqual(d.extensionsUsed,[coat]);
  assert.deepEqual(d.extensionsRequired,[coat]);
  assert.equal(d.materials.length,2);
  assert.equal(d.textures.length,4);
  assert.equal(d.samplers.length,1);
  assert.equal(d.samplers[0].minFilter,9987);
  assert.equal(d.accessors.length,6);
  const [a,b] = d.meshes[0].primitives;
  assert.equal(a.attributes.TANGENT,b.attributes.TANGENT);
  assert.equal(a.attributes.TEXCOORD_0,b.attributes.TEXCOORD_0);
  assert.equal(a.indices,b.indices);
  assert.equal(d.materials[0].extensions[coat].clearcoatRoughnessFactor,.2);
  const name = ref => d.images[d.textures[ref.index].source].name;
  for (const mat of d.materials) {
    assert.equal(name(mat.pbrMetallicRoughness.baseColorTexture),mat.name);
    assert.equal(name(mat.pbrMetallicRoughness.metallicRoughnessTexture),"mr");
    assert.equal(name(mat.normalTexture),"normal");
    assert.equal(mat.normalTexture.scale,.46);
  }
  assert.deepEqual(one(result.glb,result.manifest,"panel"),result);
});

test("a rectangular decal can be extracted again through a detached mapped branch", () => {
  const pair = fixture();
  const tree = branch(...pair,"panel");
  const d = checkData(pair[0],tree,all);
  assert.equal(d.samplers.length,2);
  assert.equal(d.textures.length,5);
  assert.deepEqual(tree.manifest.parts.map(p=>p.world[12]),[0,3]);
  const result = one(tree.glb,tree.manifest,"label");
  assert.deepEqual(result,one(...pair,"label"));
  const doc = checkData(pair[0],result,["overlay"]);
  assert.deepEqual(result.manifest.parts[0].installed_world,move(12));
  assert.equal(result.manifest.parts[0].installed_parent,"panel");
  assert.equal(doc.textures.length,1);
  assert.equal(doc.samplers.length,1);
  assert.equal(doc.samplers[0].wrapS,33071);
  assert.ok(!("extensionsUsed" in doc || "extensionsRequired" in doc));
  for (const material of doc.materials) {
    assert.deepEqual(material.pbrMetallicRoughness.baseColorTexture,{index:0,texCoord:0});
    assert.equal(material.pbrMetallicRoughness.baseColorFactor[3],.86);
  }
  assert.ok(doc.accessors.every(a=>a.type!=="VEC4"));
});

test("scene selection keeps linked mapped meshes but sheds images of empty ancestors", () => {
  const pair = fixture();
  const result = visible(...pair,["twin","label","panel","pin"]);
  assert.deepEqual(result,visible(...pair,["pin","panel","label","twin"]));
  const doc = checkData(pair[0],result,all);
  assert.deepEqual(doc.extensionsUsed,[light,coat]);
  assert.deepEqual(doc.extensionsRequired,[coat]);
  assert.equal(doc.meshes.length,3);
  assert.equal(doc.nodes[1].mesh,doc.nodes[2].mesh);
  const child = visible(result.glb,result.manifest,["label"]);
  const d = checkData(pair[0],child,["overlay"]);
  assert.equal(d.nodes.length,3);
  assert.ok(!("mesh" in d.nodes[1]));
  assert.equal(child.manifest.parts[1].kind,"group");
  const plain = one(result.glb,result.manifest,"pin");
  const p = checkData(pair[0],plain,[]);
  assert.deepEqual(p.extensionsUsed,[light]);
  for (const k of ["images","samplers","textures","extensionsRequired"]) assert.ok(!(k in p));
  assert.deepEqual(api.inspect(plain.glb,plain.manifest),{mapped:false,images:0,materials:1});
});

test("texture objects, image records, PNG views and optional samplers share independently", () => {
  const pair = fixture(d => {
    // Two textures use one image with different sampling. Another image
    // record uses the same encoded bytes and its own diagnostic name.
    d.textures[4] = {source:0};
    d.images.push({...d.images[0],name:"alternate"});
    d.textures[1].source = d.images.length-1;
  });
  const result = branch(...pair,"panel");
  const d = checkData(pair[0],result,["blue","mr","normal","alternate"]);
  assert.equal(d.textures.length,5);
  assert.equal(d.images[0].bufferView,d.images[3].bufferView);
  assert.equal(d.textures.filter(t=>t.source===0).length,2);
  assert.equal(d.textures.filter(t=>!("sampler" in t)).length,1);
  const none = fixture(d => {
    for (const t of d.textures) delete t.sampler;
    delete d.samplers;
  });
  const oneMap = checkData(none[0],one(...none,"label"),["overlay"]);
  assert.ok(!("samplers" in oneMap));
});

test("canonical untextured GLBs retain the same bytes, including required extensions", () => {
  const pos = Buffer.alloc(36);
  pos.writeFloatLE(1,12);
  pos.writeFloatLE(1,28);
  const doc = {
    asset:{version:"2.0"},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0,extras:{pcf_id:"key"}}],
    meshes:[{primitives:[{attributes:{POSITION:0},material:0}]}],
    materials:[{name:"white",extensions:{[light]:{emissiveStrength:1}}}],
    accessors:[{bufferView:0,componentType:5126,count:3,type:"VEC3",min:[0,0,0],max:[1,1,0]}],
    bufferViews:[{buffer:0,byteOffset:0,byteLength:36,target:34962}],buffers:[{byteLength:36}],
    extensionsUsed:[light],extensionsRequired:[light],
  };
  const manifest = {schema_version:1,units:"m",basis:"glTF",parts:[{
    id:"key",kind:"part",parent:null,local:move(0),world:move(0),materials:["white"],evidence:"example",
  }]};
  const src = encode(doc,pos);
  for (const result of [one(src,manifest,"key"),branch(src,manifest,"key"),
    visible(src,manifest,["key"])]) assert.deepEqual(result.glb,src);
});

test("reject broken links, extra texture channels and unsupported extensions even on siblings", () => {
  for (const bad of [
    d => { d.images[2].uri = "external.png"; },
    d => { d.images[4].uri = "data:image/png;base64,"; },
    d => { d.images[3].mimeType = "image/jpeg"; },
    d => { d.images[2].bufferView = 88; },
    d => { d.textures[0].source = d.images.length; },
    d => { d.textures[0].sampler = "1"; },
    d => { d.textures[2].extensions = {}; },
    d => { d.samplers[0].wrapS = 0; },
    d => { d.samplers[1].magFilter = 9987; },
    d => { d.materials[2].normalTexture.index = -1; },
    d => { d.materials[2].normalTexture.scale = null; },
    d => { d.materials[2].normalTexture.texCoord = 1; },
    d => { d.materials[2].pbrMetallicRoughness.baseColorTexture = {index:99}; },
    d => { d.materials[2].pbrMetallicRoughness.metallicRoughnessTexture = {index:1,scale:1}; },
    d => { d.materials[2].emissiveTexture = {index:2}; },
    d => { d.materials[2].extensions[coat].clearcoatFactor = 1.01; },
    d => { d.materials[2].extensions[coat].clearcoatTexture = {index:1}; },
    d => { d.materials[4].pbrMetallicRoughness.baseColorTexture.extensions = {}; },
    d => { d.extensionsUsed = [light]; },
    d => { d.extensionsUsed = [coat]; },
    d => { delete d.textures; },
    d => { delete d.samplers; },
    d => { delete d.meshes[1].primitives[0].attributes.TEXCOORD_0; },
  ]) {
    const pair = fixture(bad);
    assert.throws(() => one(...pair,"pin"));
    assert.throws(() => api.inspect(...pair));
  }
});

test("PNGs need bounded separate views, valid RGB8 headers, CRC and exact chunk ends", () => {
  for (const bad of [
    (v,b) => { b[v.byteOffset] ^= 1; },
    (v,b) => { b[v.byteOffset + 46] ^= 1; },
    (v,b) => { b.writeUInt32BE(0xffffffff,v.byteOffset+33); },
    v => { v.byteOffset += 1; },
    v => { v.byteLength--; },
    v => { v.byteLength++; },
    v => { v.byteLength = 0xffffffff; },
    v => { v.target = 34962; },
    v => { v.byteStride = 12; },
    (v,b,d) => { d.accessors[0].bufferView = d.images[0].bufferView; },
    (v,b,d) => { d.bufferViews.push({...v}); },
    (v,b,d) => { d.bufferViews.push({buffer:0,byteOffset:v.byteOffset+12,byteLength:3}); },
    (v,b,d) => { d.bufferViews.push({buffer:0,byteOffset:v.byteOffset-4,byteLength:24}); },
    ...[
      h => h.writeUInt32BE(8193,0), h => h.writeUInt32BE(0,4),
      h => { h[8] = 16; }, h => { h[9] = 6; }, h => { h[12] = 1; },
      (h,z) => { z[0] = 0; },
    ].map(alter => (v,b) => png(79,3,2,alter).copy(b,v.byteOffset)),
  ]) {
    const pair = fixture((d,b) => bad(d.bufferViews[d.images[1].bufferView],b,d));
    assert.throws(() => api.inspect(pair[0]));
  }
});

test("tangents require finite float frames, compatible normals, UV0 and handedness", () => {
  for (const change of [
    d => { d.accessors[3].componentType = 5123; },
    d => { d.accessors[3].type = "VEC3"; },
    d => { d.accessors[3].count = 2; },
    d => { d.accessors[3].normalized = true; },
    d => { d.accessors[3].byteOffset++; },
    d => { d.accessors[3].sparse = {}; },
    d => { delete d.meshes[0].primitives[0].attributes.NORMAL; },
    d => { delete d.meshes[0].primitives[0].attributes.TANGENT; },
    d => { delete d.meshes[0].primitives[1].attributes.TEXCOORD_0; },
    d => { d.meshes[0].primitives[1].attributes.NORMAL = 0; },
    ...[[32,0],[32,NaN],[36,Infinity],[44,-.5],[44,0],[16,NaN],[20,.85]].map(([i,v]) =>
      (d,b) => b.writeFloatLE(v,d.bufferViews[d.accessors[3].bufferView].byteOffset+i)),
    (d,b) => {
      const p = d.bufferViews[d.accessors[3].bufferView].byteOffset;
      b.writeFloatLE(0,p+32);
      b.writeFloatLE(1,p+40);
    },
  ]) {
    const pair = fixture(change);
    assert.throws(() => one(...pair,"panel"));
    assert.throws(() => branch(...pair,"frame"));
    assert.throws(() => visible(...pair,["twin"]));
  }
  const valid = fixture((d,b) => {
    const p = d.bufferViews[d.accessors[3].bufferView].byteOffset;
    b.writeFloatLE(.9998,p+32);
    b.writeFloatLE(1,p+44);
  });
  checkData(valid[0],one(...valid,"panel"),tiles);
});
