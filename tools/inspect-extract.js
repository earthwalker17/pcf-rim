// SPDX-License-Identifier: MIT
/**
 * PCFExtract.one(arrayBuffer, manifest, id) -> {glb: ArrayBuffer, manifest}
 * PCFExtract.branch(arrayBuffer, manifest, id) -> {glb: ArrayBuffer, manifest}
 * PCFExtract.visible(arrayBuffer, manifest, ids) -> {glb: ArrayBuffer, manifest}
 *
 * Export one mesh or a branch at its root, or a set of complete meshes in the
 * open scene's coordinates. The JSON describes the entire input GLB, including
 * any mounting groups. Installation records refer to the original assembly,
 * even when the input was itself a detached module. Inputs remain unmodified.
 * No files, URLs or application state are read.
 *
 * Uses the kit's untextured triangle profile, also accepting interleaved
 * float positions, normals and UV0. Checks the whole assembly's metadata, then
 * reads vertex and index values only for the selected meshes.
 */
(() => {
  "use strict";

  const I = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
  const EMISSION = "KHR_materials_emissive_strength";
  const EVIDENCE = new Set(["design", "example", "film", "production", "product", "inferred"]);
  const LIMIT = 64 * 1024 * 1024;
  const align = n => Math.ceil(n / 4) * 4;
  const integer = n => Number.isSafeInteger(n) && n >= 0;
  const label = s => typeof s === "string" && s.trim().length > 0;
  const record = o => o !== null && typeof o === "object" && !Array.isArray(o);
  const list = a => Array.isArray(a) && a.length > 0;
  const close = (x,y) => Number.isFinite(x) && Number.isFinite(y) &&
    Math.abs(x-y) <= Math.max(1e-4, 1e-6 * Math.max(Math.abs(x), Math.abs(y)));

  function check(ok, message) {
    if (!ok) throw new Error(message);
  }

  function at(table, index, name) {
    check(integer(index) && index < table.length, "Invalid " + name + " index");
    return table[index];
  }

  function vector(a, n) {
    check(Array.isArray(a) && a.length === n, "Expected a " + n + "-vector");
    for (const x of a) check(Number.isFinite(x), "Non-finite vector component");
    return a;
  }

  function compare(actual, expected, what) {
    check(actual.every((x,i) => close(x,expected[i])), "Mismatch in " + what);
  }

  function read(buffer) {
    check(Object.prototype.toString.call(buffer) === "[object ArrayBuffer]" &&
      buffer.byteLength >= 28, "Expected a GLB ArrayBuffer");
    const view = new DataView(buffer);
    const u32 = p => view.getUint32(p, true);
    check(u32(0) === 0x46546c67 && u32(4) === 2 && u32(8) === view.byteLength,
      "Invalid GLB 2 header or length");
    const size = u32(12), bin = 20 + size;
    check(size > 0 && size <= LIMIT && size % 4 === 0 && u32(16) === 0x4e4f534a &&
      bin + 8 <= view.byteLength, "Invalid GLB JSON chunk");
    const length = u32(bin);
    check(u32(bin+4) === 0x004e4942 && length % 4 === 0 && bin+8+length === view.byteLength,
      "Expected exactly one embedded BIN chunk");
    const decoder = new TextDecoder("utf-8", {fatal:true});
    const doc = JSON.parse(decoder.decode(new Uint8Array(buffer,20,size)));
    check(doc?.asset?.version === "2.0" && Array.isArray(doc.buffers) &&
      doc.buffers.length === 1 && record(doc.buffers[0]) && !("uri" in doc.buffers[0]),
      "Expected glTF 2.0 with one embedded buffer");
    const bytes = doc.buffers[0].byteLength;
    check(integer(bytes) && bytes > 0 && align(bytes) === length, "Invalid BIN length");
    return {doc, data:new DataView(buffer,bin+8,bytes)};
  }

  // Matrices in both the manifest and the GLB are column-major.
  function matrix(m) {
    vector(m,16);
    check(m[3] === 0 && m[7] === 0 && m[11] === 0 && m[15] === 1,
      "Expected an affine matrix");
    return m;
  }

  function local(node) {
    if ("matrix" in node) {
      check(!("translation" in node || "rotation" in node || "scale" in node),
        "GLB matrix and TRS cannot be combined");
      return matrix(node.matrix);
    }
    const {translation = [0,0,0], scale = [1,1,1], rotation = [0,0,0,1]} = node;
    const [tx,ty,tz] = vector(translation,3), [a,b,c] = vector(scale,3);
    const [x,y,z,w] = vector(rotation,4), norm = x*x+y*y+z*z+w*w;
    check(Math.abs(norm-1) < 1e-5, "Invalid GLB rotation");
    const k = 2/norm;
    return [
      a*(1-k*(y*y+z*z)), a*k*(x*y+z*w), a*k*(x*z-y*w), 0,
      b*k*(x*y-z*w), b*(1-k*(x*x+z*z)), b*k*(y*z+x*w), 0,
      c*k*(x*z+y*w), c*k*(y*z-x*w), c*(1-k*(x*x+y*y)), 0,
      tx,ty,tz,1,
    ];
  }

  function multiply(a,b) {
    const out = [];
    for (let j=0; j<16; j+=4) {
      for (let i=0; i<4; i++) {
        out.push(a[i]*b[j] + a[i+4]*b[j+1] + a[i+8]*b[j+2] + a[i+12]*b[j+3]);
      }
    }
    return matrix(out);
  }

  function contactFrame(m) {
    // Invert the linear map once per selection. Pivoting, as in pcf.kit,
    // handles mirrored, skewed and small-scale frames without a volume cutoff.
    const rows = [0,1,2].map(i => [m[i],m[i+4],m[i+8], I[i],I[i+4],I[i+8]]);
    for (let k=0; k<3; k++) {
      for (let i=k+1; i<3; i++) {
        if (Math.abs(rows[i][k]) > Math.abs(rows[k][k])) [rows[i],rows[k]] = [rows[k],rows[i]];
      }
      const pivot = rows[k][k];
      check(Number.isFinite(pivot) && Math.abs(pivot) > 1e-12, "Singular contact frame");
      rows[k] = rows[k].map(x => x/pivot);
      for (let i=0; i<3; i++) {
        if (i === k) continue;
        const factor = rows[i][k];
        rows[i] = rows[i].map((x,j) => x-factor*rows[k][j]);
      }
    }
    return point => {
      const [x,y,z] = point.map((v,j) => v-m[12+j]);
      return vector(rows.map(r => r[3]*x+r[4]*y+r[5]*z),3);
    };
  }

  function box(lo,hi) {
    vector(lo,3);
    vector(hi,3);
    check(lo.every((v,i) => v <= hi[i]), "Invalid bounds");
    return [lo,hi];
  }

  function union(a,b) {
    if (!a || !b) return a || b;
    return [a[0].map((v,i) => Math.min(v,b[0][i])), a[1].map((v,i) => Math.max(v,b[1][i]))];
  }

  function transform(m, [lo,hi]) {
    // The extrema along each output axis are sums of three independent intervals.
    const min = m.slice(12,15), max = min.slice();
    for (let i=0; i<3; i++) {
      for (let j=0; j<3; j++) {
        const a = m[4*j+i]*lo[j], b = m[4*j+i]*hi[j];
        min[i] += Math.min(a,b);
        max[i] += Math.max(a,b);
      }
    }
    return box(min,max);
  }

  function profile(doc) {
    const tables = ["scenes","nodes","meshes","materials","accessors","bufferViews","buffers"];
    const keys = new Set(["asset","scene","extensionsUsed","extensionsRequired","extras",...tables]);
    check(Object.keys(doc).every(k => keys.has(k)), "Expected static, untextured GLB data");
    const {extensionsUsed = [], extensionsRequired = []} = doc;
    for (const names of [extensionsUsed,extensionsRequired]) {
      check(Array.isArray(names) && names.every(name => name === EMISSION) &&
        names.length <= 1 && names.length <= extensionsUsed.length, "Unsupported GLB extension");
    }
    check(!doc.asset.extensions && doc.scene === 0 && doc.scenes?.length === 1 &&
      list(doc.scenes[0]?.nodes), "Expected one static scene");
    for (const key of tables) {
      check(list(doc[key]) && doc[key].every(row => record(row) &&
        (key === "materials" || !("extensions" in row))), "Invalid or extended GLB " + key);
    }
    for (const mat of doc.materials) {
      const {pbrMetallicRoughness:pbr = {}, extensions = {}} = mat;
      check(label(mat.name) && record(pbr) && record(extensions) && !pbr.extensions &&
        ![...Object.keys(mat),...Object.keys(pbr)].some(key => key.endsWith("Texture")),
        "Expected named, untextured materials");
      const {baseColorFactor = [1,1,1,1], metallicFactor = 1, roughnessFactor = 1} = pbr;
      const {emissiveFactor = [0,0,0], alphaMode = "OPAQUE", alphaCutoff = 0.5,
        doubleSided = false} = mat;
      const factors = [...vector(baseColorFactor,4), ...vector(emissiveFactor,3),
        metallicFactor,roughnessFactor];
      check(factors.every(v => Number.isFinite(v) && v >= 0 && v <= 1) &&
        ["OPAQUE","BLEND","MASK"].includes(alphaMode) && typeof doubleSided === "boolean" &&
        Number.isFinite(alphaCutoff) && alphaCutoff >= 0, "Invalid material factors");
      for (const [key,ext] of Object.entries(extensions)) {
        check(key === EMISSION && extensionsUsed.includes(key) && record(ext) &&
          (!("emissiveStrength" in ext) || Number.isFinite(ext.emissiveStrength) &&
            ext.emissiveStrength >= 0), "Unsupported material extension");
      }
    }
  }

  function accessor(doc,index,kind) {
    const acc = at(doc.accessors,index,"accessor");
    const view = at(doc.bufferViews,acc.bufferView,"buffer view");
    const {byteOffset:start = 0, byteLength:length} = view;
    const {byteOffset:offset = 0, count, componentType:type} = acc;
    const indices = kind === "indices", uv = kind === "TEXCOORD_0";
    const width = indices ? ({5121:1,5123:2,5125:4})[type] : uv ? 8 : 12;
    const {byteStride:stride = width} = view;
    check(!("sparse" in acc) && (!("normalized" in acc) || acc.normalized === false) &&
      integer(count) && count > 0 &&
      (indices ? integer(type) && width && acc.type === "SCALAR" && !("byteStride" in view)
        : type === 5126 && acc.type === (uv ? "VEC2" : "VEC3")),
      "Invalid dense " + kind + " accessor");
    const unit = indices ? width : 4;
    check(view.buffer === 0 && integer(start) && integer(offset) && integer(length) &&
      start + length <= doc.buffers[0].byteLength && start % unit === 0 && offset % unit === 0 &&
      integer(stride) && stride >= width && stride <= 252 && stride % unit === 0 &&
      offset + (count-1)*stride + width <= length, "Invalid " + kind + " byte range");
    return {index,kind,width,stride,start:start+offset,acc};
  }

  function meshInfo(doc,mesh) {
    check(!("weights" in mesh) && list(mesh.primitives), "Expected a static mesh");
    const names = new Set(), streams = new Map();
    let bounds;
    for (const p of mesh.primitives) {
      check(record(p) && !("targets" in p || "extensions" in p) &&
        (!("mode" in p) || p.mode === 4) && record(p.attributes) &&
        Object.keys(p.attributes).every(k => k === "POSITION" || k === "NORMAL" || k === "TEXCOORD_0"),
        "Expected static triangles with positions and optional normals and UV0");
      names.add(at(doc.materials,p.material,"material").name);
      const pos = accessor(doc,p.attributes.POSITION,"POSITION");
      streams.set(pos.index,pos);
      bounds = union(bounds,box(pos.acc.min,pos.acc.max));
      for (const kind of ["NORMAL","TEXCOORD_0"]) {
        if (!(kind in p.attributes)) continue;
        const stream = accessor(doc,p.attributes[kind],kind);
        check(stream.acc.count === pos.acc.count,
          kind === "NORMAL" ? "Mismatched normal count" : "Mismatched UV0 count");
        if (!streams.has(stream.index)) streams.set(stream.index,stream);
      }
      let count = pos.acc.count;
      if ("indices" in p) {
        const indices = accessor(doc,p.indices,"indices");
        indices.limit = Math.min(count, streams.get(indices.index)?.limit ?? count);
        streams.set(indices.index,indices);
        count = indices.acc.count;
      }
      check(count % 3 === 0, "Incomplete triangle");
    }
    return {bounds,names,streams};
  }

  function match(doc,manifest) {
    check(manifest?.schema_version === 1 && manifest.units === "m" && manifest.basis === "glTF" &&
      list(manifest.parts) && manifest.parts.length === doc.nodes.length,
      "Expected the matching complete PCF v1 manifest in glTF metres");
    const rows = new Map();
    for (const row of manifest.parts) {
      check(record(row) && label(row.id) && !rows.has(row.id), "Invalid or duplicate manifest ID");
      check((row.kind === "group" || row.kind === "part") && EVIDENCE.has(row.evidence) &&
        Array.isArray(row.materials) && new Set(row.materials).size === row.materials.length &&
        (!("instances" in row) || Array.isArray(row.instances) && row.instances.length === 0),
        "Expected individual static parts and mounting groups");
      rows.set(row.id,row);
    }
    const meshes = doc.meshes.map(mesh => meshInfo(doc,mesh));
    const seen = new Set(), order = [];
    function visit(index,parent) {
      const node = at(doc.nodes,index,"node"), key = node.extras?.pcf_id;
      const row = rows.get(key);
      check(row && !seen.has(key), "Missing or repeated GLB part ID");
      seen.add(key);
      check(!("skin" in node || "weights" in node || "camera" in node) &&
        (!("children" in node) || Array.isArray(node.children)), "Expected a static GLB node");
      check(row.parent === (parent?.row.id ?? null), "Manifest and GLB parents disagree");
      const frame = local(node), world = parent ? multiply(parent.world,frame) : frame;
      compare(world,matrix(row.world),"world transform");
      compare(frame,matrix(row.local),"local transform");
      const {installed_parent:mount = row.parent, installed_world:installed = row.world} = row;
      check((mount === null || label(mount) && mount !== key) &&
        (!rows.has(mount) || mount === row.parent), "Invalid installed parent");
      matrix(installed);
      if (parent) compare(multiply(parent.installed,frame),installed,"installed transform");
      else if (!world.every((x,i) => close(x,I[i]))) compare(world,installed,"root transform");
      const extras = node.extras;
      if ("pcf_parent" in extras) {
        check(extras.pcf_parent === (mount ?? "") || extras.pcf_parent === mount,
          "GLB attachment and installed parent disagree");
      }
      if ("contact_points" in row) {
        check(Array.isArray(row.contact_points), "Invalid contact points");
        for (const point of row.contact_points) vector(point,3);
      }
      for (const field of ["module","role","source","evidence"]) {
        const pcf = "pcf_" + field;
        if (field in row && pcf in extras) {
          check(row[field] === extras[pcf], "Mismatch in " + field);
        }
      }
      let mesh, own;
      if (row.kind === "group") {
        check(!("mesh" in node) && !row.materials.length, "Group contains a mesh or materials");
      } else {
        mesh = at(meshes,node.mesh,"mesh");
        check(row.materials.length === mesh.names.size && row.materials.every(m => mesh.names.has(m)),
          "Manifest and GLB materials disagree");
        own = transform(world,mesh.bounds);
      }
      order.push({index,node,row,parent,world,installed,mount,mesh,own});
    }
    for (const root of doc.scenes[0].nodes) visit(root,null);
    for (const item of order) {
      for (const child of item.node.children ?? []) visit(child,item);
    }
    check(order.length === doc.nodes.length, "Missing or unreachable GLB nodes");
    for (let i=order.length-1; i>=0; i--) {
      const item = order[i];
      const {row,parent,own,subtree} = item;
      if ("bounds" in row) {
        const actual = own || subtree;
        check(actual && Array.isArray(row.bounds) && row.bounds.length === 2, "Invalid part bounds");
        const expected = box(...row.bounds);
        for (let i=0; i<2; i++) compare(actual[i],expected[i],"manifest bounds");
      }
      if (parent) parent.subtree = union(parent.subtree,union(own,subtree));
    }
    return order;
  }

  function subtree(order,id,descendants) {
    const root = order.find(item => item.row.id === id);
    if (!descendants) {
      check(root?.mesh, "Select an existing mesh ID, not a mounting group");
      return [root];
    }
    check(root, "Select an existing part or group ID");
    check(root.own || root.subtree, "The selected branch contains no mesh");
    // Parent links were matched against the manifest. The walk is parent-first,
    // even if neither input table follows the hierarchy or uses related names.
    const selected = new Set([root]);
    for (const item of order) {
      if (selected.has(item.parent)) selected.add(item);
    }
    return [...selected];
  }

  function validate(data,stream) {
    const {acc,start,stride,width,kind,limit} = stream;
    const min = [Infinity,Infinity,Infinity], max = [-Infinity,-Infinity,-Infinity];
    for (let i=0, p=start; i<acc.count; i++, p+=stride) {
      if (kind === "indices") {
        const n = width === 1 ? data.getUint8(p) :
          width === 2 ? data.getUint16(p,true) : data.getUint32(p,true);
        check(n < limit && n !== 2**(8*width)-1, "Invalid triangle index");
      } else {
        for (let j=0; j<width/4; j++) {
          const n = data.getFloat32(p+4*j,true);
          check(Number.isFinite(n), "Non-finite vertex data");
          min[j] = Math.min(min[j],n);
          max[j] = Math.max(max[j],n);
        }
      }
    }
    if (kind === "POSITION") {
      compare(min,acc.min,"position minima");
      compare(max,acc.max,"position maxima");
    }
  }

  function write(doc, data, streams) {
    const json = new TextEncoder().encode(JSON.stringify(doc));
    const size = align(json.length), bin = 20+size, length = doc.buffers[0].byteLength;
    check(size <= LIMIT && bin+8+length < 2**32, "Extracted part exceeds GLB limits");
    const out = new ArrayBuffer(bin+8+length);
    const header = new DataView(out), bytes = new Uint8Array(out);
    [0x46546c67,2,out.byteLength,size,0x4e4f534a].forEach((n,i) => header.setUint32(i*4,n,true));
    bytes.set(json,20);
    bytes.fill(32,20+json.length,bin);
    header.setUint32(bin,length,true);
    header.setUint32(bin+4,0x004e4942,true);
    const source = new Uint8Array(data.buffer,data.byteOffset,data.byteLength);
    let i = 0;
    for (const {start,stride,width,acc} of streams.values()) {
      let dst = bin+8+doc.bufferViews[i++].byteOffset;
      if (width === stride) {
        bytes.set(source.subarray(start,start+width*acc.count),dst);
      } else {
        // Copy only the requested fields, excluding padding and unrelated data.
        for (let j=0, p=start; j<acc.count; j++, p+=stride) {
          for (let k=0; k<width; k++) bytes[dst++] = source[p+k];
        }
      }
    }
    return out;
  }

  function extract(doc,data,items,inScene = false) {
    // The parsed GLB is private to this call, so remap its selected records in place.
    const out = {
      asset:doc.asset, scene:0, scenes:[{nodes:[0]}], nodes:[], meshes:[],
      materials:[], accessors:[], bufferViews:[], buffers:[{byteLength:0}],
    };
    const nodes = new Map(items.map(({index},i) => [index,i]));
    if (inScene) {
      const scene = doc.scenes[0];
      const roots = scene.nodes.filter(n => nodes.has(n)).map(n => nodes.get(n));
      out.scenes = [{...scene,nodes:roots}];
      out.buffers = [{...doc.buffers[0],byteLength:0}];
      if ("extras" in doc) out.extras = doc.extras;
    }
    const meshes = new Map(), streams = new Map();
    for (const {node,mesh} of items) {
      if (!inScene && !out.nodes.length) {
        for (const key of ["matrix","translation","rotation","scale"]) delete node[key];
      }
      const children = (node.children ?? []).filter(n => nodes.has(n));
      if (children.length) node.children = children.map(n => nodes.get(n));
      else delete node.children;
      out.nodes.push(node);
      if (!mesh) continue;
      if (!meshes.has(node.mesh)) {
        meshes.set(node.mesh,out.meshes.length);
        out.meshes.push(doc.meshes[node.mesh]);
        // Shared indices must be valid for the smallest referenced position
        // array. A position stream used as a normal still needs its extrema.
        for (const [index,stream] of mesh.streams) {
          const prior = streams.get(index);
          if (!prior || stream.kind === "POSITION") streams.set(index,stream);
          else if (stream.kind === "indices") prior.limit = Math.min(prior.limit,stream.limit);
        }
      }
      node.mesh = meshes.get(node.mesh);
    }
    const arrays = new Map(), materials = new Map();
    let end = 0;
    for (const [index,stream] of streams) {
      const {acc,width,kind} = stream, length = width * acc.count;
      check(end+length <= data.byteLength + 3*streams.size, "Overlapping geometry exceeds input size");
      validate(data,stream);
      arrays.set(index,out.accessors.length);
      acc.bufferView = out.bufferViews.length;
      delete acc.byteOffset;
      out.accessors.push(acc);
      out.bufferViews.push({buffer:0, byteOffset:end, byteLength:length,
        target:kind === "indices" ? 34963 : 34962});
      end = align(end+length);
    }
    out.buffers[0].byteLength = end;
    for (const mesh of out.meshes) {
      for (const p of mesh.primitives) {
        if (!materials.has(p.material)) {
          materials.set(p.material,out.materials.length);
          out.materials.push(doc.materials[p.material]);
        }
        p.material = materials.get(p.material);
        for (const k of Object.keys(p.attributes)) p.attributes[k] = arrays.get(p.attributes[k]);
        if ("indices" in p) p.indices = arrays.get(p.indices);
      }
    }
    if (out.materials.some(m => m.extensions?.[EMISSION])) {
      out.extensionsUsed = [EMISSION];
      if (doc.extensionsRequired?.includes(EMISSION)) out.extensionsRequired = [EMISSION];
    }
    return write(out,data,streams);
  }

  function placement(items,source = null) {
    const root = source ? null : items[0], rows = new Map(), subtrees = new Map();
    let toLocal;
    for (const item of items) {
      const row = JSON.parse(JSON.stringify(item.row));
      if (root && "contact_points" in row) {
        toLocal ??= contactFrame(root.row.world);
        row.contact_points = row.contact_points.map(toLocal);
      }
      row.installed_parent = item.mount;
      row.installed_world = item.installed.slice();
      if (item === root) {
        row.parent = null;
        row.local = I.slice();
        row.world = I.slice();
      } else if (root) {
        row.world = multiply(rows.get(item.parent).world,row.local);
      }
      // Transform mesh-local boxes directly. Reorienting an already expanded
      // world box would overestimate the bounds of a rotated or skewed group.
      if (!item.mesh) delete row.bounds;
      else if (!root) row.bounds ??= item.own;
      else row.bounds = item === root ? item.mesh.bounds : transform(row.world,item.mesh.bounds);
      rows.set(item,row);
    }
    for (let i=items.length-1; i>=0; i--) {
      const item = items[i], row = rows.get(item);
      const own = source && item.mesh ? item.own : row.bounds;
      const box = union(own,subtrees.get(item));
      if (box && !item.mesh) row.bounds = box.map(v => v.slice());
      if (rows.has(item.parent)) subtrees.set(item.parent,union(subtrees.get(item.parent),box));
    }
    const result = source ? JSON.parse(JSON.stringify({...source,parts:[]})) :
      {schema_version:1,units:"m",basis:"glTF"};
    result.parts = [...rows.values()];
    return result;
  }

  function select(arrayBuffer,manifestObject,id,descendants) {
    check(label(id), descendants ? "Expected a part or group ID" : "Expected a mesh ID");
    const {doc,data} = read(arrayBuffer);
    profile(doc);
    const items = subtree(match(doc,manifestObject),id,descendants);
    return {glb:extract(doc,data,items),manifest:placement(items)};
  }

  function one(arrayBuffer,manifestObject,id) {
    return select(arrayBuffer,manifestObject,id,false);
  }

  function branch(arrayBuffer,manifestObject,id) {
    return select(arrayBuffer,manifestObject,id,true);
  }

  function emptyMount(item) {
    item.mesh = null;
    delete item.node.mesh;
    item.row = {...item.row,kind:"group"};
    // Custom properties may mirror the sidecar in node extras. A mount no
    // longer contributes a contact patch or a weight to a support estimate.
    for (const metadata of [item.row,item.node.extras]) {
      for (const key of ["contact_points","support_group","weight","materials","bounds"]) {
        delete metadata[key];
        delete metadata["pcf_" + key];
      }
      delete metadata.pcf_contacts;
      if (metadata.pcf_kind === "part") metadata.pcf_kind = "group";
    }
    item.row.materials = [];
  }

  function visible(arrayBuffer,manifestObject,ids) {
    check(list(ids), "Expected a nonempty array of mesh IDs");
    const pending = new Set();
    for (const id of ids) {
      check(label(id) && !pending.has(id), "Invalid or duplicate mesh ID");
      pending.add(id);
    }
    const {doc,data} = read(arrayBuffer);
    profile(doc);
    const order = match(doc,manifestObject), keep = new Set();
    // One reverse pass marks every needed frame, even on a long shared chain.
    // A hidden mesh ancestor keeps its original transform as an empty mount.
    for (let i=order.length-1; i>=0; i--) {
      const item = order[i], {row,parent} = item;
      if (pending.delete(row.id)) {
        check(item.mesh, "Select mesh IDs, not mounting groups");
        keep.add(item);
      } else if (!keep.has(item)) continue;
      else if (item.mesh) emptyMount(item);
      if (parent) keep.add(parent);
    }
    check(!pending.size, "Unknown mesh ID");
    const items = order.filter(item => keep.has(item));
    return {glb:extract(doc,data,items,true),manifest:placement(items,manifestObject)};
  }

  const api = Object.freeze({one,branch,visible});
  globalThis.PCFExtract = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
