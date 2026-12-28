// SPDX-License-Identifier: MIT
// node --test tests/paint-raster.test.cjs
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");
const raster = require("../tools/paint-raster.js");
const {prepare, draw} = raster;
const identity = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
const options = {width:100, height:80};
const colors = [{name:"Red",color:"#ff0000"},{name:"Blue",color:"#0000ff"}];
const pixel = (frame,x,y) => Array.from(frame.rgba.subarray(4*(frame.width*y+x),4*(frame.width*y+x+1)));
const near = (actual,expected,tolerance=1e-6) => assert(Math.abs(actual-expected)<tolerance,
  "Expected "+expected+" within "+tolerance+", got "+actual);

function mesh(points, uv, triangles, slots, normal=[0,0,1]) {
  return {
    position:new Float32Array(points.flat()),
    normal:new Float32Array(points.flatMap(()=>normal)),
    uv:new Float32Array(uv.flat()),
    index:new Uint32Array(triangles.flat()),
    slot:new Uint16Array(slots), materials:colors,
  };
}

function square(slots=[0,1]) {
  return mesh([[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]],
    [[0,1],[1,1],[1,0],[0,0]], [[0,1,2],[0,2,3]],slots);
}

function twoFaces(front, back) {
  const uv = [[0,1],[1,1],[.5,0]];
  return mesh([...front,...back], [...uv,...uv], [[0,1,2],[3,4,5]], [0,1]);
}

test("classic script and CommonJS expose the same two synchronous operations", () => {
  const browser = {};
  vm.runInNewContext(fs.readFileSync(require.resolve("../tools/paint-raster.js"),"utf8"),browser);
  assert.equal(globalThis.PcfPaintRaster,raster);
  assert.deepEqual(Object.keys(browser.PcfPaintRaster).sort(),["draw","prepare"]);
  const obj=browser.PcfPaintRaster.prepare(square(),identity);
  assert.equal(browser.PcfPaintRaster.draw(obj,options).triangle.length,8000);
});

test("islands weld exact UV and geometric edges across materials and split normals", () => {
  const corners = [[0,0],[1,0],[0,1], [-0,1],[1,1],[0,2], [1,0],[1,1],[0,1],
    [1,1],[2,1],[2,2]];
  const m = mesh(corners.map(([x,y])=>[x,y,0]), corners.map(([x,y])=>[x/2,y/2]),
    [[0,1,2],[3,4,5],[6,7,8],[9,10,11]],[0,1,1,0]);
  m.normal.set([1,0,0],6*3);
  const linked = prepare(m,identity);
  assert(linked.chart instanceof Int32Array);
  assert.equal(linked.charts,2);
  // The fourth face touches a chart only at a point.
  assert.deepEqual([...linked.chart],[0,0,0,1]);
  m.uv[6*2] += 2**-24;
  assert.deepEqual([...prepare(m,identity).chart],[0,1,1,2]);
  m.uv[6*2] -= 2**-24;
  m.position[6*3+2] = 2**-24;
  assert.deepEqual([...prepare(m,identity).chart],[0,1,1,2]);
});

test("pixel centres interpolate glTF top-left UVs on both triangles without diagonal cracks", () => {
  const source=square(), original=structuredClone(source);
  const image=draw(prepare(source,identity),options);
  assert(image.rgba instanceof Uint8ClampedArray);
  assert(image.triangle instanceof Int32Array);
  assert(image.uv instanceof Float32Array);
  assert.equal(image.cutaway,false);
  assert.equal(image.focusVisible,false);
  let total=0;
  for (let y=0; y<80; ++y) for (let x=0; x<100; ++x) {
    const u=.5+(x+.5-50)/71.2, v=.5+(y+.5-40)/71.2, i=y*100+x;
    if (u<0 || u>1 || v<0 || v>1) {
      assert.equal(image.triangle[i],-1);
      assert.equal(image.rgba[4*i+3],0);
    } else {
      ++total;
      assert.notEqual(image.triangle[i],-1);
      if (Math.abs(u+v-1)>1e-8) assert.equal(image.triangle[i],u+v>1 ? 0 : 1);
      near(image.uv[2*i],u);
      near(image.uv[2*i+1],v);
      assert.equal(image.rgba[4*i+3],255);
    }
  }
  assert.equal(total,72*72);
  const top=pixel(image,34,18), bottom=pixel(image,64,58);
  assert(top[2]>top[0] && bottom[0]>bottom[2]);
  assert.deepEqual(source,original);
});

test("positive yaw and pitch view +X and +Y, and the back is double-sided", () => {
  const base=square(), front=draw(prepare(base,identity),options);
  for (const [rotation,yaw,pitch] of [
    [[0,0,-1,0, 0,1,0,0, 1,0,0,0, 0,0,0,1], Math.PI/2, 0],
    [[1,0,0,0, 0,0,-1,0, 0,1,0,0, 0,0,0,1], 0, Math.PI/2],
  ]) {
    const prepared=prepare(base,rotation);
    assert(draw(prepared,options).triangle.every(t=>t===-1));
    const rotated=draw(prepared,{...options,yaw,pitch});
    assert.deepEqual(rotated.triangle,front.triangle);
    assert.deepEqual(rotated.uv,front.uv);
  }
  const back=draw(prepare(base,identity),{...options,yaw:Math.PI});
  assert(back.triangle[4040]>=0);
  near(back.uv[2*4040],1-front.uv[2*4040]);
  near(back.uv[2*4040+1],front.uv[2*4040+1]);
});

test("column-major reflected scale transforms normals by inverse transpose", () => {
  const a=square(), b=square();
  for (let i=0; i<4; ++i) {
    a.normal.set([1,0,1],3*i);
    b.normal.set([-.5,0,2],3*i);
    b.position[3*i] *= -2;
  }
  const world=new Float64Array([-2,0,0,0, 0,1,0,0, 0,0,.5,0, 1e19,-1e19,1e19,1]);
  const actual=draw(prepare(a,world),options), expected=draw(prepare(b,identity),options);
  assert.deepEqual(actual.uv,expected.uv);
  assert.deepEqual(actual.rgba,expected.rgba);
  // Normalize before narrowing back to float32, even for very small transforms.
  const tiny=world.map((v,i)=>i<12 ? v*1e-24 : v);
  const normal=prepare(a,tiny).normal, reference=prepare(b,identity).normal;
  normal.forEach((v,index)=>near(v,reference[index]));
});

test("focus reveals a hidden triangle at its centroid without changing the manual view", () => {
  const prepared=prepare(twoFaces([[-1,-1,.7],[1,-1,.7],[0,1,.7]],
    [[-.3,-.24,0],[.3,-.24,0],[0,.24,0]]),identity);
  const before=draw(prepared,options);
  assert(before.triangle.includes(0));
  assert(!before.triangle.includes(1));
  const chosen=draw(prepared,{...options,focus:1,yaw:Math.PI,pitch:.2});
  assert(chosen.cutaway && chosen.focusVisible);
  assert(!chosen.triangle.includes(0));
  const centre=40*100+50;
  assert.equal(chosen.triangle[centre],1);
  near(chosen.uv[centre*2],.5);
  near(chosen.uv[centre*2+1],2/3);
  assert.deepEqual(chosen.triangle,draw(prepared,{...options,focus:1}).triangle);
  assert.equal(draw(prepared,{...options,focus:0}).cutaway,false);
  assert.deepEqual(draw(prepared,options),before);
});

test("a crossing surface is clipped per fragment and no cap is fabricated", () => {
  const object=prepare(twoFaces([[-.2,-.2,0],[.2,-.2,0],[0,.2,0]],
    [[-1,-.6,.5],[1,-.6,-.5],[0,1,0]]), identity);
  const view=draw(object,{width:81,height:81,focus:0});
  assert(view.cutaway && view.focusVisible);
  assert.equal(view.triangle[40*81+8],-1);
  assert.equal(view.triangle[40*81+40],0);
  assert.equal(view.triangle[40*81+72],1);
  const thin=twoFaces([[-1,0,0],[1,0,0],[0,1e-7,0]], [[0,0,0],[0,0,0],[0,0,0]]);
  assert(draw(prepare(thin,identity),{...options,focus:0}).focusVisible);
  assert(!draw(prepare(thin,identity),{...options,focus:1}).focusVisible);
});

test("texture sampling respects alpha, sRGB, orientation and premultiplied filtering", () => {
  const obj=prepare(square([1,1]),identity);
  const size={width:81,height:81};
  const layered = values => draw(obj,{...size,texture:{
    width:values.length/4,height:1,data:new Uint8ClampedArray(values),
  }});
  assert.deepEqual(layered([255,0,0,0]).rgba,draw(obj,size).rgba);
  const transparent=pixel(layered([0,255,0,0, 255,0,0,255]),40,40);
  const middle=pixel(layered([255,0,0,128]),40,40);
  assert(middle[0]>165 && middle[2]>165 && middle[1]<60);
  middle.forEach((v,i)=>near(transparent[i],v,2));
  const data=new Uint8ClampedArray([255,0,0,255, 0,255,0,255, 0,0,255,255, 255,255,0,255]);
  const image=draw(obj,{...size,texture:{data,width:2,height:2}});
  for (const [x,y,channel] of [[22,22,0],[58,22,1],[22,58,2]]) {
    const rgb=pixel(image,x,y);
    assert(rgb[channel]>210 && rgb[(channel+1)%3]<70);
  }
});

test("checker and chart highlighting preserve hit data", () => {
  const prepared=prepare(square(),identity);
  const image=draw(prepared,options);
  const marked=draw(prepared,{...options,highlight:0});
  const checker=draw(prepared,{...options,checker:true});
  for (const preview of [marked,checker]) {
    assert.notDeepEqual(preview.rgba,image.rgba);
    assert.deepEqual(preview.triangle,image.triangle);
    assert.deepEqual(preview.uv,image.uv);
  }
  assert.deepEqual(pixel(marked,14,40),[255,186,99,255]);
  const changed=draw(prepare(square([1,1]),identity),{...options,checker:true});
  assert.deepEqual(changed.rgba,checker.rgba);
});

test("invalid arrays, materials, transforms and render options fail before drawing", () => {
  for (const patch of [
    {index:new Uint32Array([0,1,10,1,0,3])}, {normal:new Float32Array(4)},
    {slot:new Uint16Array([1,3])}, {slot:new Uint16Array(1)},
    {uv:new Float32Array(8).fill(1.01)}, {position:new Float32Array(12).fill(NaN)},
    {normal:new Float32Array(12).fill(Infinity)}, {materials:[{name:"Bad",color:"blue"}]},
  ]) assert.throws(()=>prepare({...square(),...patch},identity));
  for (const world of [[], identity.map(()=>0), [...identity.slice(0,15),0]]) {
    assert.throws(()=>prepare(square(),world));
  }
  const obj=prepare(square(),identity);
  for (const patch of [
    {width:0}, {height:3.5}, {width:2**40}, {yaw:NaN}, {pitch:Infinity}, {highlight:1},
    {focus:2}, {focus:.5}, {checker:"true"}, {texture:{width:3,height:3,data:new Uint8ClampedArray(4)}},
  ]) assert.throws(()=>draw(obj,{...options,...patch}));
});
