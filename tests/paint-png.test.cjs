// SPDX-License-Identifier: MIT
// node --test tests/paint-png.test.cjs
"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const {deflateSync, crc32} = require("node:zlib");
const {previewPng,decalPrefix} = require("../tools/paint-ui.js");

test("paint commands use a fixed interpreter prefix",()=>{
  assert.equal(decalPrefix(), "python -m pcf.decal ");
  assert.equal(decalPrefix("powershell"), '$env:PYTHONPATH = "src"\n& $python -B -m pcf.decal ');
  assert.equal(decalPrefix("custom"), decalPrefix());
});

function chunk(tag, data = Buffer.alloc(0)) {
  const block = Buffer.alloc(data.length + 12);
  block.writeUInt32BE(data.length);
  block.write(tag,4,4,"ascii");
  data.copy(block,8);
  block.writeUInt32BE(crc32(block.subarray(4,-4)),block.length-4);
  return block;
}

function png({before=[],after=[],w=2,h=2,color=6,tail=true}={}) {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w);
  ihdr.writeUInt32BE(h,4);
  ihdr[8] = 8;
  ihdr[9] = color;
  const rows=Buffer.from([0, 255,0,0,0, 0,255,0,127, 0, 0,0,255,255, 240,192,0,255]);
  return new Blob([
    Buffer.from("89504e470d0a1a0a","hex"),chunk("IHDR",ihdr),
    chunk("sRGB",Buffer.from([0])), ...before, chunk("IDAT",deflateSync(rows)),
    ...after,...(tail?[chunk("IEND")]:[]),
  ],{type:"image/png"});
}
const exif=chunk("eXIf",Buffer.from("49492a0008000000010012010300010000000600000000000000","hex"));
const bytes=async file=>Buffer.from(await file.arrayBuffer());

test("a plain transparent PNG takes a zero-copy path", async()=>{
  const clean=png();
  const {source,size}=await previewPng(clean);
  assert.equal(source,clean);
  assert.equal(size,2);
});

for (const location of ["before","after"]) {
  test("omit auto-rotation metadata "+location+" the pixels, without rewriting the source",async()=>{
    const file=png({[location]:[exif]});
    const original=await bytes(file);
    const {source,size}=await previewPng(file);
    assert.equal(size,2);
    assert.equal(source.type,"image/png");
    assert.deepEqual(await bytes(source),await bytes(png()));
    assert.deepEqual(await bytes(file),original);
  });
}

test("large unrelated chunks and many chunk headers do not mask EXIF",async()=>{
  const extras=[chunk("tEXt",Buffer.alloc(10000,65)),...Array(541).fill(chunk("tEXt",Buffer.of(70,0,88)))];
  const {source}=await previewPng(png({before:extras,after:[exif]}));
  assert.deepEqual(await bytes(source),await bytes(png({before:extras})));
});

test("invalid headers, missing alpha, truncated, animated or ambiguous inputs fail",async()=>{
  for(const file of [new Blob(), png({tail:false}),png({color:2}),png({w:3}),png({w:4097,h:4097}),
    png({before:[chunk("acTL")]}),png({before:[exif],after:[exif]}),png().slice(0,-3),
    png({before:[Buffer.from("ffffffff65584966","hex")]})]){
    await assert.rejects(previewPng(file));
  }
});
