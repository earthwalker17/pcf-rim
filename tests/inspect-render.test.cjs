// SPDX-License-Identifier: MIT
"use strict";

// Run with node --test tests/inspect-render.test.cjs. All geometry is generated
// here. The WebGL call recorder checks resource lifetime and shader inputs,
// leaving actual shader compilation and image review to a WebGL2 browser.
const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");
const renderer = require("../tools/inspect-render.js");

const panel = (id, props = {}) => ({
  name:"Repeated display name", mesh:0, ...props,
  extras:{pcf_id:id, pcf_role:"panel", pcf_evidence:"example", pcf_source:"Fixture"},
});
const root = children => ({extras:{pcf_id:"mount"}, children});
const plates = () => [
  root([1,2]), panel("far", {translation:[0,0,-1]}), panel("near", {translation:[0,0,1]}),
];

function sample(nodes = plates(), alter = () => {}, size = 2) {
  const doc = {
    asset:{version:"2.0"}, scene:0, scenes:[{nodes:[0]}], nodes, buffers:[],
    bufferViews:[], accessors:[], materials:[
      {name:"Base", pbrMetallicRoughness:{baseColorFactor:[.2,.4,.6,1], metallicFactor:.67, roughnessFactor:.37}},
      {name:"Insert", emissiveFactor:[.125,.25,.5],
        extensions:{KHR_materials_emissive_strength:{emissiveStrength:2}}},
    ],
    meshes:[{primitives:[
      {attributes:{POSITION:0, NORMAL:1}, indices:2, material:0},
      {attributes:{POSITION:3}, material:1},
    ]}],
  };
  // Two opposite windings. Attributes and indices start inside padded views.
  const data = Buffer.alloc(144);
  const points = [[-1,-1,0], [1,-1,0], [1,1,0], [-1,-1,0], [-1,1,0], [1,1,0]];
  points.forEach((p,i) => {
    const off = i < 3 ? 8+i*24 : 104+(i-3)*12;
    p.forEach((v,j) => data.writeFloatLE(v, off+j*4));
    if (i < 3) data.writeFloatLE(1, off+20);
  });
  for (let i = 0; i < 3; i++) data.writeUIntLE(i, 84+size*(i+1), size);
  doc.buffers.push({byteLength:data.length});
  doc.bufferViews.push(
    {buffer:0,byteOffset:4,byteLength:76,byteStride:24},
    {buffer:0,byteOffset:84,byteLength:16},
    {buffer:0,byteOffset:104,byteLength:36},
  );
  const xyz = {count:3,type:"VEC3",componentType:5126};
  doc.accessors.push(
    {...xyz,bufferView:0,byteOffset:4}, {...xyz,bufferView:0,byteOffset:16},
    {count:3,type:"SCALAR",componentType:{1:5121,2:5123,4:5125}[size],bufferView:1,byteOffset:size},
    {...xyz,bufferView:2},
  );
  alter(doc, data);
  return encode(doc, data);
}

function encode(doc, data) {
  const json = Buffer.from(JSON.stringify(doc));
  const start = 20 + Math.ceil(json.length/4)*4;
  const glb = Buffer.alloc(start+8+data.length, 32);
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

// Two nested shells share one indexed cube. A cut through their centre removes
// both near faces and exposes the interior of the smaller one.
function shells(transform = {}) {
  const indices = [
    0,2,3,0,3,1, 4,5,7,4,7,6, 0,4,6,0,6,2,
    1,3,7,1,7,5, 0,1,5,0,5,4, 2,6,7,2,7,3,
  ];
  const data = Buffer.alloc(96 + indices.length);
  for (let i = 0; i < 8; i++) {
    for (let d = 0; d < 3; d++) data.writeFloatLE(i & (1<<d) ? 1 : -1, 12*i + 4*d);
  }
  data.set(indices,96);
  return encode({
    asset:{version:"2.0"}, scenes:[{nodes:[0]}], scene:0,
    nodes:[{...root([1,2]),...transform}, panel("outer"), panel("inner",{scale:[-.35,.35,.35]})],
    buffers:[{byteLength:data.length}],
    bufferViews:[{buffer:0,byteLength:96}, {buffer:0,byteOffset:96,byteLength:indices.length}],
    accessors:[
      {type:"VEC3",componentType:5126,count:8,bufferView:0,min:[-1,-1,-1],max:[1,1,1]},
      {type:"SCALAR",componentType:5121,count:indices.length,bufferView:1},
    ],
    meshes:[{primitives:[{attributes:{POSITION:0},indices:1}]}],
  }, data);
}

function close(actual, expected) {
  assert.equal(actual.length, expected.length);
  actual.forEach((v,i) => assert.ok(Math.abs(v-expected[i]) < 1e-6, [actual, expected].join(" != ")));
}

const canvas = () => ({clientWidth:400, clientHeight:200, getContext:() => null});
const s = Math.SQRT1_2;
const transformed = () => [
  {...root([1,2]),translation:[2,-3,4],rotation:[0,0,s,s],scale:[-2,3,.5]},
  panel("unit", {translation:[1,2,6]}),
  panel("copy", {matrix:[1,0,0,0,.5,1,0,0,0,0,2,0,-2,0,4,1]}),
];

test("classic browser script and CommonJS expose the same API without a DOM", () => {
  assert.equal(globalThis.PCFRenderer, renderer);
  const sandbox = {};
  vm.runInNewContext(fs.readFileSync(require.resolve("../tools/inspect-render.js"), "utf8"), sandbox);
  assert.equal(typeof sandbox.PCFRenderer.create, "function");
  assert.equal(sandbox.PCFRenderer.create(null).available, false);
});

test("matrix and TRS ancestors, shared meshes, duplicate names and distinct stable IDs", () => {
  const view = renderer.create(canvas());
  assert.equal(view.available, false);
  for (const width of [1,2,4]) {
    const bytes = sample(transformed(), () => {}, width);
    const odd = Buffer.concat([Buffer.alloc(3),bytes]).subarray(3);
    const rows = view.load(width === 2 ? bytes.buffer : odd);
    assert.equal(rows.length, 2);
    assert.deepEqual(rows.map(r => [r.id,r.parent,r.role,r.evidence,r.source,r.triangles]), [
      ["unit","mount","panel","example","Fixture",2],
      ["copy","mount","panel","example","Fixture",2],
    ]);
    assert.deepEqual(rows[0].materials, ["Base","Insert"]);
    close(rows[0].bounds.flat(), [-7,-7,7,-1,-3,7]);
    close(rows[1].bounds.flat(), [-1,-2,6,5,4,6]);
    view.show({selected:"unit", only:true});
    view.direction("front");
    assert.equal(view.pick(200,100), "unit");
  }
  const [sole] = view.load(sample([panel("solo")]));
  assert.equal(sole.parent, null);
  view.dispose();
});

test("branches follow actual parents across group and mesh nodes, including shared geometry", () => {
  const view = renderer.create(null);
  const support = id => ({extras:{pcf_id:id}});
  const unit = sample([root([1,2,6]), panel("arm.fitting"), {...support("gimbal"),children:[3]},
    panel("arm",{children:[4,5]}), panel("bolt"), panel("pad"), support("unused")]);
  view.load(unit);
  assert.deepEqual(view.branches("pad"), [
    {id:"arm",count:3}, {id:"gimbal",count:3}, {id:"mount",count:4},
  ]);
  assert.deepEqual(view.branches("arm.fitting"), [{id:"mount",count:4}]);
  assert.deepEqual(view.members("unused"), []);
  assert.deepEqual(view.members("gimbal"), ["arm","bolt","pad"]);
  assert.equal(view.branches("arm")[0].id, "arm");
  const ids = view.members("arm");
  ids.push("arm.fitting");
  assert.equal(view.members("arm").length, 3);
  assert.throws(() => view.load(sample([root([1,1]),panel("broken")])));
  assert.deepEqual(view.members("mount"), ["arm.fitting","arm","bolt","pad"]);
  view.load(sample([panel("unit")]));
  assert.deepEqual(view.branches("unit"), []);
  assert.throws(() => view.members("mount"), /Unknown node/);
  assert.throws(() => view.branches("arm"), /Unknown node/);
  view.dispose();
  assert.throws(() => view.members("unit"));
});

test("a separate scene root is never treated as a descendant", () => {
  const view = renderer.create(canvas());
  view.load(sample([root([1]),panel("part"),panel("mount.panel")], doc => doc.scenes[0].nodes.push(2)));
  assert.deepEqual(view.members("mount"), ["part"]);
  assert.deepEqual(view.branches("mount.panel"), []);
  assert.equal(view.branches("part")[0].count, 1);
  view.dispose();
});

test("front, back, module left, module right and top choose the closest face", () => {
  const view = renderer.create(canvas());
  for (const [axis, rotation, positive, negative] of [
    [[0,0,1],[0,0,0,1],"front","back"],
    [[1,0,0],[0,s,0,s],"left","right"],
    [[0,1,0],[-s,0,0,s],"top",null],
  ]) {
    view.load(sample([root([1,2]),
      panel("minus", {translation:axis.map(x => -x),rotation,scale:[1,1,.03]}),
      panel("plus", {translation:axis,rotation,scale:[1,1,20]})]));
    view.direction(positive);
    assert.equal(view.pick(165,65), "plus");
    assert.equal(view.pick(235,135), "plus");
    if (negative) {
      view.direction(negative);
      assert.equal(view.pick(200,100), "minus");
    }
    view.show({hidden:["minus","plus"]});
    view.fit();
    assert.equal(view.pick(200,100), null);
  }
  view.dispose();
});

test("CPU picks use CSS coordinates and visible triangles, including unindexed back faces", () => {
  const c = canvas(), view = renderer.create(c);
  view.load(sample());
  view.direction("front");
  assert.equal(view.pick(110,100), null);
  assert.equal(view.pick(170,70), "near");
  assert.equal(view.pick(215,145), "near");
  view.show({hidden:["near"]});
  assert.equal(view.pick(200,100), "far");
  view.show({selected:"near", only:true});
  assert.equal(view.pick(200,100), null);
  view.show({hidden:[], finish:"evidence", mark:false});
  assert.equal(view.pick(200,100), "near");
  view.pan(150,-30);
  assert.equal(view.pick(200,100), null);
  assert.equal(view.pick(350,70), "near");
  view.fit();
  view.zoom(2);
  assert.equal(view.pick(110,100), "near");
  view.direction("front");
  view.orbit(200,0);
  assert.equal(view.pick(200,100), "near");
  view.show({only:false});
  assert.equal(view.pick(200,100), "far");
  c.clientWidth = 700;
  c.clientHeight = 360;
  view.resize();
  assert.equal(view.pick(350,180), "far");
  assert.equal(view.pick(-1,100), null);
  view.dispose();
  view.dispose();
  assert.throws(() => view.fit(), /disposed/);
});

test("a section exposes the next hit in one mesh from either direction on every axis", () => {
  const view = renderer.create(canvas());
  view.load(shells());
  const pick = () => view.pick(200,100);
  for (const [camera, axis, sign] of [
    ["front",2,1], ["back",2,-1], ["left",0,1], ["right",0,-1], ["top",1,1], [null,1,-1],
  ]) {
    view.direction(camera || "front");
    if (!camera) view.orbit(0,-100);
    const clip = (level, side) => view.show({section:{axis,level,side}});
    assert.equal(pick(), "outer");
    clip(0,-sign);
    assert.equal(pick(), "inner");
    clip(-.45*sign,-sign);
    assert.equal(pick(), "outer");
    clip(-sign,-sign);
    assert.equal(pick(), "outer", "far boundary is inclusive");
    clip(-1.01*sign,-sign);
    assert.equal(pick(), null);
    clip(sign,sign);
    assert.equal(pick(), "outer", "near boundary is inclusive");
    clip(1.01*sign,sign);
    assert.equal(pick(), null);
    view.show({section:null});
  }
  view.dispose();
});

test("a parallel ray uses its world position and a sloping face is clipped per hit", () => {
  const view = renderer.create(canvas());
  view.load(sample([root([1,2]),panel("flat",{translation:[4,2,6]}),
    panel("slope",{matrix:[1,0,.5,0, 0,1,0,0, 0,0,1,0, 4,2,7,1]})]));
  view.direction("front");
  const row = () => [170,200,230].map(x => view.pick(x,100));
  view.show({section:{axis:0,level:4,side:1}});
  assert.deepEqual(row(), [null,"slope","slope"]);
  view.show({section:{axis:0,level:4,side:-1}});
  assert.deepEqual(row(), ["slope","slope",null]);
  view.show({section:{axis:2,level:7,side:-1}});
  assert.deepEqual(row(), ["slope","slope","flat"]);
  view.show({section:{axis:2,level:7,side:1}});
  assert.deepEqual(row(), [null,"slope","slope"]);
  view.dispose();
});

test("a scaled face at the section level belongs to both closed half spaces", () => {
  const view = renderer.create(canvas());
  for (const z of [.17,.35,.67,1.3,2.7,15.25]) {
    view.load(shells({translation:[0,0,3.25],scale:[1.6,1.9,z]}));
    view.direction("front");
    for (const side of [-1,1]) {
      const level = 3.25 + side*z;
      view.show({section:{axis:2,level,side}});
      assert.equal(view.pick(200,100),"outer", "scale " + z + " side " + side);
      view.show({section:{axis:2,level:level + side*1e-9,side}});
      assert.equal(view.pick(200,100),null);
    }
  }
  view.dispose();
});

test("the plane stays in world space through orbit, zoom and pan on transformed instances", () => {
  const view = renderer.create(canvas());
  view.load(shells({translation:[3,-2,5],rotation:[0,0,s,s],scale:[-1.5,2,.4]}));
  view.orbit(23,-13);
  view.zoom(1.6);
  view.pan(31,-12);
  view.show({section:{axis:2,level:5,side:-1}});
  assert.equal(view.pick(231,88), "inner");
  view.orbit(200,0);
  assert.equal(view.pick(231,88), "outer");
  view.show({section:{axis:2,level:5,side:1}});
  assert.equal(view.pick(231,88), "inner");
  view.dispose();
});

test("invalid section updates and failed loads leave the old view intact", () => {
  const view = renderer.create(canvas());
  view.load(sample());
  view.direction("front");
  const section = {axis:2,level:0,side:-1};
  view.show({section});
  section.side = 1;
  view.show({finish:"clay"});
  assert.equal(view.pick(200,100), "far");
  for (const invalid of [undefined,false,0,[],{}, {axis:2,level:0}, {axis:1,side:-1},
    ...[-1,.5,3,"0",null].map(axis => ({...section,axis})),
    ...[true,0,2,"-1"].map(side => ({...section,side})),
    ...[NaN,Infinity,-Infinity,null,"1"].map(level => ({...section,level}))]) {
    assert.throws(() => view.show({section:invalid,hidden:["far"]}), /section/);
    assert.equal(view.pick(200,100), "far");
  }
  assert.throws(() => view.load(sample().subarray(1)));
  assert.equal(view.pick(200,100), "far");
  view.load(sample());
  view.direction("front");
  assert.equal(view.pick(200,100), "near");
  view.dispose();
});

test("sectionData traces original visible instances only on request without a GPU", t => {
  const saved = globalThis.PCFSection;
  t.after(() => {
    if (saved === undefined) delete globalThis.PCFSection;
    else globalThis.PCFSection = saved;
  });
  delete globalThis.PCFSection;
  const view = renderer.create(canvas());
  const rows = view.load(sample(transformed()));
  assert.equal(view.sectionData(), null);
  // No surface survives this cut. Both unmodified objects still go to trace.
  const section = {axis:2,level:20,side:1};
  view.show({section});
  assert.equal(view.pick(200,100), null);
  assert.throws(() => view.sectionData(), /unavailable/);
  const calls = [], result = {segments:0};
  globalThis.PCFSection = {trace(objects, plane) {
    calls.push(objects);
    assert.deepEqual(plane,section);
    assert.ok(Object.isFrozen(plane));
    return result;
  }};
  view.show({mark:false,finish:"evidence"});
  assert.equal(calls.length,0);
  assert.equal(view.sectionData(),result);
  const [first,second] = calls[0];
  assert.equal(first.row,rows[0]);
  assert.equal(second.row,rows[1]);
  assert.equal(first.mesh,second.mesh);
  assert.equal(first.mesh.parts.length,2);
  close(first.transform.slice(12,15),[-4,-5,7]);
  close(first.mesh.parts[0].position,[-1,-1,0, 1,-1,0, 1,1,0]);
  view.show({hidden:["unit"]});
  view.sectionData();
  assert.deepEqual(calls[1],[second]);
  view.show({only:true,selected:"unit"});
  view.sectionData();
  assert.deepEqual(calls[2],[]);
  view.show({hidden:[]});
  view.sectionData();
  assert.equal(calls[3].length,1);
  assert.equal(calls[3][0],first);
  view.show({section:null});
  assert.equal(view.sectionData(),null);
  assert.equal(calls.length,4);
  view.dispose();
  assert.throws(() => view.sectionData(), /disposed/);
});

test("a gap inside a box stays unpickable and invalid files preserve the old selection", () => {
  const view = renderer.create(canvas());
  view.load(sample([panel("solo")], d => d.meshes[0].primitives.pop()));
  view.direction("front");
  assert.equal(view.pick(155,65), null);
  assert.equal(view.pick(245,135), "solo");
  for (const damage of [
    d => { d.nodes[1].extras.pcf_id = "near"; },
    d => { delete d.nodes[2].extras.pcf_id; },
    d => { d.nodes[2].children = [0]; },
    d => { d.nodes[0].children = [1]; },
    d => { d.nodes[2].scale = [0,1,1]; },
    d => { d.nodes[2].matrix = new Array(16).fill(0); },
    d => { d.nodes[2].rotation = [1,1,1,1]; },
    d => { d.accessors[0].count = 999; },
    d => { d.accessors[2].count = 2; },
    d => { d.buffers[0].uri = "external.bin"; },
    d => { d.animations = [{}]; },
    d => { d.meshes[0].primitives[0].mode = 1; },
    (_,data) => data.writeUInt16LE(3,86),
    (_,data) => data.writeFloatLE(Infinity,8),
  ]) assert.throws(() => view.load(sample(plates(), damage)));
  assert.throws(() => view.load(sample().subarray(2)), /header/);
  assert.throws(() => view.direction("unknown"), /direction/);
  assert.throws(() => view.zoom(0), /zoom/);
  assert.equal(view.pick(245,135), "solo");
  view.dispose();
});

function recordingContext() {
  const calls = [], live = new Set();
  const methods = {
    getParameter:() => 4096,
    getShaderParameter:() => true,
    getProgramParameter:() => true,
    checkFramebufferStatus:() => "FRAMEBUFFER_COMPLETE",
    getUniformLocation:(_, name) => name,
  };
  const gl = new Proxy(methods, {get(target, name) {
    if (name in target) return target[name];
    if (/^[A-Z_0-9]+$/.test(name)) return name;
    return (...args) => {
      calls.push([name, ...args]);
      if (name.startsWith("create")) {
        const value = {kind:name.slice(6)};
        live.add(value);
        return value;
      }
      if (name.startsWith("delete")) assert.ok(live.delete(args[0]), name);
    };
  }});
  const find = (name, field) => calls.filter(c => c[0] === name && (!field || c[1] === field));
  return {gl, calls, find, live};
}

test("WebGL uses shared buffers, inverse-transpose normals, material factors and two-sided draws", () => {
  const {gl, calls, live, find} = recordingContext();
  const c = canvas();
  c.getContext = name => name === "webgl2" ? gl : null;
  const view = renderer.create(c);
  assert.equal(view.available, true);
  view.load(sample(transformed()));
  assert.equal(find("bufferData").length, 2);
  assert.deepEqual(find("vertexAttribPointer").map(call => call.at(-1)), [0,36,72]);
  const coordinates = find("bufferData","ARRAY_BUFFER")[0][2];
  close(new Float32Array(coordinates.buffer).slice(0,6), [-1,-1,0,1,-1,0]);
  assert.equal(find("createVertexArray").length, 2);
  assert.equal(find("drawElements").length, 4);
  assert.equal(find("drawArrays").length, 4);
  assert.equal(find("clearColor")[0][4], 0);
  const matrices = find("uniformMatrix3fv","uNormal");
  close(matrices[0][3], [0,-.5,0,-1/3,0,0,0,0,2]);
  close(matrices[1][3], [1/6,-.5,0,-1/3,0,0,0,0,1]);
  close(find("uniform3fv","uBase")[0][2], [.2,.4,.6]);
  close(find("uniform3fv","uEmission")[1][2], [.25,.5,1]);
  close(find("uniform3f","uSurface")[0].slice(2), [.67,.37,0]);
  assert.equal(find("uniform1i","uMaterial").at(-1)[2],1);
  assert.ok(find("uniform3f","uOcclusion").at(-1)[4] > 0);
  calls.length = 0;
  view.show({only:true,selected:"copy",finish:"clay",mark:true});
  assert.equal(find("drawElements").length, 2);
  assert.equal(find("bufferData").length, 0);
  assert.equal(find("uniform3f","uSurface")[0][4], 1);
  assert.equal(find("uniform1i","uMaterial").at(-1)[2],0);
  const gold = find("uniform3fv","uBase").at(-1)[2];
  assert.ok(gold[0] > gold[1] && gold[1] > gold[2]);
  view.show({mark:false});
  assert.equal(find("drawElements").length, 3, "an unchanged view reuses the depth pass");
  const clay = find("uniform3fv","uBase").at(-1)[2];
  assert.notDeepEqual(gold,clay);
  view.show({finish:"evidence"});
  assert.notDeepEqual(find("uniform3fv","uBase").at(-1)[2],clay);
  assert.equal(find("bufferData").length, 0);
  view.load(sample());
  assert.equal(find("deleteBuffer").length, 2);
  assert.equal(find("deleteVertexArray").length, 2);
  view.dispose();
  assert.equal(live.size, 0);
  assert.equal(view.available, false);
});

test("both WebGL passes clip in world space and only plane changes invalidate section depth", () => {
  const {gl,calls,find,live} = recordingContext();
  const view = renderer.create({...canvas(), getContext:() => gl});
  view.load(shells());
  const shaders = find("shaderSource").map(call => call[2]);
  assert.equal(shaders.filter(src => src.includes("if (sectionDistance < 0.) discard;")).length,2);
  assert.equal(shaders.filter(src => src.includes("dot(uSection.xyz, world)")).length,2);
  const planes = () => find("uniform4fv","uSection").map(call => call[2]);
  assert.deepEqual(planes().at(-1),[0,0,0,1]);
  const section = {axis:1,level:.25,side:-1};
  for (const [options,plane,passes] of [
    [{section}, [0,-1,0,.25], 2],
    [{finish:"clay"}, [0,-1,0,.25], 1],
    [{section:{...section}}, [0,-1,0,.25], 1],
    [{section:{...section,level:.5}}, [0,-1,0,.5], 2],
    [{section:{...section,level:.5,axis:0}}, [-1,0,0,.5], 2],
    [{section:{axis:0,level:.5,side:1}}, [1,0,0,-.5], 2],
    [{section:{axis:0,level:Number.MAX_VALUE,side:1}}, [0,0,0,-1], 2],
    [{section:{axis:0,level:Number.MAX_VALUE,side:-1}}, [0,0,0,1], 2],
    [{section:null}, [0,0,0,1], 2],
  ]) {
    calls.length = 0;
    view.show(options);
    assert.deepEqual(planes(),Array(passes).fill(plane));
    assert.equal(find("drawElements").length,2*passes);
    assert.equal(find("bufferData").length,0);
  }
  calls.length = 0;
  assert.throws(() => view.show({section:{...section,side:0}}),/section/);
  assert.equal(calls.length,0);
  view.show({section});
  view.load(shells());
  assert.deepEqual(planes().at(-1),[0,0,0,1]);
  view.dispose();
  assert.equal(live.size,0);
});

test("DPR, context loss and restoration keep the same pick and remove event handlers", () => {
  const saved = globalThis.devicePixelRatio;
  globalThis.devicePixelRatio = 2;
  try {
    const events = new Map(), c = canvas();
    let context = recordingContext();
    c.getContext = () => context.gl;
    c.addEventListener = (name, fn) => events.set(name,fn);
    c.removeEventListener = name => events.delete(name);
    const view = renderer.create(c);
    assert.deepEqual([c.width,c.height],[800,400]);
    view.load(sample());
    view.direction("front");
    view.show({hidden:["near"],section:{axis:2,level:-.5,side:-1}});
    assert.equal(view.pick(200,100),"far");
    let prevented = false;
    events.get("webglcontextlost")({preventDefault() { prevented = true; }});
    assert.ok(prevented && !view.available);
    assert.equal(view.pick(200,100),"far");
    context = recordingContext();
    events.get("webglcontextrestored")();
    assert.ok(view.available);
    assert.equal(context.find("drawElements").length,2);
    assert.deepEqual(context.find("uniform4fv","uSection").at(-1)[2],[0,0,-1,-.5]);
    assert.equal(view.pick(200,100),"far");
    view.dispose();
    assert.equal(events.size,0);
    assert.equal(context.live.size,0);
  } finally {
    if (saved === undefined) delete globalThis.devicePixelRatio;
    else globalThis.devicePixelRatio = saved;
  }
});

test("packed indices retain byte offsets and copies do not allocate additional GPU geometry", () => {
  const {gl, find, live} = recordingContext();
  const view = renderer.create({...canvas(), getContext:() => gl});
  const copies = Array.from({length:128}, (_, i) => panel("unit." + i, {translation:[0,0,i]}));
  const rows = view.load(sample([root(copies.map((_, i) => i+1)), ...copies], d => {
    d.accessors.push({...d.accessors[2]});
    d.meshes[0].primitives[1].indices = 4;
  },1));
  assert.equal(rows.length, copies.length);
  assert.equal(find("bufferData").length,2);
  assert.equal(find("createVertexArray").length,2);
  assert.deepEqual(find("drawElements").slice(0,4).map(c => c.at(-1)), [0,4,0,4]);
  view.direction("front");
  assert.equal(view.pick(200,100), "unit.127");
  view.dispose();
  assert.equal(live.size,0);
});
