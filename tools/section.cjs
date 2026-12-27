// SPDX-License-Identifier: MIT
"use strict";

// Use the same reader and section geometry as the offline inspector, without a DOM.
const fs = require("node:fs");
const path = require("node:path");
const renderer = require("./inspect-render.js");
const drawing = require("./inspect-section.js");

const usage = `Usage
  node tools/section.cjs FILE.glb NEW_DIRECTORY --axis X|Y|Z (--at METRES | --through MESH_ID)
                         [--keep low|high] [--branch NODE_ID] [--highlight MESH_ID]

Coordinates use the loaded glTF scene, Y up. Keep low (default) retains coordinates
at or below the plane. Through uses the centre of the mesh bounds. Branch limits
visible parts without moving the origin. The output is section.json and section.svg.`;

function argumentsFor(values) {
  const [input, out, ...options] = values;
  const known = ["--axis","--at","--through","--keep","--branch","--highlight"];
  if (!input || !out || input.startsWith("--") || out.startsWith("--")) throw Error(usage);
  const args = {input,out};
  for (let i = 0; i < options.length; i += 2) {
    const name = options[i], value = options[i+1];
    if (!known.includes(name)) throw Error("Unknown option " + name);
    if (!value || value.startsWith("--")) throw Error("Missing value for " + name);
    if (Object.hasOwn(args, name.slice(2))) throw Error("Duplicate option " + name);
    args[name.slice(2)] = value;
  }
  if (!/^[XYZ]$/i.test(args.axis || "")) throw Error("Use --axis X, Y or Z");
  if (Boolean(args.at) === Boolean(args.through)) throw Error("Specify either --at or --through");
  if (args.at && (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(args.at) ||
                  !Number.isFinite(Number(args.at)))) throw Error("Expected a finite level in metres");
  if (!["low","high"].includes(args.keep ?? "low")) throw Error("Use --keep low or high");
  return args;
}

function cut(bytes, {axis:letter,at,through,keep,branch,highlight}) {
  const viewer = renderer.create(null);
  try {
    const rows = viewer.load(bytes);
    const members = branch ? new Set(viewer.members(branch)) : null;
    const hidden = [];
    const axis = "XYZ".indexOf(letter.toUpperCase());
    let low = Infinity, high = -Infinity, center;
    for (const {id,bounds} of rows) {
      if (members && !members.has(id)) {
        hidden.push(id);
        continue;
      }
      const a = bounds[0][axis], b = bounds[1][axis];
      low = Math.min(low, a);
      high = Math.max(high, b);
      if (id === through) center = a + (b-a)/2;
    }
    if (low > high) throw Error("No mesh in the selected branch");
    let level = Number(at);
    if (through) {
      if (center === undefined) throw Error("No visible mesh for --through");
      // Keep the exact midpoint, even for a single sheet between two parts.
      level = center;
    }
    viewer.show({section:{axis,level,side:keep === "high" ? 1 : -1}, hidden});
    const result = viewer.sectionData();
    if (!result.segments) throw Error("No section lines at this level");
    const focus = highlight ?? through;
    const selected = result.parts.some(p => p.id === focus) ? focus : null;
    if (highlight && !selected) throw Error("The highlighted mesh has no section lines");
    return {result, svg:drawing.svg(result, selected)};
  } finally {
    viewer.dispose();
  }
}

function main(argv) {
  if (argv.length === 1 && ["--help","-h"].includes(argv[0])) return console.log(usage);
  const args = argumentsFor(argv);
  if (fs.existsSync(args.out)) throw Error("Choose a new output directory");
  const {result,svg} = cut(fs.readFileSync(args.input), args);
  const json = JSON.stringify(result) + "\n";
  fs.mkdirSync(args.out);
  fs.writeFileSync(path.join(args.out, "section.svg"), svg, {flag:"wx"});
  fs.writeFileSync(path.join(args.out, "section.json"), json, {flag:"wx"});
  const count = (n, unit) => n+" "+unit+(n === 1 ? "" : "s");
  console.log(count(result.parts.length, "part") + ", " +
              count(result.segments, "segment") + " in " + args.out);
}

if (require.main === module) {
  try { main(process.argv.slice(2)); }
  catch (error) { console.error(error.message); process.exitCode = 1; }
}

module.exports = {argumentsFor, cut};
