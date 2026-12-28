// SPDX-License-Identifier: MIT
// Run with gltf-validator installed as described in docs/quickstart.md.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const {test} = require('node:test');
const check = path.resolve(__dirname, '..', 'tools', 'check_khronos.cjs');
let skip = false;
try {
  require.resolve('gltf-validator');
} catch (error) {
  if (error.code !== 'MODULE_NOT_FOUND') throw error;
  skip = 'Optional gltf-validator dependency is unavailable';
}

// Each drawable has a UV set ready for future painting. The validator
// announces every unused UV before checking the actual position values.
function assessment(count, mismatch = false) {
  const array = Buffer.alloc(60);
  [0,0,0, 1,0,0, 0,1,0, 0,0, 1,0, 0,1].forEach((x,i) => array.writeFloatLE(x,4*i));
  const doc = {
    asset: {version:'2.0'}, scene:0, scenes:[{nodes:[0]}], nodes:[{mesh:0}],
    meshes:[{primitives:Array.from({length:count},()=>({attributes:{POSITION:0,TEXCOORD_0:1}}))}],
    buffers:[{byteLength:array.length}],
    bufferViews: [{buffer:0,byteLength:36,target:34962}, {buffer:0,byteOffset:36,byteLength:24,target:34962}],
    accessors:[
      {bufferView:0,componentType:5126,count:3,type:'VEC3',min:[0,0,0],max:[mismatch?2:1,1,0]},
      {bufferView:1,componentType:5126,count:3,type:'VEC2'}
    ]
  };
  const json = Buffer.from(JSON.stringify(doc));
  const text = Buffer.alloc(4*Math.ceil(json.length/4),32);
  json.copy(text);
  const header = Buffer.alloc(20);
  const block = Buffer.alloc(8);
  [0x46546c67,2,28+text.length+array.length,text.length,0x4e4f534a].forEach((n,i)=>header.writeUInt32LE(n,4*i));
  block.writeUInt32LE(array.length);
  block.writeUInt32LE(0x004e4942,4);
  return Buffer.concat([header,text,block,array]);
}

function run(mismatch) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pcf-validation-'));
  const file = path.join(dir, 'plates.glb');
  try {
    fs.writeFileSync(file, assessment(135, mismatch));
    const result = spawnSync(process.execPath, [check, file], {encoding:'utf8'});
    assert.equal(result.error, undefined);
    assert.equal(result.stderr, '');
    return {status:result.status, verdict:JSON.parse(result.stdout)};
  } finally {
    fs.rmSync(file, {force:true});
    fs.rmdirSync(dir);
  }
}

test('paint templates count all unused coordinates', {skip}, () => {
  const {status, verdict} = run(false);
  assert.equal(status, 0);
  assert.equal(verdict.numWarnings, 0);
  assert.equal(verdict.numErrors, 0);
  assert.equal(verdict.numInfos, 135);
  assert.equal(verdict.truncated, false);
  assert.deepEqual(verdict.counts, {UNUSED_OBJECT:135});
  assert.deepEqual(verdict.messages, []);
});

test('a bad bound after more than 100 notices still fails validation', {skip}, () => {
  const {status, verdict} = run(true);
  assert.equal(status, 1);
  assert.equal(verdict.numInfos, 135);
  assert.equal(verdict.numErrors, 1);
  assert.equal(verdict.truncated, false);
  assert.deepEqual(verdict.counts, {UNUSED_OBJECT:135, ACCESSOR_MAX_MISMATCH:1});
  assert.equal(verdict.messages[0].code, 'ACCESSOR_MAX_MISMATCH');
});
