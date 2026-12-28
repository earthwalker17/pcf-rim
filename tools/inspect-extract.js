// SPDX-License-Identifier: MIT
/**
 * PCFExtract.one(arrayBuffer, manifest, id) -> {glb: ArrayBuffer, manifest}
 * PCFExtract.branch(arrayBuffer, manifest, id) -> {glb: ArrayBuffer, manifest}
 * PCFExtract.visible(arrayBuffer, manifest, ids) -> {glb: ArrayBuffer, manifest}
 * PCFExtract.inspect(arrayBuffer, manifest = null) -> {mapped, images, materials}
 *
 * Export one mesh or a branch at its root, or a set of complete meshes in the
 * open scene's coordinates. The JSON describes the entire input GLB, including
 * any mounting groups. Installation records refer to the original assembly,
 * even when the input was itself a detached module. Inputs remain unmodified.
 * No files, URLs or application state are read.
 *
 * Handles the kit's triangles, optional UV0 and the embedded RGB8 maps and
 * tangent frames from pcf.surface and pcf.decal. Checks all metadata and PNG
 * containers, then reads vertex and index values only for the selected meshes.
 */
(() => {
  "use strict";

  const I = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
  const EMISSION = "KHR_materials_emissive_strength";
  const COAT = "KHR_materials_clearcoat";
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
    check(Array.isArray(table) && integer(index) && index < table.length, "Invalid " + name + " index");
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

  // The two PCF writers emit IHDR, one or more IDAT chunks and IEND. Verify
  // that exact envelope in place. No decoder, image allocation or URL lookup
  // is involved. CRC covers the chunk type and its data, not decoded pixels.
  const crc = new Uint32Array(256);
  for (let i=0; i<256; i++) {
    let v = i;
    for (let k=0; k<8; k++) v = (v >>> 1) ^ (v & 1 ? 0xedb88320 : 0);
    crc[i] = v;
  }

  function png(data, start, length) {
    const end = start + length;
    check(length >= 57 && data.getUint32(start) === 0x89504e47 &&
      data.getUint32(start+4) === 0x0d0a1a0a, "Invalid PNG signature or size");
    const bytes = new Uint8Array(data.buffer,data.byteOffset,data.byteLength);
    let compressed = 0, header = 0;
    for (let p=start+8; p+12<=end;) {
      const n = data.getUint32(p), tag = data.getUint32(p+4), next = p+12+n;
      check(next <= end, "PNG chunk outside image view");
      if (p === start+8) {
        check(n === 13 && tag === 0x49484452, "Expected PNG IHDR");
        const width = data.getUint32(p+8), height = data.getUint32(p+12);
        check(width > 0 && width <= 8192 && height > 0 && height <= 8192 &&
          data.getUint32(p+16) === 0x08020000 && bytes[p+20] === 0,
        "Expected a non-interlaced RGB8 PNG up to 8192 pixels on each axis");
      } else if (tag === 0x49444154) {
        for (let j=0; j<n && compressed+j<2; j++) header = 256*header + bytes[p+8+j];
        compressed += n;
      } else {
        check(tag === 0x49454e44 && !n && next === end && compressed >= 8 &&
          (header & 0x0f20) === 0x0800 && header < 0x8000 && header % 31 === 0,
        "Invalid PNG chunks or compression header");
      }
      let v = -1;
      for (let j=p+4; j<next-4; j++) v = (v >>> 8) ^ crc[(v ^ bytes[j]) & 255];
      check((~v >>> 0) === data.getUint32(next-4), "Invalid PNG checksum");
      if (tag === 0x49454e44) return;
      p = next;
    }
    throw new Error("Missing PNG end marker");
  }

  function fields(item,keys,what) {
    check(record(item) && Object.keys(item).every(k => keys.includes(k)),
      "Unsupported " + what + " fields");
  }

  function images(doc,data) {
    if (!doc.images && !doc.textures && !doc.samplers) return;
    check(list(doc.images) && list(doc.textures), "Missing embedded images or textures");
    for (const item of doc.samplers ?? []) {
      fields(item,["name","extras","minFilter","magFilter","wrapS","wrapT"],"sampler");
      const {wrapS=10497,wrapT=10497,minFilter=9987,magFilter=9729} = item;
      check([wrapS,wrapT].every(x => [33071,33648,10497].includes(x)) &&
        [9728,9729].includes(magFilter) && [9728,9729,9984,9985,9986,9987].includes(minFilter),
      "Invalid sampler");
    }
    for (const item of doc.textures) {
      fields(item,["name","extras","source","sampler"],"texture");
      at(doc.images,item.source,"image");
      if ("sampler" in item) at(doc.samplers,item.sampler,"sampler");
    }
    const pictures = new Set();
    for (const item of doc.images) {
      fields(item,["name","extras","mimeType","bufferView"],"embedded image");
      check(item.mimeType === "image/png", "Expected an embedded PNG");
      const view = at(doc.bufferViews,item.bufferView,"image view");
      fields(view,["name","extras","buffer","byteOffset","byteLength"],"image view");
      pictures.add(view);
    }
    // Disallow geometry pointing inside a map, including through a second
    // bufferView. Repeated image references may use the same view.
    for (const acc of doc.accessors) {
      check(!pictures.has(at(doc.bufferViews,acc.bufferView,"accessor view")),
        "Image view used as an accessor");
    }
    const offset = v => v.byteOffset === undefined ? 0 : v.byteOffset;
    const ordered = doc.bufferViews.slice().sort((a,b) => offset(a) - offset(b));
    let last = 0, pictureEnd = 0;
    for (const view of ordered) {
      const start = offset(view), length = view.byteLength, end = start + length;
      check(view.buffer === 0 && integer(start) && integer(length) && length > 0 &&
        end <= data.byteLength && start >= pictureEnd, "Invalid or overlapping buffer view");
      if (pictures.has(view)) {
        check(start % 4 === 0 && start >= last, "Unaligned or overlapping image view");
        png(data,start,length);
        pictureEnd = end;
      }
      last = Math.max(last,end);
    }
  }

  function bindings(mat) {
    const refs = [], pbr = mat.pbrMetallicRoughness ?? {};
    for (const key of ["baseColorTexture","metallicRoughnessTexture"]) {
      if (key in pbr) refs.push(pbr[key]);
    }
    if ("normalTexture" in mat) refs.push(mat.normalTexture);
    return refs;
  }

  function profile(doc,data) {
    const tables = ["scenes","nodes","meshes","materials","accessors","bufferViews","buffers"];
    for (const key of ["images","textures","samplers"]) if (key in doc) tables.push(key);
    const keys = new Set(["asset","scene","extensionsUsed","extensionsRequired","extras",...tables]);
    check(Object.keys(doc).every(k => keys.has(k)), "Expected static PCF GLB data");
    const {extensionsUsed = [], extensionsRequired = []} = doc;
    for (const names of [extensionsUsed,extensionsRequired]) {
      check(Array.isArray(names) && new Set(names).size === names.length &&
        names.every(name => [EMISSION,COAT].includes(name) && extensionsUsed.includes(name)),
      "Unsupported or undeclared GLB extension");
    }
    check(!doc.asset.extensions && doc.scene === 0 && doc.scenes?.length === 1 &&
      list(doc.scenes[0]?.nodes), "Expected one static scene");
    for (const key of tables) {
      check(list(doc[key]) && doc[key].every(row => record(row) &&
        (key === "materials" || !("extensions" in row))), "Invalid or extended GLB " + key);
    }
    images(doc,data);
    for (const mat of doc.materials) {
      const {pbrMetallicRoughness:pbr = {}, extensions = {}} = mat;
      check(label(mat.name) && record(pbr) && record(extensions) && !("extensions" in pbr) &&
        Object.keys(mat).every(k => !k.endsWith("Texture") || k === "normalTexture") &&
        Object.keys(pbr).every(k => !k.endsWith("Texture") ||
          k === "baseColorTexture" || k === "metallicRoughnessTexture"),
      "Expected named PCF materials with supported textures");
      for (const info of bindings(mat)) {
        const keys = ["index","texCoord","extras"];
        if (info === mat.normalTexture) keys.push("scale");
        fields(info,keys,"material texture");
        at(doc.textures,info.index,"material texture");
        check((!("texCoord" in info) || info.texCoord === 0) &&
          (!("scale" in info) || Number.isFinite(info.scale) && info.scale >= 0),
        "Invalid material texture coordinates or scale");
      }
      const {baseColorFactor = [1,1,1,1], metallicFactor = 1, roughnessFactor = 1} = pbr;
      const {emissiveFactor = [0,0,0], alphaMode = "OPAQUE", alphaCutoff = 0.5,
        doubleSided = false} = mat;
      const factors = [...vector(baseColorFactor,4), ...vector(emissiveFactor,3),
        metallicFactor,roughnessFactor];
      check(factors.every(v => Number.isFinite(v) && v >= 0 && v <= 1) &&
        ["OPAQUE","BLEND","MASK"].includes(alphaMode) && typeof doubleSided === "boolean" &&
        Number.isFinite(alphaCutoff) && alphaCutoff >= 0, "Invalid material factors");
      for (const [key,ext] of Object.entries(extensions)) {
        check(extensionsUsed.includes(key), "Undeclared material extension");
        if (key === EMISSION) {
          fields(ext,["emissiveStrength","extras"],"material extension");
          check(!("emissiveStrength" in ext) || Number.isFinite(ext.emissiveStrength) &&
            ext.emissiveStrength >= 0, "Invalid material emissive strength");
        } else {
          fields(ext,["clearcoatFactor","clearcoatRoughnessFactor","extras"],"clearcoat");
          const {clearcoatFactor=0,clearcoatRoughnessFactor=0} = ext;
          check([clearcoatFactor,clearcoatRoughnessFactor].every(v =>
            Number.isFinite(v) && v >= 0 && v <= 1), "Invalid material clearcoat factors");
        }
      }
    }
  }

  function accessor(doc,index,kind) {
    const acc = at(doc.accessors,index,"accessor");
    const view = at(doc.bufferViews,acc.bufferView,"buffer view");
    const {byteOffset:start = 0, byteLength:length} = view;
    const {byteOffset:offset = 0, count, componentType:type} = acc;
    const indices = kind === "indices";
    const components = kind === "TEXCOORD_0" ? 2 : kind === "TANGENT" ? 4 : 3;
    const width = indices ? ({5121:1,5123:2,5125:4})[type] : components * 4;
    const {byteStride:stride = width} = view;
    check(!("sparse" in acc) && (!("normalized" in acc) || acc.normalized === false) &&
      integer(count) && count > 0 &&
      (indices ? integer(type) && width && acc.type === "SCALAR" && !("byteStride" in view)
        : type === 5126 && acc.type === "VEC" + components),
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
        Object.keys(p.attributes).every(k => ["POSITION","NORMAL","TEXCOORD_0","TANGENT"].includes(k)),
        "Expected static triangles with positions and optional normals, UV0 and tangents");
      const mat = at(doc.materials,p.material,"material");
      names.add(mat.name);
      check(!bindings(mat).length || "TEXCOORD_0" in p.attributes, "Mapped primitive needs UV0");
      check(!mat.normalTexture || "TANGENT" in p.attributes, "Normal map needs tangents");
      check(!("TANGENT" in p.attributes) ||
        "NORMAL" in p.attributes && "TEXCOORD_0" in p.attributes, "Tangent needs normals and UV0");
      const pos = accessor(doc,p.attributes.POSITION,"POSITION");
      streams.set(pos.index,pos);
      bounds = union(bounds,box(pos.acc.min,pos.acc.max));
      for (const kind of ["NORMAL","TEXCOORD_0","TANGENT"]) {
        if (!(kind in p.attributes)) continue;
        const stream = accessor(doc,p.attributes[kind],kind);
        check(stream.acc.count === pos.acc.count,
          kind === "NORMAL" ? "Mismatched normal count" :
            kind === "TANGENT" ? "Mismatched tangent count" : "Mismatched UV0 count");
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

  function validateFrame(data,tangent,normal) {
    // PCF normals allow a 5e-4 length error. Check the paired frame, since
    // the same tangent accessor may be used with different normal arrays.
    let p = tangent.start, q = normal.start;
    for (let i=0; i<tangent.acc.count; i++, p+=tangent.stride, q+=normal.stride) {
      const x = data.getFloat32(p,true), y = data.getFloat32(p+4,true);
      const z = data.getFloat32(p+8,true), sign = data.getFloat32(p+12,true);
      const a = data.getFloat32(q,true), b = data.getFloat32(q+4,true), c = data.getFloat32(q+8,true);
      check((sign === 1 || sign === -1) && Math.abs(x*x+y*y+z*z-1) <= .001001 &&
        Math.abs(a*a+b*b+c*c-1) <= .001001 && Math.abs(a*x+b*y+c*z) <= .0005,
        "Invalid tangent frame");
    }
  }

  function collectMaps(doc,out) {
    // Walk only the retained materials. Preserve shared images, samplers and
    // buffer views by remapping each original table index exactly once.
    const copies = [], seen = {
      textures:new Map(), images:new Map(), samplers:new Map(), bufferViews:new Map(),
    };
    function include(key,index) {
      const map = seen[key];
      if (map.has(index)) return map.get(index);
      const row = doc[key][index], table = out[key] ??= [];
      map.set(index,table.length);
      table.push(row);
      if (key === "textures") {
        row.source = include("images",row.source);
        if ("sampler" in row) row.sampler = include("samplers",row.sampler);
      } else if (key === "images") {
        row.bufferView = include("bufferViews",row.bufferView);
      } else if (key === "bufferViews") {
        const dst = out.buffers[0].byteLength;
        copies.push({start:row.byteOffset ?? 0,dst,length:row.byteLength});
        row.byteOffset = dst;
        out.buffers[0].byteLength = align(dst + row.byteLength);
      }
      return map.get(index);
    }
    for (const mat of out.materials) {
      for (const info of bindings(mat)) info.index = include("textures",info.index);
    }
    return copies;
  }

  function write(doc, data, streams, copies) {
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
    for (const {start,dst,length} of copies) {
      bytes.set(source.subarray(start,start+length),bin+8+dst);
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
      if (kind !== "TANGENT") validate(data,stream);
      arrays.set(index,out.accessors.length);
      acc.bufferView = out.bufferViews.length;
      delete acc.byteOffset;
      out.accessors.push(acc);
      out.bufferViews.push({buffer:0, byteOffset:end, byteLength:length,
        target:kind === "indices" ? 34963 : 34962});
      end = align(end+length);
    }
    out.buffers[0].byteLength = end;
    const checked = new Set();
    for (const mesh of out.meshes) {
      for (const p of mesh.primitives) {
        const {TANGENT,NORMAL} = p.attributes;
        if (TANGENT !== undefined) {
          const pair = TANGENT + "/" + NORMAL;
          if (!checked.has(pair)) {
            validateFrame(data,streams.get(TANGENT),streams.get(NORMAL));
            checked.add(pair);
          }
        }
        if (!materials.has(p.material)) {
          materials.set(p.material,out.materials.length);
          out.materials.push(doc.materials[p.material]);
        }
        p.material = materials.get(p.material);
        for (const k of Object.keys(p.attributes)) p.attributes[k] = arrays.get(p.attributes[k]);
        if ("indices" in p) p.indices = arrays.get(p.indices);
      }
    }
    const used = (doc.extensionsUsed ?? []).filter(k => out.materials.some(m => m.extensions?.[k]));
    const required = (doc.extensionsRequired ?? []).filter(k => used.includes(k));
    if (used.length) out.extensionsUsed = used;
    if (required.length) out.extensionsRequired = required;
    const copies = collectMaps(doc,out);
    return write(out,data,streams,copies);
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

  function inspect(arrayBuffer,manifestObject = null) {
    // Preflight never builds a second GLB. The actual extraction still checks
    // each retained vertex stream and triangle index before writing any data.
    const {doc,data} = read(arrayBuffer);
    profile(doc,data);
    if (manifestObject === null) {
      for (const mesh of doc.meshes) meshInfo(doc,mesh);
    } else {
      match(doc,manifestObject);
    }
    return {mapped:doc.materials.some(m => bindings(m).length > 0),
      images:doc.images?.length ?? 0,materials:doc.materials.length};
  }

  function select(arrayBuffer,manifestObject,id,descendants) {
    check(label(id), descendants ? "Expected a part or group ID" : "Expected a mesh ID");
    const {doc,data} = read(arrayBuffer);
    profile(doc,data);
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
    profile(doc,data);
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

  const api = Object.freeze({one,branch,visible,inspect});
  globalThis.PCFExtract = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
