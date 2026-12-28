// SPDX-License-Identifier: MIT
/* Standalone PCF static inspection renderer. Load this as a classic script or
 * require it in Node. Inputs are embedded GLB 2.0 triangles in glTF metres.
 * PCF instances are distinct nodes sharing geometry. The shading model uses
 * opaque PBR and emissive factors. It never requests images or external data.
 */
(function (root) {
  "use strict";

  function check(ok, message) {
    if (!ok) throw new Error(message);
  }

  const natural = value => Number.isSafeInteger(value) && value >= 0;
  const field = value => typeof value === "string" ? value : "";

  function at(list, index, name) {
    check(Array.isArray(list) && natural(index) && index < list.length, "Invalid " + name);
    return list[index];
  }

  function vector(values, n) {
    check(Array.isArray(values) && values.length === n && values.every(Number.isFinite),
      "Expected a finite " + n + "-vector");
    return values;
  }

  const dot = (a, b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
  const sub = (a, b) => a.map((x, i) => x - b[i]);
  const cross = (a, b) => [
    a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0],
  ];
  const emptyBox = () => [[Infinity, Infinity, Infinity], [-Infinity, -Infinity, -Infinity]];

  function expand(box, p) {
    for (let i = 0; i < 3; i++) {
      box[0][i] = Math.min(box[0][i], p[i]);
      box[1][i] = Math.max(box[1][i], p[i]);
    }
  }

  // Column-major transforms throughout. Scale applies to the local axes.
  function local(node) {
    if ("matrix" in node) {
      const m = vector(node.matrix, 16);
      check(!("scale" in node || "rotation" in node || "translation" in node) &&
        !m[3] && !m[7] && !m[11] && m[15] === 1, "Expected an affine matrix without TRS");
      return m;
    }
    const [tx,ty,tz] = vector(node.translation ?? [0,0,0], 3);
    const [a,b,c] = vector(node.scale ?? [1,1,1], 3);
    const [x,y,z,w] = vector(node.rotation ?? [0,0,0,1], 4);
    const length = x*x + y*y + z*z + w*w;
    check(Math.abs(length - 1) < 1e-4, "Invalid glTF rotation");
    const k = 2/length;
    return [
      a*(1-k*(y*y+z*z)), a*k*(x*y+z*w),     a*k*(x*z-y*w),     0,
      b*k*(x*y-z*w),     b*(1-k*(x*x+z*z)), b*k*(y*z+x*w),     0,
      c*k*(x*z+y*w),     c*k*(y*z-x*w),     c*(1-k*(x*x+y*y)), 0,
      tx, ty, tz, 1,
    ];
  }

  function multiply(a, b) {
    return b.map((_, i) => {
      const row = i % 4, col = i - row;
      return a[row]*b[col] + a[row+4]*b[col+1] + a[row+8]*b[col+2] + a[row+12]*b[col+3];
    });
  }

  function inverseTranspose(m) {
    const a = m.slice(0,3), b = m.slice(4,7), c = m.slice(8,11);
    const bc = cross(b,c), det = dot(a,bc);
    check(det !== 0 && Number.isFinite(det), "Singular mesh transform");
    return bc.concat(cross(c,a), cross(a,b)).map(v => v / det);
  }

  function worldBox(box, m) {
    const result = emptyBox();
    for (let i = 0; i < 8; i++) {
      const x = box[i&1][0], y = box[(i>>1)&1][1], z = box[(i>>2)&1][2];
      expand(result, [0,1,2].map(j => m[j]*x + m[j+4]*y + m[j+8]*z + m[j+12]));
    }
    check(result.every(p => p.every(Number.isFinite)), "Nonfinite world bounds");
    return result;
  }

  function readGLB(input) {
    check(input instanceof ArrayBuffer || ArrayBuffer.isView(input), "Expected GLB bytes");
    const bytes = ArrayBuffer.isView(input)
      ? new Uint8Array(input.buffer, input.byteOffset, input.byteLength) : new Uint8Array(input);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const u32 = i => view.getUint32(i, true);
    check(bytes.length >= 28 && u32(0) === 0x46546c67 && u32(4) === 2 &&
      u32(8) === bytes.length && u32(16) === 0x4e4f534a, "Invalid GLB 2.0 header");
    const end = 20 + u32(12), start = end + 8;
    check(end % 4 === 0 && start <= bytes.length && end <= 16*1024*1024 &&
      u32(end+4) === 0x004e4942 && u32(end) % 4 === 0 && start + u32(end) === bytes.length,
    "Expected GLB JSON and BIN chunks");
    const doc = JSON.parse(new TextDecoder("utf-8", {fatal:true}).decode(bytes.subarray(20, end)));
    const size = doc.buffers?.[0]?.byteLength;
    check(doc.asset?.version === "2.0" && doc.buffers?.length === 1 &&
      !("uri" in doc.buffers[0]) && natural(size) && size <= u32(end) && u32(end)-size < 4,
    "Expected one embedded glTF 2.0 buffer");
    check(!doc.animations?.length && !doc.skins?.length && doc.scenes?.length === 1 &&
      (doc.scene ?? 0) === 0 && Array.isArray(doc.nodes), "Expected one static PCF scene");

    // Packed attributes alias the input. Only interleaved or unaligned views
    // need decoding. Cache by accessor to avoid duplicating shared buffers.
    const arrays = new Map();
    function read(index, format = "VEC3", expectedCount) {
      const acc = at(doc.accessors, index, "accessor");
      const bv = at(doc.bufferViews, acc.bufferView, "buffer view");
      const type = acc.componentType, n = acc.count, indices = format === "SCALAR";
      check(!acc.sparse && !acc.normalized && natural(n) && n > 0 && acc.type === format &&
        (indices ? [5121,5123,5125].includes(type) : type === 5126), "Unsupported triangle accessor");
      if (format === "VEC2") {
        check(!("sparse" in acc) && (acc.normalized === undefined || acc.normalized === false) &&
          n === expectedCount, "Invalid UV0 accessor or count");
      }
      if (arrays.has(index)) return arrays.get(index);
      const Type = {5121:Uint8Array, 5123:Uint16Array, 5125:Uint32Array, 5126:Float32Array}[type];
      const width = indices ? 1 : format === "VEC2" ? 2 : 3;
      const step = Type.BYTES_PER_ELEMENT, packed = width*step;
      const off = acc.byteOffset ?? 0, base = bv.byteOffset ?? 0, stride = bv.byteStride ?? packed;
      check(bv.buffer === 0 && natural(base) && natural(off) && natural(bv.byteLength) &&
        natural(stride) && stride >= packed && stride <= 252 && !(stride % step) &&
        !(base % step) && !(off % step) && (!indices || stride === packed) &&
        base + bv.byteLength <= size && off + (n-1)*stride + packed <= bv.byteLength &&
        !bv.extensions?.EXT_meshopt_compression, "Invalid or compressed buffer view");
      const pos = start + base + off;
      if (format === "VEC2") {
        // UV0 travels with the source GLB. Check it once without making an
        // interleaved copy or sending extra attributes to the GPU.
        for (let i = 0, p = pos; i < n; i++, p += stride) {
          if (!Number.isFinite(view.getFloat32(p, true)) ||
              !Number.isFinite(view.getFloat32(p+4, true))) throw new Error("Non-finite UV0");
        }
        arrays.set(index, null);
        return null;
      }
      let data;
      if (stride === packed && (bytes.byteOffset + pos) % step === 0) {
        data = new Type(bytes.buffer, bytes.byteOffset + pos, n*width);
      } else {
        data = new Type(n*width);
        const get = {5121:"getUint8", 5123:"getUint16", 5125:"getUint32", 5126:"getFloat32"}[type];
        for (let i = 0; i < n; i++) {
          for (let j = 0; j < width; j++) data[i*width+j] = view[get](pos+i*stride+j*step, true);
        }
      }
      if (!indices) {
        for (let i = 0; i < data.length; i++) {
          if (!Number.isFinite(data[i])) throw new Error("Invalid vertex coordinates");
        }
      }
      arrays.set(index, data);
      return data;
    }

    function material(index) {
      const mat = index === undefined ? {} : at(doc.materials, index, "material");
      const pbr = mat.pbrMetallicRoughness ?? {};
      const rgba = vector(pbr.baseColorFactor ?? [1,1,1,1], 4);
      const strength = mat.extensions?.KHR_materials_emissive_strength?.emissiveStrength ?? 1;
      const emission = vector(mat.emissiveFactor ?? [0,0,0], 3);
      const surface = vector([pbr.metallicFactor ?? 1, pbr.roughnessFactor ?? 1], 2);
      check(Number.isFinite(strength) && strength >= 0 &&
        [...rgba,...emission,...surface].every(v => v >= 0 && v <= 1), "Invalid material factors");
      return {name:field(mat.name) || "Default", color:rgba.slice(0,3), surface,
        emission:emission.map(v => v * strength)};
    }

    const meshes = new Map();
    function mesh(index) {
      if (meshes.has(index)) return meshes.get(index);
      const {primitives} = at(doc.meshes, index, "mesh");
      check(Array.isArray(primitives) && primitives.length, "Empty mesh");
      const box = emptyBox(), names = new Set();
      let triangles = 0;
      const parts = primitives.map(p => {
        check((p.mode ?? 4) === 4 && !p.targets && !p.extensions?.KHR_draco_mesh_compression,
          "Expected uncompressed static triangles");
        const position = read(p.attributes?.POSITION);
        const normal = p.attributes.NORMAL === undefined ? null : read(p.attributes.NORMAL);
        if (p.attributes.TEXCOORD_0 !== undefined) {
          read(p.attributes.TEXCOORD_0, "VEC2", position.length/3);
        }
        const indices = p.indices === undefined ? null : read(p.indices, "SCALAR");
        const count = indices ? indices.length : position.length/3;
        check(!normal || normal.length === position.length, "Invalid normal count");
        check(count % 3 === 0, "Invalid triangle count");
        if (indices) {
          const limit = position.length/3;
          for (let i = 0; i < count; i++) {
            if (indices[i] >= limit) throw new Error("Invalid vertex index");
          }
        }
        for (let i = 0; i < position.length; i++) {
          const axis = i % 3, x = position[i];
          box[0][axis] = Math.min(box[0][axis], x);
          box[1][axis] = Math.max(box[1][axis], x);
        }
        const mat = material(p.material);
        names.add(mat.name);
        triangles += count/3;
        return {position, normal, indices, count, mat};
      });
      const result = {box, parts, triangles, materials:Array.from(names)};
      meshes.set(index, result);
      return result;
    }

    const objects = [], tree = new Map(), seen = new Set();
    const roots = doc.scenes[0].nodes;
    check(Array.isArray(roots), "Missing scene roots");
    const queue = roots.map(index => ({index, parent:null, world:null}));
    for (const item of queue) {
      const {index, parent, world} = item;
      const node = at(doc.nodes, index, "node");
      const id = field(node.extras?.pcf_id);
      check(id.trim() && !tree.has(id) && !seen.has(index), "Missing or duplicate PCF ID or parent cycle");
      check(!node.extensions?.EXT_mesh_gpu_instancing && !("weights" in node || "skin" in node),
        "PCF expects separate nodes for copies of a shared static mesh");
      tree.set(id, {id, parent, children:[], mesh:"mesh" in node, count:Number("mesh" in node)});
      if (parent !== null) tree.get(parent).children.push(id);
      seen.add(index);
      const transform = world ? multiply(world, local(node)) : local(node);
      if ("mesh" in node) {
        const data = mesh(node.mesh), extra = node.extras;
        const row = {id, parent, role:field(extra.pcf_role), evidence:field(extra.pcf_evidence),
          source:field(extra.pcf_source), materials:data.materials.slice(),
          bounds:worldBox(data.box, transform), triangles:data.triangles};
        objects.push({row, mesh:data, transform, normal:inverseTranspose(transform)});
      }
      const children = node.children ?? [];
      check(Array.isArray(children), "Invalid node children");
      for (const child of children) queue.push({index:child, parent:id, world:transform});
    }
    check(seen.size === doc.nodes.length && objects.length, "Disconnected hierarchy or empty assembly");
    // Breadth-first order puts every attachment after its parent. Walking
    // backwards counts each instance once without storing every ancestry path.
    for (const {parent,count} of [...tree.values()].reverse()) {
      if (parent !== null) tree.get(parent).count += count;
    }
    return {objects,tree};
  }

  // The eye stays at +Z in view space. An orthographic view keeps the scale
  // identical across the assembly. The depth pass supplies contact shading.
  const vertex = `#version 300 es
    layout(location=0) in vec3 aPosition;
    layout(location=1) in vec3 aNormal;
    uniform mat4 uModel;
    uniform mat3 uNormal, uAxes;
    uniform vec3 uCenter, uScale;
    uniform vec2 uPan;
    uniform vec4 uSection;
    out vec3 normalView, pointView;
    out float sectionDistance;
    void main() {
      normalView = uAxes * uNormal * aNormal;
      vec3 world = (uModel * vec4(aPosition, 1.)).xyz;
      sectionDistance = dot(uSection.xyz, world) + uSection.w;
      pointView = uAxes * (world - uCenter);
      gl_Position = vec4(pointView * uScale + vec3(uPan, 0.), 1.);
    }`;

  const depth = `#version 300 es
    precision highp float;
    in float sectionDistance;
    void main() {
      if (sectionDistance < 0.) discard;
    }`;

  const fragment = `#version 300 es
    precision highp float;
    precision highp sampler2D;
    in vec3 normalView, pointView;
    in float sectionDistance;
    uniform vec3 uBase, uSurface, uEmission;
    uniform vec3 uOcclusion;
    uniform bool uMaterial;
    uniform sampler2D uDepth;
    out vec4 color;

    // Reconstruct neighbours in view-aligned pixel units. Anything far
    // behind the surface, outside the viewport or in clear air contributes zero.
    float accessibility(vec3 n) {
      ivec2 size = textureSize(uDepth, 0);
      ivec2 origin = ivec2(gl_FragCoord.xy);
      float occluded = 0.;
      vec2 dir = vec2(.866, .5);
      for (int i = 0; i < 12; i++) {
        float r = 1.25 + uOcclusion.y * (float(i) + .35) / 12.;
        ivec2 offset = ivec2(round(dir * r));
        ivec2 p = origin + offset;
        if (all(greaterThanEqual(p, ivec2(0))) && all(lessThan(p, size))) {
          float z = texelFetch(uDepth, p, 0).r;
          vec3 delta = vec3(vec2(offset), (gl_FragCoord.z - z) * uOcclusion.x);
          float dist = max(1., length(delta));
          float horizon = max(0., dot(delta, n) / dist - .08);
          occluded += horizon * (1. - smoothstep(.4, 2.3, dist / uOcclusion.y));
        }
        dir = mat2(-.73737,.67549,-.67549,-.73737) * dir;
      }
      return max(.45, 1. - .142 * occluded);
    }

    // A soft studio reflection, with two vertical strips and a broad skylight.
    // Higher roughness widens and attenuates the reflected luminaires.
    vec3 studio(vec3 r, float rough) {
      float blur = rough * rough;
      vec3 env = mix(vec3(.13,.15,.19), vec3(.53,.65,.82), .5 + .5*r.y);
      env *= .6 + .4*smoothstep(-.25, .22, abs(r.y));
      float window = pow(max(dot(r, normalize(vec3(-.56,.81,.27))), 0.), 11./(1.+4.*blur));
      float cool = pow(max(dot(r, normalize(vec3(.87,.24,-.43))), 0.), 48./(1.+8.*blur));
      float strip = 1. - smoothstep(.04, .18+.48*blur, abs(r.x+.79));
      float warm = strip * smoothstep(-.27,.58,r.z) * (1.-smoothstep(.39,.81,abs(r.y)));
      return env + (vec3(3.7,3.75,3.8)*window + vec3(3.7,5.7,8.)*cool
        + vec3(2.9,2.15,1.56)*warm) / (1. + 3.2*blur);
    }

    // Long reflected softboxes, dark flags and a narrow return light. The
    // finite distance to the cards produces gradients even on a flat plate.
    // Glossy metals resolve thinner bands. Coatings retain broader highlights.
    vec3 metalStudio(vec3 reflected, float rough, float metal) {
      vec3 r = normalize(reflected + .58 * clamp(pointView*uOcclusion.z, -.7, .7));
      float softness = .017 + rough*rough*(1.05-.53*metal);
      float gloss = (1.-rough)*(.24+.76*metal);
      vec3 env = mix(vec3(.054,.062,.078), vec3(.33,.44,.62), smoothstep(-.53,.89,r.y));
      env *= .24 + .76*smoothstep(.034,.17+softness,abs(r.y+.16));
      float ceiling = 1.-smoothstep(.08,.11+softness,abs(r.y-.74-.12*r.x));
      ceiling *= smoothstep(-.49,.24,r.z)*(.54+.46*smoothstep(-.61,.52,-r.x));
      float strip = 1.-smoothstep(.025,.037+softness,abs(r.x-.17*r.y+.56));
      strip *= smoothstep(-.44,.24,r.z)*(1.-smoothstep(.53,.93,abs(r.y)));
      float returnLight = 1.-smoothstep(.038,.051+softness,abs(r.z+.54-.08*r.y));
      returnLight *= smoothstep(-.63,.27,r.x);
      float rail = 1.-smoothstep(.018,.025+softness,abs(r.y+.68+.12*r.x));
      rail *= smoothstep(-.52,.43,r.z);
      return env + .65*(.14+2.48*gloss) * (
        vec3(2.19,2.46,2.90)*ceiling + vec3(2.92,2.40,1.94)*strip
        + vec3(2.94,3.88,5.40)*returnLight + vec3(1.84,1.65,1.50)*rail);
    }

    void main() {
      // Evaluate derivatives before discarding neighbouring fragments. Tint
      // only a narrow strip of surviving surface, never fill the opening.
      vec3 flatNormal = cross(dFdx(pointView), dFdy(pointView));
      float stepSize = length(vec2(dFdx(sectionDistance), dFdy(sectionDistance)));
      if (sectionDistance < 0.) discard;
      float cut = stepSize > 0. ? 1.-smoothstep(0., .92*stepSize, sectionDistance) : 0.;
      vec3 n = normalize(dot(normalView, normalView) > 1e-18 ? normalView : flatNormal);
      if (n.z < 0.) n = -n;
      float metal = uSurface.x;
      float rough = clamp(uSurface.y, .07, 1.);
      vec3 eye = vec3(0.,0.,1.);
      float grazing = pow(clamp(1.-n.z, 0., 1.), 4.);
      vec3 f0 = mix(vec3(.04), uBase, metal);
      vec3 fresnel = mix(f0, max(f0, vec3(1.-.6*rough)), grazing);
      float key = max(dot(n, normalize(vec3(-.62,.86,.7))), 0.);
      float soft = max(dot(n, normalize(vec3(.69,.23,.36))), 0.);
      float edge = max(dot(n, normalize(vec3(.65,.58,-.43))), 0.);
      vec3 light = vec3(.22,.26,.34) + vec3(1.57,1.49,1.32)*key
                   + vec3(.41,.52,.73)*soft + vec3(.62,.89,1.24)*edge;
      vec3 diffuse = uBase * (1.-.81*metal) * light;
      bool original = uMaterial && uSurface.z < .5;
      vec3 reflected = reflect(-eye,n);
      vec3 specular;
      if (original) {
        float coating = 4.*metal*(1.-metal)*(1.-rough);
        specular = (fresnel + .026*coating) * metalStudio(reflected, rough, metal);
        diffuse *= (1.-.21*metal);
      } else {
        specular = fresnel * studio(reflected, rough);
      }
      vec3 rim = grazing * vec3(.125,.176,.243) * (.55+.45*n.y);
      vec3 radiance = (diffuse + specular + rim) * accessibility(n);
      if (original) {
        vec3 x = .86 * radiance;
        vec3 contrast = .85*x*(x+.015)/(.245*x+.066);
        radiance = mix(radiance, contrast, .68+.26*metal);
        // Compress only strong reflections on polished conductors. A common
        // channel scale keeps their hue and leaves shadows and emission alone.
        float peak = max(radiance.r, max(radiance.g, radiance.b));
        float highlight = max(peak-.7, 0.);
        float polished = smoothstep(.58,.86,metal)*(1.-smoothstep(.38,.66,rough));
        float shoulder = .14*highlight*highlight/(1.+.14*highlight);
        radiance *= 1. - polished*shoulder/max(.7,peak);
      }
      radiance += uEmission;
      radiance += uSurface.z * vec3(.44,.145,.026) * (.55 + 2.7*grazing);
      // Soft shoulder in scene-linear light, then encode for a browser canvas.
      vec3 display = radiance / (radiance + vec3(.85));
      vec3 encoded = pow(max(display, vec3(0.)), vec3(1./2.2));
      color = vec4(mix(encoded, vec3(1.,.72,.32), .82*cut), 1.);
    }`;

  function linear(rgb) {
    return [16,8,0].map(bit => Math.pow(((rgb >> bit) & 255) / 255, 2.2));
  }

  const finishes = new Map(Object.entries({
    film:0x58c8e8, production:0x8d9deb, product:0x4ec2aa, inferred:0xe7a464,
    example:0x80aeca, design:0xb992d6,
  }).map(([key, rgb]) => [key, linear(rgb)]));
  const amber = linear(0xffb365), unknown = linear(0x8999a6), clay = linear(0xadb8c0);
  const black = [0,0,0];

  function program(gl, source, uniforms) {
    const handle = gl.createProgram();
    try {
      for (const [kind, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, source]]) {
        const shader = gl.createShader(kind);
        try {
          gl.shaderSource(shader, code);
          gl.compileShader(shader);
          check(gl.getShaderParameter(shader, gl.COMPILE_STATUS), gl.getShaderInfoLog(shader));
          gl.attachShader(handle, shader);
        } finally {
          gl.deleteShader(shader);
        }
      }
      gl.linkProgram(handle);
      check(gl.getProgramParameter(handle, gl.LINK_STATUS), gl.getProgramInfoLog(handle));
      const result = {handle};
      for (const key of ["Model","Axes","Center","Scale","Pan","Section",...uniforms]) {
        result[key] = gl.getUniformLocation(handle, "u" + key);
      }
      return result;
    } catch (error) {
      gl.deleteProgram(handle);
      throw error;
    }
  }

  function renderer(canvas) {
    const gl = canvas?.getContext?.("webgl2", {alpha:true, depth:true, antialias:true});
    if (!gl) return null;
    const primitives = new Map(), buffers = new Set();
    let lighting, prepass, target, texture, width = 0, height = 0;
    let depthView = "", depthObjects = [];

    function release() {
      gl.bindVertexArray(null);
      for (const {vao} of primitives.values()) gl.deleteVertexArray(vao);
      for (const handle of buffers.values()) gl.deleteBuffer(handle);
      primitives.clear();
      buffers.clear();
      depthView = "";
      depthObjects = [];
    }

    function dispose() {
      release();
      gl.useProgram(null);
      if (lighting) gl.deleteProgram(lighting.handle);
      if (prepass) gl.deleteProgram(prepass.handle);
      if (target) gl.deleteFramebuffer(target);
      if (texture) gl.deleteTexture(texture);
    }

    try {
      prepass = program(gl, depth, []);
      lighting = program(gl, fragment, ["Normal","Base","Surface","Emission","Occlusion","Depth","Material"]);
      texture = gl.createTexture();
      target = gl.createFramebuffer();
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
      gl.bindFramebuffer(gl.FRAMEBUFFER, target);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, texture, 0);
      gl.drawBuffers([gl.NONE]);
      gl.readBuffer(gl.NONE);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.enable(gl.DEPTH_TEST);
      gl.disable(gl.CULL_FACE);
      gl.clearColor(0,0,0,0);
    } catch (error) {
      dispose();
      throw error;
    }

    // Stream many small attributes into a few GPU buffers. The CPU staging
    // allocation is capped even when loading an entire assembly.
    function pack(arrays, type, locations) {
      if (!arrays.size) return;
      let total = 0;
      for (const data of arrays) total += 4*Math.ceil(data.byteLength/4);
      const page = new Uint8Array(Math.min(total, 2*1024*1024));
      let handle, used = 0;
      function flush() {
        if (used) gl.bufferData(type, page.subarray(0, used), gl.STATIC_DRAW);
        used = 0;
      }
      for (const data of arrays) {
        if (used + data.byteLength > page.length) flush();
        if (!used) {
          handle = gl.createBuffer();
          buffers.add(handle);
          gl.bindBuffer(type, handle);
        }
        locations.set(data, {handle, offset:used});
        if (data.byteLength > page.length) {
          gl.bufferData(type, data, gl.STATIC_DRAW);
        } else {
          page.set(new Uint8Array(data.buffer, data.byteOffset, data.byteLength), used);
          used += 4*Math.ceil(data.byteLength/4);
        }
      }
      flush();
      gl.bindBuffer(type, null);
    }

    function upload(scene) {
      const parts = new Set(), vertices = new Set(), elements = new Set(), locations = new Map();
      for (const {mesh} of scene) {
        for (const part of mesh.parts) {
          parts.add(part);
          vertices.add(part.position);
          if (part.normal) vertices.add(part.normal);
          if (part.indices) elements.add(part.indices);
        }
      }
      pack(vertices, gl.ARRAY_BUFFER, locations);
      pack(elements, gl.ELEMENT_ARRAY_BUFFER, locations);
      for (const part of parts) {
        const vao = gl.createVertexArray();
        const type = part.indices && ({1:gl.UNSIGNED_BYTE, 2:gl.UNSIGNED_SHORT, 4:gl.UNSIGNED_INT}
          [part.indices.BYTES_PER_ELEMENT]);
        const index = locations.get(part.indices);
        primitives.set(part, {vao, type, offset:index?.offset});
        gl.bindVertexArray(vao);
        [part.position, part.normal].forEach((data, slot) => {
          if (!data) return;
          const {handle, offset} = locations.get(data);
          gl.bindBuffer(gl.ARRAY_BUFFER, handle);
          gl.enableVertexAttribArray(slot);
          gl.vertexAttribPointer(slot, 3, gl.FLOAT, false, 0, offset);
        });
        if (index) gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, index.handle);
      }
      gl.bindVertexArray(null);
    }

    function bind(part) {
      const command = primitives.get(part);
      gl.bindVertexArray(command.vao);
      if (command.type) gl.drawElements(gl.TRIANGLES, part.count, command.type, command.offset);
      else gl.drawArrays(gl.TRIANGLES, 0, part.count);
    }

    function draw(view, visible, state, scene) {
      if (!primitives.size && scene.length) upload(scene);
      gl.bindTexture(gl.TEXTURE_2D, texture);
      if (width !== canvas.width || height !== canvas.height) {
        width = canvas.width;
        height = canvas.height;
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.DEPTH_COMPONENT24, width, height, 0,
          gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, null);
        gl.bindFramebuffer(gl.FRAMEBUFFER, target);
        check(gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE,
          "WebGL depth target unavailable");
      }
      gl.viewport(0, 0, width, height);
      const plane = [0,0,0,1];
      if (state.section) {
        const {axis, level, side} = state.section;
        plane[axis] = side;
        plane[3] = -side * level;
      }
      // Selection and material changes leave the installed depth field intact.
      const key = [width, height, ...view.axes, ...view.center, ...view.scale,
        ...view.pan, ...plane].join();
      // A finite JS level can be beyond every representable GPU position.
      // Use a constant sign there so the shader never differentiates infinities.
      const clip = Number.isFinite(Math.fround(plane[3])) ? plane : [0,0,0,Math.sign(plane[3])];
      const cached = key === depthView && visible.length === depthObjects.length &&
        visible.every((item, i) => item === depthObjects[i]);
      for (const p of cached ? [lighting] : [prepass, lighting]) {
        const lit = p === lighting;
        gl.bindFramebuffer(gl.FRAMEBUFFER, lit ? null : target);
        gl.bindTexture(gl.TEXTURE_2D, lit ? texture : null);
        gl.clear(gl.DEPTH_BUFFER_BIT | (lit ? gl.COLOR_BUFFER_BIT : 0));
        gl.useProgram(p.handle);
        gl.uniformMatrix3fv(p.Axes, false, view.axes);
        gl.uniform3fv(p.Center, view.center);
        gl.uniform3fv(p.Scale, view.scale);
        gl.uniform2fv(p.Pan, view.pan);
        gl.uniform4fv(p.Section, clip);
        if (lit) {
          gl.uniform1i(p.Depth, 0);
          gl.uniform1i(p.Material, Number(state.finish === "material"));
          gl.uniform3f(p.Occlusion, -width*view.scale[0]/view.scale[2],
            Math.max(5, Math.min(width, height)*.022), view.studioScale);
        }
        for (const {row, mesh, transform, normal} of visible) {
          gl.uniformMatrix4fv(p.Model, false, transform);
          const marked = state.mark && row.id === state.selected;
          if (lit) gl.uniformMatrix3fv(p.Normal, false, normal);
          for (const part of mesh.parts) {
            if (lit) {
              const {color, surface, emission} = part.mat;
              const paint = marked ? amber : state.finish === "clay" ? clay :
                state.finish === "evidence" ? finishes.get(row.evidence) || unknown : null;
              gl.uniform3fv(p.Base, paint || color);
              gl.uniform3fv(p.Emission, paint ? black : emission);
              if (paint) gl.uniform3f(p.Surface, marked ? .38 : .12, marked ? .29 : .6, +marked);
              else gl.uniform3f(p.Surface, surface[0], surface[1], 0);
            }
            bind(part);
          }
        }
      }
      gl.bindVertexArray(null);
      depthView = key;
      depthObjects = visible;
    }
    return {draw, dispose, release, maxSize:gl.getParameter(gl.MAX_TEXTURE_SIZE)};
  }

  function overlaps(box, origin, ray, near, far) {
    for (let i = 0; i < 3; i++) {
      const a = box[0][i] - origin[i], b = box[1][i] - origin[i];
      if (ray[i] === 0) {
        if (a > 0 || b < 0) return false;
      } else {
        near = Math.max(near, (ray[i] > 0 ? a : b) / ray[i]);
        far = Math.min(far, (ray[i] > 0 ? b : a) / ray[i]);
        if (near > far) return false;
      }
    }
    return true;
  }

  function inverseVector(normal, p) {
    // Transposing the normal matrix gives the inverse of the linear transform.
    return [0,3,6].map(i => normal[i]*p[0] + normal[i+1]*p[1] + normal[i+2]*p[2]);
  }

  function coordinate(v, i, m, axis) {
    return m[axis]*v[i] + m[axis+4]*v[i+1] + m[axis+8]*v[i+2] + m[axis+12];
  }

  // Test both sides. Keep the unnormalised local ray so distances are comparable
  // across copies with different scales. Avoid a GPU readback on every click.
  function nearest(mesh, origin, ray, best, plane, transform) {
    const [x,y,z] = origin, [dx,dy,dz] = ray;
    for (const {position:v, indices:f, count} of mesh.parts) {
      for (let j = 0; j < count; j += 3) {
        const a = 3*(f ? f[j] : j), b = 3*(f ? f[j+1] : j+1), c = 3*(f ? f[j+2] : j+2);
        const ex = v[b]-v[a], ey = v[b+1]-v[a+1], ez = v[b+2]-v[a+2];
        const fx = v[c]-v[a], fy = v[c+1]-v[a+1], fz = v[c+2]-v[a+2];
        const px = dy*fz-dz*fy, py = dz*fx-dx*fz, pz = dx*fy-dy*fx;
        const det = ex*px + ey*py + ez*pz;
        if (det === 0) continue;
        const sx = x-v[a], sy = y-v[a+1], sz = z-v[a+2];
        const u = (sx*px + sy*py + sz*pz) / det;
        if (u < -1e-9 || u > 1+1e-9) continue;
        const qx = sy*ez - sz*ey, qy = sz*ex - sx*ez, qz = sx*ey - sy*ex;
        const w = (dx*qx + dy*qy + dz*qz) / det;
        if (w < -1e-9 || u+w > 1+1e-9) continue;
        const t = (fx*qx + fy*qy + fz*qz) / det;
        if (!(t >= 0 && t < best)) continue;
        if (plane) {
          // Interpolate signed distances as the GPU does. Comparing the local
          // hit time to a world ray limit can lose an exactly coplanar face
          // after non-uniform scaling, even when all vertex distances are zero.
          const {axis, level, side} = plane;
          const ha = coordinate(v,a,transform,axis) - level;
          const hb = coordinate(v,b,transform,axis) - level;
          const hc = coordinate(v,c,transform,axis) - level;
          if (side * (ha + u*(hb-ha) + w*(hc-ha)) < 0) continue;
        }
        best = t;
      }
    }
    return best;
  }

  const angles = new Map(Object.entries({
    front:[0,0], back:[Math.PI,0], left:[Math.PI/2,0], right:[-Math.PI/2,0],
    top:[0,Math.PI/2], quarter:[.59,.34],
  }));

  function camera(yaw, pitch) {
    const clean = value => Math.abs(value) < 1e-14 ? 0 : value;
    const right = [Math.cos(yaw),0,-Math.sin(yaw)].map(clean);
    const eye = [Math.sin(yaw)*Math.cos(pitch), Math.sin(pitch), Math.cos(yaw)*Math.cos(pitch)].map(clean);
    return [right, cross(eye,right), eye];
  }

  // Project the individual part boxes instead of a single, often much larger
  // assembly box. Refit the depth range after orbiting or revealing other parts.
  function interval(objects, axis) {
    let low = Infinity, high = -Infinity;
    for (const {row:{bounds:b}} of objects) {
      let a = 0, z = 0;
      for (let i = 0; i < 3; i++) {
        const x = b[0][i]*axis[i], y = b[1][i]*axis[i];
        a += Math.min(x,y);
        z += Math.max(x,y);
      }
      low = Math.min(low, a);
      high = Math.max(high, z);
    }
    return objects.length ? [low,high] : [-1,1];
  }

  function section(value) {
    if (value === null) return null;
    check(value && typeof value === "object" && !Array.isArray(value), "Invalid section plane");
    const {axis, level, side} = value;
    check(natural(axis) && axis <= 2 && Number.isFinite(level) && (side === 1 || side === -1),
      "Expected section axis 0, 1 or 2, a finite level and side +1 or -1");
    return Object.freeze({axis, level, side});
  }

  const defaults = () => ({
    selected:null, only:false, hidden:new Set(), finish:"material", mark:true, section:null,
  });

  function create(canvas) {
    let gpu, disposed = false, scene = [], visible = [], state = defaults(), tree = new Map();
    let [yaw,pitch] = angles.get("quarter");
    let axes = camera(yaw,pitch), center = [0,0,0];
    let width = 1, height = 1, spanX = 1, spanY = 1, zoom = 1, px = 0, py = 0;
    const initialWidth = canvas?.width || 1, initialHeight = canvas?.height || 1;

    function active() {
      check(!disposed, "Viewer is disposed");
    }

    // Keep decoded buffers private. A selected part keeps its installed
    // transform even when its branch is hidden or the study plane moves.
    function proofPart(id, view) {
      active();
      check(angles.has(view), "Unknown view direction");
      check(root.PCFProof?.render && root.PCFProof.measure, "Part drawing is unavailable");
      const piece = scene.find(part => part.row.id === id);
      check(piece, "Unknown mesh part");
      return [piece, camera(...angles.get(view))];
    }

    function pixelsPerMetre() {
      return .89 * zoom * Math.min(width/spanX, height/spanY);
    }

    function depthRange() {
      const eye = axes[2], mid = dot(center, eye), [lo,hi] = interval(visible, eye);
      return 1.04 * Math.max(hi-mid, mid-lo, .001);
    }

    function draw() {
      if (!gpu) return;
      const k = 2*pixelsPerMetre();
      try {
        const range = depthRange();
        gpu.draw({
          axes:[0,1,2].flatMap(i => axes.map(v => v[i])), center,
          scale:[k/width, k/height, -1/range], pan:[2*px/width, -2*py/height],
          studioScale:1/Math.max(spanX, spanY, 2*range),
        }, visible, state, scene);
      } catch (error) {
        gpu.dispose();
        gpu = null;
        console.warn("PCF inspection view unavailable:", error.message);
      }
    }

    function resize() {
      active();
      const rect = canvas?.getBoundingClientRect?.();
      width = rect?.width || canvas?.clientWidth || initialWidth;
      height = rect?.height || canvas?.clientHeight || initialHeight;
      if (canvas) {
        const limit = Math.min(4096, gpu?.maxSize || 4096);
        const dpr = Math.min(root.devicePixelRatio || 1, limit/Math.max(width,height),
          Math.sqrt(6*1024*1024/(width*height)));
        const w = Math.max(1,Math.round(width*dpr)), h = Math.max(1,Math.round(height*dpr));
        if (canvas.width !== w) canvas.width = w;
        if (canvas.height !== h) canvas.height = h;
      }
      draw();
    }

    function fit() {
      active();
      const ranges = axes.map(axis => interval(visible, axis));
      center = [0,1,2].map(i => axes.reduce((sum, e, j) => sum + e[i]*(ranges[j][0]+ranges[j][1])/2, 0));
      spanX = Math.max(1e-8, ranges[0][1]-ranges[0][0]);
      spanY = Math.max(1e-8, ranges[1][1]-ranges[1][0]);
      zoom = 1;
      px = py = 0;
      draw();
    }

    function direction(name) {
      active();
      check(angles.has(name), "Unknown view direction");
      [yaw,pitch] = angles.get(name);
      axes = camera(yaw,pitch);
      fit();
    }

    function pick(x, y) {
      active();
      if (!(x >= 0 && y >= 0 && x < width && y < height) || !visible.length) return null;
      const [right,up,eye] = axes;
      const sx = (x-width/2-px)/pixelsPerMetre(), sy = (height/2+py-y)/pixelsPerMetre();
      let best = depthRange(), selected = null;
      const start = center.map((c, i) => c + sx*right[i] + sy*up[i] + best*eye[i]);
      const ray = eye.map(v => -v);
      best *= 2;
      // Restrict the world ray before transforming it into each local frame.
      // Both ends of the cut interval are inclusive. Rejecting only the first
      // triangle hit could miss exposed geometry in the same mesh.
      let near = 0, far = best, plane = state.section;
      if (plane) {
        const {axis, level, side} = plane;
        if (ray[axis] === 0) {
          if (side * (start[axis] - level) < 0) return null;
          plane = null; // The whole ray lies in the retained half space.
        } else {
          const t = (level - start[axis]) / ray[axis];
          if (side * ray[axis] > 0) near = Math.max(near, t);
          else far = Math.min(far, t);
          if (near > far) return null;
        }
      }
      for (const {row, transform, normal, mesh} of visible) {
        if (!overlaps(row.bounds, start, ray, near, Math.min(best, far))) continue;
        const origin = inverseVector(normal, sub(start, transform.slice(12,15)));
        const t = nearest(mesh, origin, inverseVector(normal, ray), best, plane, transform);
        if (t < best) {
          best = t;
          selected = row.id;
        }
      }
      return selected;
    }

    function lost(event) {
      event.preventDefault();
      gpu = null;
    }

    function connect() {
      if (disposed) return;
      try {
        gpu = renderer(canvas);
      } catch (error) {
        gpu = null;
        console.warn("PCF inspection view unavailable:", error.message);
      }
      resize();
    }
    canvas?.addEventListener?.("webglcontextlost", lost);
    canvas?.addEventListener?.("webglcontextrestored", connect);
    connect();

    return {
      get available() { return Boolean(gpu); },
      load(bytes) {
        active();
        const next = readGLB(bytes);
        gpu?.release();
        scene = visible = next.objects;
        tree = next.tree;
        state = defaults();
        direction("quarter");
        return scene.map(({row}) => row);
      },
      // Use the GLB hierarchy, including empty mounts and mesh parents.
      // A part's ID prefix and its external installation parent can both
      // differ from the branch it occupies in the open file.
      branches(id) {
        active();
        check(tree.has(id), "Unknown node");
        const choices = [];
        for (let node = tree.get(id); node; node = tree.get(node.parent)) {
          if (node.children.length && node.count) choices.push({id:node.id, count:node.count});
        }
        return choices;
      },
      members(id) {
        active();
        check(tree.has(id), "Unknown node");
        const queue = [id], result = [];
        for (const key of queue) {
          const node = tree.get(key);
          if (node.mesh) result.push(key);
          for (const child of node.children) queue.push(child);
        }
        return result;
      },
      show(options = {}) {
        active();
        const next = {...state, ...options};
        check(["material","clay","evidence"].includes(next.finish), "Unknown surface finish");
        next.section = section(next.section);
        next.hidden = new Set(next.hidden);
        state = next;
        visible = scene.filter(({row:{id}}) => !state.hidden.has(id) &&
          (!state.only || id === state.selected));
        draw();
      },
      sectionData() {
        active();
        if (!state.section) return null;
        check(typeof root.PCFSection?.trace === "function", "Section tracing is unavailable");
        return root.PCFSection.trace(visible, state.section);
      },
      span(id, view) {
        const [part, basis] = proofPart(id, view);
        return root.PCFProof.measure(part, basis);
      },
      proof(id, view, width, height, ppm = null) {
        const [part, basis] = proofPart(id, view);
        return root.PCFProof.render(part, basis, width, height, ppm);
      },
      direction, fit, pick, resize,
      orbit(dx, dy) {
        active();
        vector([dx,dy], 2);
        const step = Math.PI/Math.max(120, Math.min(width,height));
        yaw -= dx * step;
        pitch = Math.max(-Math.PI/2, Math.min(Math.PI/2, pitch + dy*step));
        axes = camera(yaw,pitch);
        draw();
      },
      pan(dx, dy) {
        active();
        vector([dx,dy], 2);
        px += dx;
        py += dy;
        draw();
      },
      zoom(factor) {
        active();
        check(Number.isFinite(factor) && factor > 0, "Expected a positive zoom factor");
        const level = Math.max(.025, Math.min(128, zoom*factor));
        px *= level/zoom;
        py *= level/zoom;
        zoom = level;
        draw();
      },
      dispose() {
        if (disposed) return;
        disposed = true;
        canvas?.removeEventListener?.("webglcontextlost", lost);
        canvas?.removeEventListener?.("webglcontextrestored", connect);
        gpu?.dispose();
        gpu = null;
        scene = visible = [];
        tree.clear();
        state = defaults();
      },
    };
  }

  root.PCFRenderer = Object.freeze({create});
  if (typeof module === "object" && module.exports) module.exports = root.PCFRenderer;
})(globalThis);
