// SPDX-License-Identifier: MIT
"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const {createDraft} = require("../tools/inspect-selection.js");

const makeId = i => "mount.fastener."+i;
function parts(n = 150) {
  const index = new Map();
  for (let i = 0; i < n; i++) {
    const id = makeId(i);
    index.set(id, {row:{id},text:id+(i % 2 ? " steel" : " bronze")});
  }
  return index;
}

test("restore a snapshot without modifying view visibility", () => {
  const active = [makeId(15),makeId(7)];
  const selection = createDraft(parts(),active);
  assert.equal(selection.size,2);
  assert.deepEqual(selection.ids(),[makeId(7),makeId(15)]);
  selection.mark(makeId(5),true);
  selection.mark(makeId(7),false);
  assert.deepEqual(selection.ids(),[makeId(5),makeId(15)]);
  assert.deepEqual(active,[makeId(15),makeId(7)]);
  active.length = 0;
  selection.visible();
  assert.deepEqual(selection.ids(),[makeId(7),makeId(15)]);
  assert.throws(() => selection.mark("absent",true),/Unknown/);
});

test("bulk edits cover all matching rows across several pages", () => {
  const selection = createDraft(parts(),[]);
  assert.equal(selection.total,150);
  selection.add(selection.search("steel MOUNT",false));
  assert.equal(selection.size,75);
  assert.equal(selection.search("bronze",true).length,0);
  assert.equal(selection.search("bronze",false).length,75);
  selection.remove(selection.search("  fastener.1   steEl  ",false));
  assert.equal(selection.size,44);
  assert.equal(selection.checked(makeId(149)),false);
  assert.equal(selection.checked(makeId(9)),true);
  selection.all();
  assert.equal(selection.size,150);
  selection.none();
  assert.deepEqual(selection.ids(),[]);
});

test("exact IDs distinguish a fastener from its neighbours", () => {
  const selection = createDraft(parts(),[]);
  assert.equal(selection.search("mount.fastener.1",false).length,61);
  selection.add(selection.search("=MOUNT.FASTENER.1",false));
  assert.deepEqual(selection.ids(),[makeId(1)]);
  selection.add(selection.search("=mount.fastener.1 steel",false));
  assert.equal(selection.size,1);
  assert.equal(selection.search("",true).length,1);
  assert.equal(selection.search("=MOUNT.FASTENER.1 bronze",false).length,0);
  assert.equal(selection.search("",false).length,150);
});
