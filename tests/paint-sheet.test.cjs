// SPDX-License-Identifier: MIT
'use strict';
const assert = require('node:assert/strict');
const {test} = require('node:test');
const raster = require('../tools/paint-raster.js');
const sheet = require('../tools/paint-sheet.js');

const identity = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];

function patch(split = false, side = 1) {
  const mesh = {
    position:Float32Array.of(0,1,0, 0,0,0, 1,0,0, 1,1,0),
    normal:Float32Array.of(0,0,1, 0,0,1, 0,0,1, 0,0,1),
    uv:Float32Array.of(0,0, 0,side, side,side, side,0),
    index:Uint32Array.of(0,1,2, 0,2,3),
    slot:Uint16Array.of(0,split ? 1 : 0),
    materials:[
      {name:'Varnish <&">\x01', color:'#9ab1bc'},
      {name:'Trim', color:'#ffc611'},
    ],
  };
  const object = raster.prepare(mesh, identity);
  return sheet.prepare(mesh, object);
}

test('one island crosses two material slots, with a visible dividing line', () => {
  const book = patch(true);
  assert.equal(book.coverage, 1);
  assert.equal(book.islands.length, 1);
  assert.deepEqual(book.islands[0].bounds, [0,0,1,1]);
  assert.equal(book.seams.length, 0);
  assert.equal(book.rim.length, 5);
  assert.equal(book.fills.length, 2);
  assert.deepEqual(book.fills, [[0],[1]]);
  const same = patch();
  assert.equal(same.rim.length, 4);
  assert.equal(same.seams.length, 1);
});

test('glTF face number and orientation survive UV picking', () => {
  const m = patch(false,.5);
  for (const face of [0,1]) assert.equal(sheet.pick(m, ...sheet.centre(m,face)), face);
  assert.equal(sheet.pick(m,.01,.40), 0);
  assert.equal(sheet.pick(m,.40,.01), 1);
  assert.equal(sheet.pick(m,.99,.99), -1);
  assert.equal(sheet.pick(m,0,.5), 0);
  assert.equal(sheet.pick(m,0,.51), -1);
  for (const n of [NaN, Infinity, -.2]) assert.equal(sheet.pick(m,n,0), -1);
});

test('shared-edge pixels are unique and paints never leak into empty space', () => {
  assert.deepEqual([...sheet.pixels(patch(true,.5),0,4)], [0,1,4,5]);
  assert.equal(sheet.pixels(patch(),0,32).length, 32*32);
  assert.equal(sheet.pixels(patch(false,.00001),0,8).length, 0);
  for (const n of [0,2.5,4097]) assert.throws(() => sheet.pixels(patch(),0,n));
  assert.throws(() => sheet.pixels(patch(),1,256));
});

test('SVG contains independent removable layers and exact lattice edges', () => {
  const layout = patch(false,.5);
  const xml = sheet.svg(layout,'trim & <bad/>',2048,true);
  assert.match(xml,/width="2048" height="2048" viewBox="0 0 16777216 16777216"/);
  assert.match(xml,/M0 0 0 8388608 8388608 8388608Z/);
  assert.match(xml,/Varnish &lt;&amp;&quot;&gt;/);
  assert.match(xml,/trim &amp; &lt;bad\/>|trim &amp; &lt;bad\/&gt;/);
  assert.match(xml,/id="artwork"/);
  assert.match(xml,/id="base-colours" display="none"/);
  assert.doesNotMatch(xml,/<bad|\x01|<script| href/);
  assert.match(xml,/id="interior"/);
  assert.doesNotMatch(sheet.svg(layout,'test'),/id="interior"/);
  assert.throws(() => sheet.svg(layout,'test','2048'));
  layout.materials[0].color = 'red" onload="bad';
  assert.throws(() => sheet.svg(layout,'test'),/base colour/);
});
