// SPDX-License-Identifier: MIT
"use strict";

// The draft stores IDs only. Its order always comes from the active document,
// independently of checkbox order, pagination, filters or the clipping plane.
(() => {
  const PAGE = 60;

  function createDraft(index, active) {
    const visible = new Set(active), chosen = new Set(visible);
    const entries = [...index.values()];
    const ids = () => [...index.keys()].filter(id => chosen.has(id));
    const replace = keys => {
      chosen.clear();
      for (const id of keys) chosen.add(id);
    };
    function mark(id, checked) {
      if (!index.has(id)) throw Error("Unknown part in selection");
      if (checked) chosen.add(id);
      else chosen.delete(id);
    }
    function search(input, checkedOnly) {
      const words = input.toLowerCase().trim().split(/\s+/);
      return entries.filter(({row,text}) => (!checkedOnly || chosen.has(row.id)) &&
        words.every(w => w.startsWith("=") ? row.id.toLowerCase() === w.slice(1) : text.includes(w)));
    }
    return {
      get size() { return chosen.size; },
      get total() { return entries.length; },
      checked: id => chosen.has(id),
      all: () => replace(index.keys()), none: () => chosen.clear(), visible: () => replace(visible),
      add: rows => { for (const {row} of rows) mark(row.id,true); },
      remove: rows => { for (const {row} of rows) mark(row.id,false); },
      ids, mark, search,
    };
  }

  function create({begin, apply, extract, download, t, format}) {
    const $ = id => document.getElementById("selection-" + id);
    const dialog = $("dialog"), filter = $("filter"), list = $("list"), checked = $("picked");
    const save = [$("glb"), $("json")];
    let draft, ready, records = [], start = 0, pair;

    function release() {
      records = [];
      draft = pair = null;
      list.replaceChildren();
      $("error").textContent = "";
    }
    function close() {
      if (dialog.open) dialog.close();
      release();
    }
    function status() {
      const count = draft.size;
      $("count").textContent = format(count) + " / " + format(draft.total);
      $("apply").disabled = count === 0;
      for (const el of save) el.disabled = !count || !ready;
      $("add").disabled = !records.some(({row}) => !draft.checked(row.id));
      $("remove").disabled = !records.some(({row}) => draft.checked(row.id));
      $("error").textContent = "";
    }
    function render() {
      start = Math.max(0, Math.min(start, Math.floor((records.length-1)/PAGE)*PAGE));
      const chunk = records.slice(start,start+PAGE);
      const fragment = document.createDocumentFragment();
      for (const {row} of chunk) {
        const label = document.createElement("label"), box = document.createElement("input");
        box.type = "checkbox";
        box.dataset.id = row.id;
        box.checked = draft.checked(row.id);
        const text = document.createElement("span");
        text.dir = "auto";
        text.textContent = row.id;
        const kind = document.createElement("small");
        kind.textContent = row.role;
        kind.dir = "auto";
        label.append(box, text, kind);
        fragment.append(label);
      }
      list.replaceChildren(fragment);
      list.scrollTop = 0;
      $("empty").hidden = records.length !== 0;
      $("prev").disabled = start === 0;
      $("next").disabled = start+PAGE >= records.length;
      $("range").textContent = (chunk.length ? format(start+1)+"–"+format(start+chunk.length) : "0") +
        " / " + format(records.length);
      status();
    }
    function search(reset = true) {
      if (reset) start = 0;
      records = draft.search(filter.value,checked.checked);
      render();
    }
    $("open").onclick = () => {
      const {index, visible, paired} = begin();
      draft = createDraft(index,visible);
      ready = paired;
      filter.value = "";
      checked.checked = false;
      $("files").hidden = !ready;
      $("pair").hidden = ready;
      search();
      dialog.showModal();
    };
    filter.oninput = checked.onchange = () => search();
    $("prev").onclick = () => { start -= PAGE; render(); };
    $("next").onclick = () => { start += PAGE; render(); };
    for (const key of ["all","none","visible","add","remove"]) {
      $(key).onclick = () => {
        pair = null;
        draft[key](records);
        if (key === "none") checked.checked = false;
        search(false);
      };
    }
    list.onchange = event => {
      const box = event.target;
      if (box.type !== "checkbox") return;
      pair = null;
      draft.mark(box.dataset.id,box.checked);
      if (checked.checked) {
        const at = [...list.querySelectorAll("input")].indexOf(box);
        search(false);
        const inputs = list.querySelectorAll("input");
        (inputs[at] ?? inputs[inputs.length-1] ?? checked).focus();
      } else status();
    };
    $("apply").onclick = () => {
      const ids = draft.ids();
      close();
      apply(ids);
    };
    for (const [i,button] of save.entries()) {
      button.onclick = () => {
        try {
          pair ??= extract(draft.ids());
          download(pair,i === 0 ? "glb" : "json","selection-"+draft.size);
        } catch (error) {
          pair = null;
          $("error").textContent = t("Could not export this set.") + " " + error.message;
        }
      };
    }
    $("close").onclick = close;
    dialog.oncancel = event => { event.preventDefault(); close(); };
    window.addEventListener("pagehide",close);
    return {close};
  }

  globalThis.PCFSelection = Object.freeze({create, createDraft});
  if (typeof module === "object" && module.exports) module.exports = globalThis.PCFSelection;
})();
