// SPDX-License-Identifier: MIT
"use strict";

// Run with node tests/pick.test.cjs. All inputs are original in-memory triangles.
const assert = require("node:assert/strict");
const test = require("node:test");
const {pick, main} = require("../tools/pick.cjs");

function lens(type = "ORTHO", width = 8, height = 6) {
  return {
    type, width, height,
    world: [[1,0,0,0], [0,0,-1,0], [0,1,0,0], [0,0,0,1]],
    plane: [[1,1,-1], [1,-1,-1], [-1,-1,-1], [-1,1,-1]],
  };
}

const node = (id, mesh, props = {}) => ({extras:{pcf_id:id}, mesh, ...props});
const square = (z = -1) => ({
  points:[[-1,-1,z],[1,-1,z],[1,1,z],[-1,1,z]],
  indices:[0,1,2,0,2,3],
});

// Nonzero view offsets, interleaved positions, index padding and shared meshes.
function glb(nodes, meshes, roots = [0], mutate = () => {}) {
  const doc = {
    asset:{version:"2.0"}, scene:0, scenes:[{nodes:roots}], nodes, meshes:[],
    bufferViews:[], accessors:[], buffers:[],
  };
  const chunks = [Buffer.alloc(8)];
  let offset = 8;
  function view(bytes, byteStride) {
    const n = doc.bufferViews.push({buffer:0,byteOffset:offset,byteLength:bytes.length,byteStride});
    const padding = (4-bytes.length%4)%4;
    chunks.push(bytes, Buffer.alloc(padding));
    offset += bytes.length+padding;
    return n-1;
  }
  for (const mesh of meshes) {
    const primitives = [];
    for (const {points,indices,size = 2} of mesh) {
      const p = Buffer.alloc(points.length*16, 0xff);
      points.forEach((point,i) => point.forEach((v,j) => p.writeFloatLE(v,16*i+4+4*j)));
      const position = doc.accessors.push({
        bufferView:view(p,16),byteOffset:4,count:points.length,componentType:5126,type:"VEC3",
      })-1;
      const primitive = {attributes:{POSITION:position}};
      if (indices) {
        const bytes = Buffer.alloc((indices.length+1)*size);
        indices.forEach((value,i) => bytes.writeUIntLE(value,(i+1)*size,size));
        primitive.indices = doc.accessors.push({
          bufferView:view(bytes),byteOffset:size,count:indices.length,
          componentType:({1:5121,2:5123,4:5125})[size],type:"SCALAR",
        })-1;
      }
      primitives.push(primitive);
    }
    doc.meshes.push({primitives});
  }
  doc.buffers.push({byteLength:offset});
  mutate(doc);
  let text = JSON.stringify(doc);
  text += " ".repeat((4-text.length%4)%4);
  const json = Buffer.from(text);
  const header = Buffer.alloc(20), bin = Buffer.alloc(8);
  [0x46546c67,2,28+offset+json.length,json.length,0x4e4f534a]
    .forEach((value,i) => header.writeUInt32LE(value,i*4));
  bin.writeUInt32LE(offset);
  bin.writeUInt32LE(0x004e4942,4);
  return Buffer.concat([header,json,bin,...chunks]);
}

function decode({width,height,ids,rle}) {
  const encoded = Buffer.from(rle, "base64");
  assert.equal(ids[0],"");
  assert.equal(new Set(ids).size,ids.length);
  assert.equal(encoded.length%4,0);
  const pixels = [];
  for (let i = 0; i < encoded.length; i += 4) {
    const count = encoded.readUInt16LE(i), id = encoded.readUInt16LE(i+2);
    assert.ok(count > 0 && id < ids.length);
    for (let j = 0; j < count; j++) pixels.push(ids[id]);
  }
  assert.equal(pixels.length,width*height);
  return pixels;
}

test("shifted world, column-major parent, rotated and reflected shared mesh", () => {
  const camera = lens();
  camera.world[0][3] = 3;
  camera.world[1][3] = 5;
  camera.world[2][3] = 1;
  const q = Math.SQRT1_2;
  const source = glb([
    node("base",0,{children:[1,2],matrix:[1,0,0,0,0,1,0,0,0,0,1,0,3,1,-7,1]}),
    node("left",0,{translation:[-.5,0,.5],rotation:[0,0,q,q],scale:[1,.5,1]}),
    node("right",0,{translation:[.5,0,.7],scale:[-.5,1,1]}),
  ],[[square(0)]]);
  const expected = (a,b) => Array.from({length:48}, (_,i) => i%8 < 4 ? a : b);
  assert.deepEqual(decode(pick(camera,[source])),expected("left","right"));
  assert.deepEqual(decode(pick(camera,[source],["left"])),expected("base","right"));
  assert.deepEqual(decode(pick(camera,[source],["base","left"])),expected("","right"));
});

test("two files share depth, every index width and both windings", () => {
  const background = glb([node("back",0)],[[{...square(-2),size:4}]]);
  const source = glb([node("face",0)],[[{
    ...square(-1),indices:[2,1,0],size:1,
  },{...square(-1),indices:[3,2,0],size:2}]]);
  for (const files of [[background,source],[source,background]]) {
    const result = pick(lens(), files);
    assert.deepEqual(result.ids,["","face"]);
    assert.deepEqual(decode(result),Array(48).fill("face"));
  }
  assert.deepEqual(pick(lens(),[background,source],["face"]).ids,["","back"]);
});

test("three independent assemblies share a pixel grid and an omission list", () => {
  const base = glb([node("floor",0)], [[square(-4)]]);
  const cover = glb([node("panel",0,{scale:[.5,1,1]})], [[square(-2)]]);
  const foreground = glb([node("hook",0,{translation:[-.75,0,0],scale:[.25,1,1]})], [[square(-1)]]);
  const expected = Array.from({length:48}, (_,i) => ["hook","panel","panel","floor"][(i%8)>>1]);
  for (const files of [[base,cover,foreground],[foreground,base,cover]]) {
    assert.deepEqual(decode(pick(lens(),files)),expected);
    assert.deepEqual(decode(pick(lens(),files,["panel"])),expected.map(v=>v==="panel"?"floor":v));
  }
  assert.throws(()=>pick(lens(),[]),/at least one/);
  assert.throws(()=>pick(lens(),[base,cover,base]),/duplicate/);
});

test("CLI accepts three paths with a final mask and preserves an existing output", () => {
  const fs = require("node:fs"), path = require("node:path");
  const dir = fs.mkdtempSync(path.join(require("node:os").tmpdir(),"pcf-pick-"));
  const files = ["lens.json","map.json","a.glb","b.glb","c.glb","omit.json"].map(n=>path.join(dir,n));
  const [camera,output,a,b,c,mask] = files;
  try {
    fs.writeFileSync(camera,JSON.stringify(lens()));
    [a,b,c].forEach((f,i)=>fs.writeFileSync(f,glb([node("p"+i,0)],[[square(i-3)]])));
    fs.writeFileSync(mask,JSON.stringify(["p2"]));
    const args = [camera,output,a,b,c,"--omit",mask];
    main(args);
    assert.deepEqual(decode(JSON.parse(fs.readFileSync(output,"utf8"))),Array(48).fill("p1"));
    assert.throws(()=>main(args),/new output/);
    assert.throws(()=>main([camera,output,"--omit",mask]),/Usage/);
  } finally {
    for (const file of files) if (fs.existsSync(file)) fs.unlinkSync(file);
    fs.rmdirSync(dir);
  }
});

test("shared diagonal has deterministic ownership and no cracks", () => {
  const a = glb([node("a",0)],[[{...square(),indices:[0,1,2]}]]);
  const b = glb([node("b",0)],[[{...square(),indices:[3,2,0]}]]);
  const camera = lens("PERSP",9,9);
  const image = decode(pick(camera,[a,b]));
  assert.ok(image.every(Boolean));
  assert.deepEqual(image,decode(pick(camera,[b,a])));
  assert.equal(image[0],"b");
  assert.equal(image[80],"a");
});

test("RLE splits runs over 65535 pixels across scanlines and reserves zero", () => {
  const camera = lens("ORTHO",512,257);
  const source = glb([node("flat",0)],[[square()]]);
  for (const omit of [[],["flat"]]) {
    const result = pick(camera,[source],omit);
    const index = omit.length ? 0 : 1;
    assert.deepEqual([...Buffer.from(result.rle,"base64")],
      [255,255,index,0,255,255,index,0,2,2,index,0]);
    assert.ok(decode(result).every(id => id === (index ? "flat" : "")));
  }
});

// Independent centre-ray intersection in camera coordinates. No projection,
// clipping, edge equations or depth interpolation from the picker are reused.
const sub = (a,b) => a.map((v,i) => v-b[i]);
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const cross = ([a,b,c],[u,v,w]) => [b*w-c*v,c*u-a*w,a*v-b*u];
function hit(origin, direction, triangle) {
  const [a,b,c] = triangle;
  const e = sub(b,a), f = sub(c,a);
  const p = cross(direction,f), s = sub(origin,a), q = cross(s,e);
  const determinant = dot(e,p);
  const u = dot(s,p)/determinant, v = dot(direction,q)/determinant;
  const distance = dot(f,q)/determinant;
  return u >= 0 && v >= 0 && u+v <= 1 && distance >= .032 ? distance : Infinity;
}

for (const type of ["PERSP","ORTHO"]) {
  test(type+" agrees with centre rays across near and side planes, occlusion and lens shift", () => {
    const camera = lens(type,53,47);
    const c = Math.cos(.43), s = Math.sin(.43);
    camera.world = [[c,0,-s,3],[-s,0,-c,6],[0,1,0,-1],[0,0,0,1]];
    camera.plane = [[.92,.66,-.77],[-.69,-.52,-.77],[.92,-.52,-.77],[-.69,.66,-.77]];
    const triangles = [
      [[-4.3,1.6,-3.2],[-3.5,-4.1,-3.2],[4.8,.27,-3.2]],
      [[-1.1,-.55,-1],[1.26,-.22,-8.2],[.43,1.1,-.53]],
      [[-.31,-.5,-.26],[.83,.75,-1.7],[.15,-.068,.17]],
      [[-.106,.04,-.1],[.09,.077,-.15],[.015,.011,-.012]],
      [[-.93,-.69,-.014],[1.04,-.2,-.025],[.21,.83,-.03]],
      [[.43,-.11,.3],[1.12,-.28,.1],[.95,.4,.02]],
    ];
    const world = triangles.map(tri => tri.map(([x,y,z]) =>
      [3+c*x-s*z,y-1,s*x+c*z-6].map(Math.fround)));
    const local = world.map(tri => tri.map(([x,y,z]) =>
      [c*(x-3)+s*(z+6),y+1,-s*(x-3)+c*(z+6)]));
    const source = glb(world.map((_,i) => node("t"+i,i)),
      world.map(points => [{points}]),world.map((_,i) => i));
    const image = decode(pick(camera,[source]));
    for (let row = 0; row < camera.height; row++) {
      for (let col = 0; col < camera.width; col++) {
        const x = -.69+1.61*(col+.5)/camera.width;
        const y = .66-1.18*(row+.5)/camera.height;
        const origin = type === "ORTHO" ? [x,y,0] : [0,0,0];
        const direction = type === "ORTHO" ? [0,0,-1] : [x/.77,y/.77,-1];
        const depths = local.map(tri => hit(origin,direction,tri));
        const first = Math.min(...depths);
        const id = first < Infinity ? "t"+depths.indexOf(first) : "";
        assert.equal(image[row*camera.width+col],id,"pixel "+col+","+row);
      }
    }
    assert.ok(image.includes("t3"));
    assert.ok(!image.includes("t4") && !image.includes("t5"));
  });
}

test("unsafe or malformed source data fails without following external references", () => {
  const source = glb([node("part",0)],[[square()]]);
  function reject(edit, error) {
    assert.throws(() => pick(lens(),[glb([node("part",0)],[[square()]],[0],edit)]),error);
  }
  assert.throws(() => main([]),/Usage/);
  assert.throws(() => pick(lens(),[source,source]),/duplicate/);
  assert.throws(() => pick(lens(),[source],["unknown"]),/Unknown omitted/);
  assert.throws(() => pick(lens(),[source],[1]),/array of PCF IDs/);
  assert.throws(() => pick({...lens(),type:"PANO"},[source]),/camera type/);
  assert.throws(() => pick(lens(),[source.subarray(0,-1)]),/binary/);
  reject(doc => {doc.nodes[0].children = [0];},/repeated/);
  reject(doc => {doc.nodes[0].name = "fake"; delete doc.nodes[0].extras;},/PCF ID/);
  reject(doc => {doc.buffers[0].uri = "missing.bin";},/local glTF/);
  reject(doc => {doc.accessors[0].count = 1000;},/outside/);
  reject(doc => {doc.meshes[0].primitives[0].mode = 5;},/plain triangles/);
  assert.throws(() => pick(lens(),[glb([node("part",0)],[[{
    ...square(), indices:[0,1,6],
  }]])]),/index out of range/);
});
