// SPDX-License-Identifier: MIT
// The companion Python test supplies a freshly generated synthetic catalogue.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {fileURLToPath, pathToFileURL} = require("node:url");
const vm = require("node:vm");
const loader = path.resolve(__dirname, "../tools/paint-pack.js");

async function commonJS(catalog) {
  const api = require(loader);
  assert.equal(globalThis.PcfPaintPack, api);
  require(catalog);
  assert.match(api.glb_sha256, /^[0-9a-f]{64}$/);
  assert.deepEqual(api.entries.map(e => e.id), ["clip", "hinge.a", "hinge.z"]);
  assert.deepEqual(api.entries.map(e => e.key), [1, 0, 0]);
  assert.deepEqual(api.entries.map(e => e.triangles), [1, 2, 2]);
  assert.deepEqual(api.entries[2].world.slice(12), [7, 22, 34, 1]);
  await assert.rejects(api.load("hinge"), /Unknown paint ID/);
  assert.throws(() => api.register(api.glb_sha256, 1, []), /Unexpected paint packet/);
  const [a, z] = await Promise.all([api.load("hinge.a"), api.load("hinge.z")]);
  assert.deepEqual(a, z);
  assert.ok(a.position instanceof Float32Array);
  assert.ok(a.normal instanceof Float32Array);
  assert.ok(a.uv instanceof Float32Array);
  assert.ok(a.index instanceof Uint32Array);
  assert.ok(a.slot instanceof Uint16Array);
  assert.deepEqual([...a.position], [0,0,0, 1,0,0, 0,1,0, 0,0,1, 1,0,1, 0,1,1]);
  assert.deepEqual([...a.normal], Array(6).fill([0,0,1]).flat());
  assert.deepEqual([...a.uv], [0,1, .25,1, 0,.75, .5,1, .75,1, .5,.75]);
  assert.deepEqual([...a.index], [2,0,1, 5,3,4]);
  assert.deepEqual([...a.slot], [0,1]);
  assert.deepEqual(a.materials, [
    {name:"Paint", color:"#bc890a"},
    {name:'Trim </script> & "fastener"', color:"#ffffff"},
  ]);
  a.position[0] = 42;
  a.materials[0].name = "Edited";
  assert.equal(z.position[0], 0);
  assert.equal(z.materials[0].name, "Paint");
  const clip = await api.load("clip");
  assert.deepEqual([...clip.index], [0,1,2]);
  assert.deepEqual([...clip.slot], [0]);
  assert.equal(clip.materials.length, 1);
  assert.deepEqual(await api.load("hinge.z"), z);
}

async function classic(catalog) {
  // Exercise the file: script path, concurrency, eviction and failed retry
  // entirely in Node. No browser, network service or HTML parser is used.
  const calls = [];
  let removed = 0, missing = true;
  const document = {
    currentScript: {src: pathToFileURL(catalog).href},
    createElement(tag) {
      assert.equal(tag, "script");
      return {remove() { removed++; }};
    },
    head: {appendChild(script) {
      const file = fileURLToPath(script.src);
      assert.equal(path.dirname(file), path.dirname(catalog));
      calls.push(path.basename(file));
      if (missing) return script.onerror();
      run(file);
      script.onload();
    }},
  };
  const scope = vm.createContext({document, URL, atob});
  const run = file => vm.runInContext(fs.readFileSync(file, "utf8"), scope);
  run(loader);
  run(catalog);
  document.currentScript = null;
  const api = scope.PcfPaintPack;
  assert.deepEqual(calls, []);
  await assert.rejects(api.load("unknown"), /Unknown/);
  assert.deepEqual(calls, []);
  await assert.rejects(api.load("hinge.a"), /parts-0001/);
  missing = false;
  await Promise.all([api.load("hinge.a"), api.load("hinge.z")]);
  await api.load("hinge.a");
  assert.deepEqual(calls, ["parts-0001.js", "parts-0001.js"]);
  assert.deepEqual([...(await api.load("clip")).index], [0,1,2]);
  assert.deepEqual([...(await api.load("hinge.z")).slot], [0,1]);
  assert.deepEqual(calls.slice(2), ["parts-0002.js", "parts-0001.js"]);
  assert.equal(removed, calls.length);
}

if (process.argv[2]) {
  const catalog = path.resolve(process.argv[2], "catalog.js");
  commonJS(catalog).then(() => classic(catalog)).catch(error => {
    console.error(error);
    process.exitCode = 1;
  });
}
