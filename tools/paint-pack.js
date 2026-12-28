// SPDX-License-Identifier: MIT
/* Load this classic script before a trusted catalog.js. Files opened from disk
 * use sibling scripts, without fetch, a server or WebGL. Run pcf.paint_pack
 * verify against the original GLB before opening a copied distribution.
 */
(function (root) {
  "use strict";

  const common = typeof module !== "undefined" && module.exports;
  const little = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;
  const positive = n => Number.isSafeInteger(n) && n > 0;
  const pending = new Map();
  let entries = Object.freeze([]), byId, packets, source, base, cache;
  let queue = Promise.resolve();

  function check(ok, message) {
    if (!ok) throw new Error(message);
  }

  function catalog(hash, rows, filename) {
    check(!pending.size, "Cannot replace a catalogue during a load");
    check(typeof hash === "string" && /^[a-f0-9]{64}$/.test(hash), "Invalid GLB fingerprint");
    check(Array.isArray(rows) && rows.length, "Empty paint catalogue");
    const ids = new Map(), keys = new Map(), table = new Map();
    for (const row of rows) {
      const {id, world, key, triangles, pack} = row;
      check(typeof id === "string" && id && !ids.has(id), "Invalid or duplicate paint ID");
      check(Array.isArray(world) && world.length === 16 && world.every(Number.isFinite) &&
        !world[3] && !world[7] && !world[11] && world[15] === 1, "Invalid transform for " + id);
      check(Number.isSafeInteger(key) && key >= 0 && positive(triangles) && positive(pack),
        "Invalid paint record for " + id);
      const first = keys.get(key);
      check(!first || (first.triangles === triangles && first.pack === pack),
        "Inconsistent shared paint mesh " + key);
      if (!table.has(pack)) table.set(pack, new Map());
      table.get(pack).set(key, triangles);
      Object.freeze(world);
      keys.set(key, row);
      ids.set(id, Object.freeze(row));
    }
    const origin = common ? filename : root.document?.currentScript?.src;
    check(typeof origin === "string" && origin, "Load catalog.js as an external script");
    base = origin;
    source = hash;
    entries = Object.freeze(rows);
    byId = ids;
    packets = table;
    cache = null;
  }

  // Only an outstanding request can accept a packet. Verify its complete key
  // set without decoding the other meshes packed alongside the requested one.
  function register(hash, number, records) {
    const request = pending.get(number);
    check(hash === source && request && !request.data, "Unexpected paint packet " + number);
    const expected = packets.get(number), data = new Map();
    check(Array.isArray(records) && records.length === expected.size, "Incomplete paint packet");
    for (const record of records) {
      const [key, vertices, triangles, materials, text] = record;
      check(expected.has(key) && !data.has(key) && expected.get(key) === triangles,
        "Unexpected mesh in paint packet " + number);
      const size = 32 * vertices + 14 * triangles;
      check(positive(vertices) && positive(size) && typeof text === "string" &&
        text.length === 4 * Math.ceil(size / 3), "Invalid size for paint mesh " + key);
      check(Array.isArray(materials) && materials.length && materials.length <= 65536 &&
        materials.every(m => typeof m.name === "string" && m.name &&
          typeof m.color === "string" && /^#[0-9a-f]{6}$/.test(m.color)),
        "Invalid material in paint mesh " + key);
      data.set(key, record);
    }
    request.data = data;
  }

  function include(number) {
    // File names depend only on validated positive integers, never on IDs.
    const name = "parts-" + String(number).padStart(4, "0") + ".js";
    if (common) {
      const path = require("node:path");
      const file = path.join(path.dirname(base), name);
      check(require("node:fs").lstatSync(file).isFile(), "Expected a paint packet file");
      const resolved = require.resolve(file);
      try {
        require(resolved);
      } finally {
        delete require.cache[resolved];
      }
      return;
    }
    return new Promise((resolve, reject) => {
      const script = root.document.createElement("script");
      script.src = new URL(name, base).href;
      script.onload = () => { script.remove(); resolve(); };
      script.onerror = () => { script.remove(); reject(new Error("Cannot load " + name)); };
      root.document.head.appendChild(script);
    });
  }

  function packet(number) {
    if (cache?.number === number) return cache.data;
    if (pending.has(number)) return pending.get(number).promise;
    const request = {number};
    pending.set(number, request);
    // A burst of picks must not start many multi-megabyte script loads at
    // once. Duplicate requests share the same promise, including on retry.
    request.promise = queue
      .then(() => include(number))
      .then(() => {
        check(request.data, "Paint packet did not register: " + number);
        cache = request;
        return request.data;
      })
      .finally(() => pending.delete(number));
    queue = request.promise.then(() => undefined, () => undefined);
    return request.promise;
  }

  function decode(text) {
    if (Uint8Array.fromBase64) return Uint8Array.fromBase64(text);
    const binary = root.atob(text), bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return bytes;
  }

  async function load(id) {
    const entry = byId?.get(id);
    check(entry, "Unknown paint ID: " + String(id));
    const data = await packet(entry.pack);
    const [key, vertices, triangles, palette, text] = data.get(entry.key);
    // Each call returns fresh mutable arrays, even for two linked instances.
    const bytes = decode(text);
    check(bytes.length === 32 * vertices + 14 * triangles, "Truncated paint mesh " + key);
    let cursor = 0;
    function take(Type, count) {
      const width = Type.BYTES_PER_ELEMENT;
      if (!little) {
        for (let i = cursor; i < cursor + count * width; i += width) {
          bytes.subarray(i, i + width).reverse();
        }
      }
      const values = new Type(bytes.buffer, bytes.byteOffset + cursor, count);
      cursor += width * count;
      return values;
    }
    const position = take(Float32Array, 3 * vertices);
    const normal = take(Float32Array, 3 * vertices);
    const uv = take(Float32Array, 2 * vertices);
    const index = take(Uint32Array, 3 * triangles);
    const slot = take(Uint16Array, triangles);
    const materials = palette.map(({name, color}) => ({name, color}));
    check(index.every(i => i < vertices) && slot.every(i => i < materials.length),
      "Invalid reference in paint mesh " + key);
    check(position.every(Number.isFinite) && normal.every(Number.isFinite) &&
      uv.every(x => x >= 0 && x <= 1), "Invalid attribute in paint mesh " + key);
    return {position, normal, uv, index, slot, materials};
  }

  const api = Object.freeze({
    get entries() { return entries; },
    get glb_sha256() { return source; },
    load, catalog, register,
  });
  root.PcfPaintPack = api;
  if (common) module.exports = api;
})(globalThis);
