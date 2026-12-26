# SPDX-License-Identifier: MIT
"""Build an offline parts catalogue from a PCF version 1 assembly manifest."""

import argparse
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pcf.audit import _bounds, _manifest, _matrix, _vector  # noqa: E402
from pcf.glb import AuditError, read_manifest  # noqa: E402

# Limit shell examples to the ASCII identifiers accepted by the assembly builder.
_COMMAND_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}")


def records(doc):
    """Validate the displayed fields and omit unrecognised metadata."""
    parts, order = _manifest(doc)
    if all(row["kind"] == "group" for row in parts.values()):
        raise AuditError("expected at least one mesh or batch")
    result = []
    for key in order:
        row = parts[key]
        entry = {name: row[name] for name in ("id", "kind", "parent", "evidence")}
        for field in ("role", "module", "source", "family"):
            value = row.get(field, "")
            if not isinstance(value, str):
                raise AuditError(f"{key}.{field} must be text")
            entry[field] = value
        for field in ("installed_parent", "installed_world"):
            if field in row:
                entry[field] = row[field]  # Checked by the shared hierarchy reader.
        for field in ("world", "local"):
            _matrix(row.get(field), f"{key}.{field}")
            entry[field] = row[field]
        if "axis" in row:
            _vector(row["axis"], 3, f"{key}.axis")
            entry["axis"] = row["axis"]
        if "bounds" in row:
            _bounds(row["bounds"], f"{key}.bounds")
            entry["bounds"] = row["bounds"]
        if "independent" in row:
            if type(row["independent"]) is not bool:
                raise AuditError(f"{key}.independent must be a boolean")
            entry["independent"] = row["independent"]
        names = row.get("materials")
        if (
            not isinstance(names, list)
            or any(not isinstance(m, str) or not m.strip() for m in names)
            or len(set(names)) != len(names)
            or bool(names) != (row["kind"] != "group")
        ):
            raise AuditError(f"{key} needs distinct material names, or an empty list for a group")
        entry["materials"] = names
        entry["copies"] = [item["id"] for item in row.get("instances", [])]
        entry["command_id"] = key if _COMMAND_ID.fullmatch(key) else None
        result.append(entry)
    return result


def render(doc):
    """Return one HTML file. User text enters the page only as data or escaped cells."""
    rows = records(doc)
    columns = ("id", "parent", "module", "role", "evidence")
    index = "".join(
        "<tr>" + "".join(f"<td>{html.escape(r[k] or '—')}</td>" for k in columns) + "</tr>"
        for r in rows
    )
    # A raw-text script element ends at a literal closing tag, even inside a JSON string.
    payload = json.dumps(rows, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    return _HEAD + index + _MAIN + payload + _SCRIPT


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path, nargs="?", help="default to a sibling .html file")
    args = parser.parse_args(argv)
    try:
        output = args.output or args.manifest.with_suffix(".html")
        if output.suffix.lower() not in {".html", ".htm"}:
            raise ValueError("choose an .html output file")
        if output.exists() and args.manifest.samefile(output):
            raise ValueError("the output must differ from the manifest")
        page = render(read_manifest(args.manifest))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(page.encode("utf-8"))
    except (ValueError, OSError) as exc:
        print(f"Catalogue failed. {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {output}")
    return 0


_HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Parts catalogue · PCF Rim</title>
<style>
:root {
  color-scheme: light dark;
  --paper:#f3f5f7; --panel:#fff; --ink:#1b2d36; --muted:#536571; --rule:#cbd6dc;
  --accent:#006963; --wash:#dff3ef; --focus:#9b4200;
  font: 100%/1.5 system-ui,sans-serif;
}
@media (prefers-color-scheme:dark) {
  :root { --paper:#10181d; --panel:#18252d; --ink:#edf4f5; --muted:#aec1cb;
          --rule:#425660; --accent:#7de1d0; --wash:#1a403e; --focus:#ffc677 }
}
* { box-sizing:border-box }
[hidden] { display:none!important }
body { margin:auto; padding:1.5rem clamp(.8rem,3vw,3rem); max-width:98rem;
       background:var(--paper); color:var(--ink); overflow-wrap:anywhere }
h1,h2,h3,p,dl { margin:0 }
h1,h2 { line-height:1.18; letter-spacing:-.035em }
h1 { font-size:clamp(1.8rem,4vw,2.6rem) }
h2 { font-size:clamp(1.36rem,2.5vw,2rem) }
h3 { font-size:1rem; margin-bottom:.65rem }
small, label, dt, .muted { font-size:.85rem; color:var(--muted) }
.subtitle { font-size:.78rem; font-weight:700; letter-spacing:.13em; color:var(--accent) }
header,.bar,.pager { display:flex; align-items:center; justify-content:space-between;
                     gap:.65rem; flex-wrap:wrap }
header { padding-bottom:1.3rem; border-bottom:3px solid var(--accent) }
header .muted { margin-top:.25rem }
button,input,select { color:inherit; font:inherit; border:1px solid var(--rule);
                      border-radius:.4rem; background:var(--panel); min-height:2.45rem;
                      padding:.43rem .68rem; max-width:100% }
button { cursor:pointer; font-weight:600; font-size:.88rem }
button:disabled { opacity:.48; cursor:default }
button:hover:enabled, [aria-current="true"] { background:var(--wash); color:var(--accent) }
:focus-visible { outline:3px solid var(--focus); outline-offset:2px }
label { display:block; font-weight:600; min-width:0 }
input,select { display:block; width:100%; margin-top:.2rem; color:var(--ink); font-weight:400 }
main { display:grid; grid-template-columns:minmax(18rem,31%) minmax(0,1fr);
       gap:1.5rem; margin-top:1.4rem; align-items:start }
aside,article { min-width:0; border:1px solid var(--rule); border-radius:.75rem;
                background:var(--panel) }
aside,article { padding:clamp(.9rem,1.8vw,1.5rem) }
.filters { display:grid; grid-template-columns:1fr 1fr; gap:.64rem; margin:.72rem 0 }
.filters label:last-child { grid-column:1/-1 }
.pager { padding:.76rem 0; font-size:.84rem; color:var(--muted) }
#results { max-height:53vh; overflow:auto; padding:.3rem; margin:0 -.3rem }
#results button { display:block; width:100%; text-align:left; border:none;
                  border-left:3px solid transparent; padding:.64rem; margin-bottom:.2rem }
#results [aria-current="true"] { border-color:var(--accent) }
#results small { display:block; font-weight:400 }
section { border-top:1px solid var(--rule); margin-top:1.05rem; padding-top:.92rem }
article .subtitle { margin-bottom:.4rem }
article .bar { align-items:baseline }
dl { display:grid; grid-template-columns:minmax(6.5rem,22%) minmax(0,1fr); row-gap:.42rem;
     column-gap:.9rem; margin-top:.83rem }
dd { margin:0; font-size:.94rem; white-space:pre-wrap }
.link { color:var(--accent); padding:.05rem 0; min-height:0; text-align:left;
        text-decoration:underline; text-underline-offset:.19em; border:0 }
.pair { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:1.2rem }
.chips { display:flex; flex-wrap:wrap; gap:.38rem }
.chips button { font-family:ui-monospace,monospace; font-size:.81rem; min-height:2rem }
.controls { display:flex; gap:.35rem; align-items:center }
.controls button { padding:.32rem .5rem; min-height:2rem }
#position { display:flex; gap:.5rem; flex-wrap:wrap; margin:.7rem 0 }
#position span { flex:1 1 7rem; background:var(--wash); border-radius:.35rem;
                 padding:.55rem .74rem; font-weight:600; font-variant-numeric:tabular-nums }
#position b { color:var(--accent); margin-right:.55rem }
table { border-collapse:collapse; width:100%; font-size:.82rem; margin:.48rem 0;
        font-variant-numeric:tabular-nums; table-layout:fixed }
td,th { border:1px solid var(--rule); padding:.32rem .46rem; text-align:left }
th { background:var(--paper) }
.frames { overflow-x:auto }
.matrix { table-layout:auto }
.matrix td,.matrix th { text-align:right; white-space:nowrap }
.matrix tr>:first-child { width:2.4rem; text-align:center }
summary { color:var(--accent); cursor:pointer; font-size:.9rem; padding:.26rem 0 }
textarea { display:block; width:100%; padding:.66rem; resize:vertical; color:inherit;
           background:var(--paper); border:1px solid var(--rule); border-radius:.42rem;
           font: .85rem/1.5 ui-monospace,monospace; margin:.6rem 0 }
@media (max-width:52rem) {
  main { grid-template-columns:1fr; gap:.9rem }
  #results { max-height:28vh }
  .pair { grid-template-columns:1fr; gap:0 }
  td,th { padding:.19rem; font-size:.77rem }
}
@media print {
  :root { color-scheme:light; --ink:#000; --muted:#333; --panel:white; --paper:white;
          --rule:#999; --accent:#153845; --wash:#eee; font-size:10pt }
  body, article { padding:0; border:0 }
  main { display:block; margin-top:.7rem }
  aside, .screen, .controls, .export, details:not([open]) { display:none }
  button { color:inherit; padding:0; min-height:0; border:0; text-decoration:none }
  h1 { font-size:15pt }
  .pair { display:grid; grid-template-columns:1fr 1fr }
  .frames { overflow:visible }
  .matrix { table-layout:fixed }
  .matrix td,.matrix th { white-space:normal }
  section, table.matrix, tr { break-inside:avoid }
  thead { display:table-header-group }
}
</style>
</head>
<body>
<header>
  <div>
    <p class="subtitle">PCF RIM &nbsp; / &nbsp; STATIC ASSEMBLY</p>
    <h1>Parts catalogue</h1>
    <p id="stats" class="muted"></p>
  </div>
  <span class="muted">Manifest v1 &nbsp; · &nbsp; glTF &nbsp; · &nbsp; Y up &nbsp; · &nbsp; metres</span>
</header>
<noscript>
<p>Use your browser’s Find command to locate an ID in the index.</p>
<table><thead><tr><th>ID</th><th>Parent</th><th>Module</th><th>Role</th><th>Evidence</th></tr></thead>
<tbody>"""

_MAIN = """</tbody></table>
</noscript>
<main id="workspace" hidden>
  <aside aria-label="Part index">
    <label>Search parts<input type="search" id="query" placeholder="ID, material or source"></label>
    <div class="filters">
      <label>Evidence<select id="evidence"><option>All evidence</option></select></label>
      <label>Role<select id="role"><option>All roles</option></select></label>
      <label>Module<select id="module"><option>All modules</option></select></label>
    </div>
    <div class="bar">
      <button id="clear">Clear filters</button>
      <button class="link" id="jump">View selection</button>
    </div>
    <div class="pager">
      <span id="count" role="status"></span>
      <div class="controls"><button id="prev">Previous</button><button id="next">Next</button></div>
    </div>
    <div id="results" role="group" aria-label="Matching records"></div>
  </aside>
  <article aria-labelledby="part">
    <div class="bar">
      <p id="kind" class="subtitle"></p>
      <div class="screen controls">
        <button id="back">Back to search</button>
        <button id="print">Print record</button>
      </div>
    </div>
    <h2 id="part" tabindex="-1"></h2>
    <div id="detail"></div>
  </article>
</main>
<script id="data" type="application/json">"""

_SCRIPT = r"""</script>
<script>
"use strict";
const get = id => document.getElementById(id);
const rows = JSON.parse(get("data").textContent);
const byId = new Map(rows.map(r => [r.id,r]));
const children = new Map();
function add(parent,tag,text,cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  parent.append(el);
  return el;
}
function button(parent,title,action,cls) {
  const el = add(parent,"button",title,cls);
  el.onclick = action;
  return el;
}
function section(parent,title) {
  const block = add(parent,"section");
  add(block,"h3",title);
  return block;
}
for (const r of rows) {
  if (!children.has(r.parent)) children.set(r.parent,[]);
  children.get(r.parent).push(r);
  r.search = [r.id,r.module,r.role,r.evidence,r.kind,r.source,r.family,
              ...r.materials,...r.copies].join(" ").toLowerCase();
}
const filters = ["evidence","role","module"].map(get);
for (const el of filters) {
  const options = new Set(rows.map(r => r[el.id]));
  for (const name of [...options].sort()) add(el,"option",name || "Unspecified").value = name;
  el.onchange = filter;
}
const groups = rows.filter(r => r.kind === "group").length;
function total(n,word,plural=word+"s") { return n+" "+(n === 1 ? word : plural); }
get("stats").textContent = [total(rows.length,"record"),total(rows.length-groups,"mesh","meshes"),
  total(groups,"group"),rows.filter(r => r.evidence === "inferred").length+" inferred"].join(" · ");

const pageSize = 36;
let matches = rows, page = 0, active;
function clear() {
  get("query").value = "";
  for (const el of filters) el.selectedIndex = 0;
  matches = rows;
}
function filter() {
  const terms = get("query").value.trim().toLowerCase().split(/\s+/);
  matches = rows.filter(r => filters.every(f => !f.selectedIndex || r[f.id] === f.value)
    && terms.every(t => r.search.includes(t)));
  select(matches.includes(active) ? active : matches[0]);
}
function fill() {
  const start = page*pageSize, end = Math.min(matches.length,start+pageSize);
  get("count").textContent = matches.length ? (start+1)+"–"+end+" of "+matches.length : "No matches";
  get("prev").disabled = !page;
  get("next").disabled = end === matches.length;
  const list = get("results");
  list.replaceChildren();
  for (const r of matches.slice(start,end)) {
    const item = button(list,r.id,() => select(r,true));
    add(item,"small",[r.role || r.kind,r.evidence].join(" · "));
    if (active === r) item.setAttribute("aria-current","true");
  }
  list.scrollTop = 0;
  const current = list.querySelector("[aria-current]");
  if (current) list.scrollTop = current.offsetTop - list.firstElementChild.offsetTop;
}
function field(dl,label,value) {
  add(dl,"dt",label);
  return add(dl,"dd",value || "—");
}
function parentField(dl,title,id) {
  const dd = field(dl,title,id === null ? "Assembly root" : id);
  if (id === undefined) dd.textContent = "Unrecorded";
  if (byId.has(id)) {
    dd.replaceChildren();
    button(dd,id,() => select(byId.get(id),true),"link");
  }
}
function relations(container,title,items) {
  const box = section(container,title+" · "+items.length);
  if (!items.length) { add(box,"small","None"); return; }
  const chips = add(box,"div",undefined,"chips");
  let at = 0;
  function show() {
    chips.replaceChildren();
    for (const r of items.slice(at,at+6)) button(chips,r.id,() => select(r,true));
  }
  show();
  if (items.length > 6) {
    const bar = add(box,"div",undefined,"pager screen");
    const advance = delta => {
      at += delta;
      show();
      update();
    };
    const prev = button(bar,"Previous",() => advance(-6));
    const range = add(bar,"small");
    const next = button(bar,"Next",() => advance(6));
    function update() {
      prev.disabled = at === 0;
      next.disabled = at+6 >= items.length;
      range.textContent = (at+1)+"–"+Math.min(items.length,at+6);
    }
    update();
  }
}
function matrix(parent,label,m) {
  const scroll = add(parent,"div",undefined,"frames");
  scroll.tabIndex = 0;
  scroll.setAttribute("role","region");
  scroll.setAttribute("aria-label",label);
  const table = add(scroll,"table",undefined,"matrix");
  table.setAttribute("aria-label",label);
  const head = add(add(table,"thead"),"tr");
  for (const title of ["","X axis","Y axis","Z axis","Origin"]) add(head,"th",title).scope="col";
  const body = add(table,"tbody");
  for (let i=0;i<4;i++) {
    const line = add(body,"tr");
    add(line,"th","XYZW"[i]).scope="row";
    for (let j=0;j<4;j++) add(line,"td",m[4*j+i]);
  }
}
function command(parent,r) {
  const box = section(parent,"Export this branch");
  box.className = "export";
  add(box,"small","Choose your source scene and a new output path before running.");
  if (!r.command_id) add(box,"p","This ID needs manual quoting. Replace PART_ID safely.");
  const text = add(box,"textarea");
  text.readOnly = true;
  text.setAttribute("aria-label","Blender export command");
  text.rows = 3;
  text.value = 'python tools/run_blender.py blender/assembly_cli.py --open "YOUR_SOURCE.blend" '+
    '--root '+(r.command_id || "PART_ID")+' --origin --export "YOUR_OUTPUT.glb"';
  const action = add(box,"div",undefined,"bar");
  button(action,"Copy command",async () => {
    try {
      await navigator.clipboard.writeText(text.value);
      status.textContent = "Copied";
    } catch {
      text.focus();
      text.select();
      status.textContent = "Selected. Use your device’s Copy command.";
    }
  });
  const status = add(action,"span",undefined,"muted");
  status.setAttribute("role","status");
}
function select(r,focus=false) {
  if (r && !matches.includes(r)) clear();
  active = r;
  page = r ? Math.floor(matches.indexOf(r)/pageSize) : 0;
  fill();
  const detail = get("detail");
  detail.replaceChildren();
  get("print").disabled = get("jump").disabled = !r;
  get("kind").textContent = r ? r.kind.toUpperCase()+"  /  "+r.evidence.toUpperCase() : "";
  get("part").textContent = r ? r.id : "No matching records";
  if (!r) {
    add(detail,"p","Try fewer search terms or clear the filters.");
    return;
  }
  const link = add(detail,"a","Link to this part","link screen");
  link.href = "#"+new URLSearchParams({part:r.id}).toString();
  const dl = add(detail,"dl");
  field(dl,"Module",r.module);
  field(dl,"Role",r.role);
  parentField(dl,"Parent",r.parent);
  parentField(dl,"Installed parent",r.installed_parent);
  if (r.materials.length) field(dl,"Materials",r.materials.join(" · "));
  if (r.family) field(dl,"Family",r.family);
  if ("independent" in r) field(dl,"Mesh",r.independent ? "Independent" : "Linked");
  field(dl,"Source",r.source);
  if (r.axis) field(dl,"Mount axis",r.axis.map((n,i) => "XYZ"[i]+" "+n).join(" · "));
  if (r.copies.length) {
    const copies = add(detail,"details");
    add(copies,"summary","Batch IDs · "+r.copies.length);
    add(copies,"p",r.copies.join(" · "));
  }
  const pair = add(detail,"div",undefined,"pair");
  relations(pair,"Children",children.get(r.id) || []);
  relations(pair,"Siblings",children.get(r.parent).filter(item => item !== r));
  const frame = section(detail,r.installed_world ? "Installed frame" : "Exported world frame");
  if (!r.installed_world) add(frame,"small","This record has no installed frame.");
  const m = r.installed_world || r.world;
  const pos = add(frame,"div");
  pos.id = "position";
  for (let i=0;i<3;i++) {
    const cell = add(pos,"span");
    add(cell,"b","XYZ"[i]);
    cell.append(String(+m[12+i].toPrecision(7))+" m");
  }
  matrix(frame,"Mounting transform",m);
  const more = add(frame,"details");
  add(more,"summary","Exported transforms and bounds");
  if (r.installed_world) {
    add(more,"small","World");
    matrix(more,"Exported world transform",r.world);
  }
  add(more,"small","Local");
  matrix(more,"Exported local transform",r.local);
  if (r.bounds) add(more,"small","Bounds in metres · "+r.bounds.map(v => v.join(", ")).join(" to "));
  command(detail,r);
  if (focus) get("part").focus();
}
get("query").oninput = filter;
get("clear").onclick = () => { clear(); select(rows[0]); get("query").focus(); };
get("next").onclick = () => { page++; fill(); };
get("prev").onclick = () => { page--; fill(); };
get("jump").onclick = () => get("part").focus();
get("back").onclick = () => get("query").focus();
get("print").onclick = () => window.print();
function openBookmark() {
  const id = new URLSearchParams(window.location.hash.slice(1)).get("part");
  clear();
  select(id === null ? rows[0] : byId.get(id), id !== null);
}
get("workspace").hidden = false;
window.addEventListener("hashchange", openBookmark);
openBookmark();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    sys.exit(main())
