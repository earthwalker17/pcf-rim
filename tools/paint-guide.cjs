// SPDX-License-Identifier: MIT
// Extract a UV guide from a local trusted pack. Loading the data executes
// JavaScript. First verify its complete contents against the source GLB.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const book = require('./paint-pack.js');
const raster = require('./paint-raster.js');
const sheet = require('./paint-sheet.js');

async function run() {
  const [folder, id, target, size = '2048', fine, ...extra] = process.argv.slice(2);
  if (!target || !/\.svg$/i.test(target) || !/^\d+$/.test(size) ||
      (fine && fine !== '--triangles') || extra.length) {
    throw new Error('Usage: node tools/paint-guide.cjs DATA_FOLDER ID NEW.svg [SIZE [--triangles]]');
  }
  require(path.resolve(folder, 'catalog.js'));
  const row = book.entries.find(item => item.id === id);
  if (!row) throw new Error('Unknown installation ID');
  const mesh = await book.load(id);
  const layout = sheet.prepare(mesh, raster.prepare(mesh, row.world));
  const vector = sheet.svg(layout, id, Number(size), !!fine);
  fs.writeFileSync(target, vector, {flag:'wx'});
  console.log('PCF_PAINT_GUIDE', id, layout.islands.length, 'islands', row.triangles, 'triangles');
}

run().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
