// SPDX-License-Identifier: MIT
/* Orthographic, two-sided CPU preview of a single UV-mapped mesh.
 * Call prepare once per mesh and transform. Treat the source arrays as
 * immutable. Each draw produces a new still with matching pixel-centre IDs
 * and glTF UV coordinates. No canvas, DOM, GPU or external data required.
 */
(function (root) {
  "use strict";

  function check(ok, message) {
    if (!ok) throw new Error(message);
  }
  function typed(a, type) {
    return ArrayBuffer.isView(a) && Object.prototype.toString.call(a) === "[object " + type + "]";
  }
  const clamp = x => Math.min(1, Math.max(0, x));
  const dot = (a, b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
  const cross = (a, b) => [
    a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0],
  ];
  const linear = Float64Array.from({length:256}, (_, i) => {
    const x = i/255;
    return x <= .04045 ? x/12.92 : ((x+.055)/1.055)**2.4;
  });
  const srgb = Uint8ClampedArray.from({length:4097}, (_, i) => {
    const x = i/4096;
    return 255*(x <= .0031308 ? x*12.92 : 1.055*x**(1/2.4)-.055);
  });
  function encode(x) {
    // A soft shoulder preserves colour differences under the brightest panel.
    if (x > .8) x = .8 + .2*(x-.8)/(x-.6);
    return srgb[Math.round(4096*Math.max(0,x))];
  }

  // Hash tables store indices into existing arrays. Verify every collision
  // against the actual values. Normal splits and material changes are not seams.
  function table(size) {
    let length = 8;
    while (length < 1.5*size) length *= 2;
    return new Uint32Array(length);
  }
  function mix(hash, word) {
    return Math.imul(hash ^ (word === 0x80000000 ? 0 : word), 16777619);
  }
  function corners(position, uv) {
    const v = new Uint32Array(position.buffer, position.byteOffset, position.length);
    const t = new Uint32Array(uv.buffer, uv.byteOffset, uv.length);
    const ids = new Uint32Array(v.length/3);
    const cells = table(ids.length), mask = cells.length-1;
    for (let k=0; k<ids.length; k++) {
      const i = 3*k, u = 2*k;
      let hash = mix(mix(mix(2166136261, v[i]), v[i+1]), v[i+2]);
      hash = mix(mix(hash, t[u]), t[u+1]);
      let cell = (hash ^ (hash >>> 16)) & mask;
      while (cells[cell]) {
        const other = cells[cell]-1, j = 3*other, w = 2*other;
        if (position[i] === position[j] && position[i+1] === position[j+1] &&
            position[i+2] === position[j+2] && uv[u] === uv[w] && uv[u+1] === uv[w+1]) break;
        cell = (cell+1) & mask;
      }
      if (!cells[cell]) cells[cell] = k+1;
      ids[k] = cells[cell]-1;
    }
    return ids;
  }
  function islands(mesh) {
    const {index, position, uv} = mesh, ids = corners(position, uv);
    const parent = new Int32Array(index.length/3).fill(-1);
    function find(i) {
      while (parent[i] >= 0) {
        if (parent[parent[i]] >= 0) parent[i] = parent[parent[i]];
        i = parent[i];
      }
      return i;
    }
    const cells = table(index.length), mask = cells.length-1;
    const next = i => i%3 === 2 ? i-2 : i+1;
    for (let i=0; i<index.length; i++) {
      const a = ids[index[i]], b = ids[index[next(i)]];
      if (a === b) continue;
      const hash = mix(mix(2166136261, Math.min(a,b)), Math.max(a,b));
      let cell = (hash ^ (hash >>> 16)) & mask;
      while (cells[cell]) {
        const j = cells[cell]-1, c = ids[index[j]], d = ids[index[next(j)]];
        if ((a === c && b === d) || (a === d && b === c)) {
          let u = find(Math.floor(i/3)), v = find(Math.floor(j/3));
          if (u !== v) {
            if (parent[u] > parent[v]) [u,v] = [v,u];
            parent[u] += parent[v];
            parent[v] = u;
          }
          break;
        }
        cell = (cell+1) & mask;
      }
      if (!cells[cell]) cells[cell] = i+1;
    }
    const chart = new Int32Array(parent.length).fill(-1);
    let charts = 0;
    for (let i=0; i<parent.length; i++) {
      const id = find(i);
      if (chart[id] < 0) chart[id] = charts++;
      chart[i] = chart[id];
    }
    return {chart, charts};
  }

  function prepare(mesh, world) {
    const {position:p, normal:n, uv, index, slot, materials} = mesh || {};
    check(typed(p,"Float32Array") && p.length && p.length%3 === 0 &&
      typed(n,"Float32Array") && n.length === p.length &&
      typed(uv,"Float32Array") && uv.length === p.length/3*2, "Invalid position, normal or UV arrays");
    check(typed(index,"Uint32Array") && index.length && index.length%3 === 0 &&
      typed(slot,"Uint16Array") && slot.length === index.length/3, "Expected a material slot per triangle");
    check(Array.isArray(materials) && materials.length, "Missing materials");
    const colors = materials.map(m => {
      check(typeof m?.name === "string" && typeof m.color === "string" &&
        /^#[0-9a-f]{6}$/i.test(m.color), "Expected a named #rrggbb material");
      const rgb = parseInt(m.color.slice(1),16);
      return [linear[rgb>>>16], linear[(rgb>>>8)&255], linear[rgb&255]];
    });
    for (let i=0; i<slot.length; i++) check(colors[slot[i]], "Invalid material slot");
    for (let i=0; i<index.length; i++) check(index[i] < p.length/3, "Vertex index out of range");
    for (let i=0; i<uv.length; i++) check(uv[i]>=0 && uv[i]<=1, "UV outside the unit square");
    check(world?.length === 16 && Array.from(world).every(Number.isFinite) &&
      world[3] === 0 && world[7] === 0 && world[11] === 0 && world[15] === 1,
      "Expected a finite affine world matrix");
    const m = [0,1,2].map(i => [world[i],world[i+4],world[i+8]]);
    const cofactor = [cross(m[1],m[2]),cross(m[2],m[0]),cross(m[0],m[1])];
    const determinant = dot(m[0],cofactor[0]);
    check(determinant && Number.isFinite(determinant), "Singular world transform");
    const {chart, charts} = islands(mesh);
    const position = new Float64Array(p.length), normal = new Float32Array(n.length);
    // Translation cancels when framing one mesh. Subtract a common point
    // before transforming so distant installations retain small local detail.
    const anchor = 3*index[0], transformed = [0,0,0];
    for (let i=0; i<p.length; i+=3) {
      const x=p[i]-p[anchor], y=p[i+1]-p[anchor+1], z=p[i+2]-p[anchor+2];
      let length = 0;
      for (let k=0; k<3; k++) {
        const b=m[k], c=cofactor[k];
        position[i+k] = b[0]*x+b[1]*y+b[2]*z;
        const component = c[0]*n[i]+c[1]*n[i+1]+c[2]*n[i+2];
        transformed[k] = component;
        length += component*component;
        check(Number.isFinite(position[i+k]) && Number.isFinite(component), "Nonfinite vertex data");
      }
      // Normalise the inverse transpose, retaining its sign under reflections.
      const gain = length ? Math.sign(determinant)/Math.sqrt(length) : 0;
      for (let k=0; k<3; k++) normal[i+k] = transformed[k]*gain;
    }
    return {chart, charts, position, normal, index, uv, slot, colors};
  }

  function camera(object, yaw, pitch, focus) {
    if (focus >= 0) {
      const {index, position:p, normal:n} = object;
      const a=3*index[3*focus], b=3*index[3*focus+1], c=3*index[3*focus+2];
      const edge = j => [p[j]-p[a], p[j+1]-p[a+1], p[j+2]-p[a+2]];
      const face = cross(edge(b),edge(c)), length = Math.hypot(...face);
      if (length > 0) {
        const mean = [0,1,2].map(k => n[a+k]+n[b+k]+n[c+k]);
        const sign = dot(face,mean) < 0 ? -1 : 1;
        const eye = face.map(t => sign*t/length);
        const h = Math.hypot(eye[0],eye[2]);
        const right = h ? [eye[2]/h,0,-eye[0]/h] : [1,0,0];
        return {right, up:cross(eye,right), eye, anchor:a, focus};
      }
    }
    const snap = x => Math.abs(x) < 1e-15 ? 0 : x;
    const s=snap(Math.sin(yaw)), c=snap(Math.cos(yaw)), h=snap(Math.cos(pitch));
    const right = [c,0,-s], eye = [h*s,snap(Math.sin(pitch)),h*c];
    return {right, up:cross(eye,right), eye, anchor:0, focus:-1};
  }

  function project(object, camera, width, height) {
    const {right,up,eye,anchor,focus} = camera;
    const {index,position:p} = object, screen = new Float64Array(p.length);
    let left=Infinity, top=Infinity, rightmost=-Infinity, bottom=-Infinity;
    for (let i=0; i<p.length; i+=3) {
      const x=p[i]-p[anchor], y=p[i+1]-p[anchor+1], z=p[i+2]-p[anchor+2];
      screen[i] = right[0]*x+right[1]*y+right[2]*z;
      screen[i+1] = -(up[0]*x+up[1]*y+up[2]*z);
      screen[i+2] = eye[0]*x+eye[1]*y+eye[2]*z;
    }
    for (let j=0; j<index.length; j++) {
      const i = 3*index[j];
      left = Math.min(left,screen[i]); rightmost = Math.max(rightmost,screen[i]);
      top = Math.min(top,screen[i+1]); bottom = Math.max(bottom,screen[i+1]);
    }
    let x0=(left+rightmost)/2, y0=(top+bottom)/2, ox=width/2, oy=height/2;
    let scale=.89*Math.min(width/(rightmost-left), height/(bottom-top)), near=Infinity;
    if (focus >= 0) {
      // Align the target's centroid to an actual sample, even for a sliver.
      const a=3*index[3*focus], b=3*index[3*focus+1], c=3*index[3*focus+2];
      x0 = (screen[a]+screen[b]+screen[c])/3;
      y0 = (screen[a+1]+screen[b+1]+screen[c+1])/3;
      ox = Math.floor(ox)+.5; oy = Math.floor(oy)+.5;
      const w = Math.max(...[a,b,c].map(i=>Math.abs(screen[i]-x0)));
      const h = Math.max(...[a,b,c].map(i=>Math.abs(screen[i+1]-y0)));
      scale = .84*Math.min((width-ox)/w,(height-oy)/h);
      near = Math.max(screen[a+2],screen[b+2],screen[c+2])+Math.max(w,h)*1e-12;
    }
    if (!Number.isFinite(scale)) scale = 1;
    for (let i=0; i<screen.length; i+=3) {
      screen[i] = ox+(screen[i]-x0)*scale;
      screen[i+1] = oy+(screen[i+1]-y0)*scale;
    }
    return {screen,near};
  }

  function raster(object, frame, focus, result, depth) {
    const {index} = object, {screen:p,near} = frame;
    const {width,height,triangle,uv} = result;
    const eps = 1e-11;
    let rows = 8000000, samples = 64000000;
    for (let t=0; t<index.length/3; t++) {
      const a=3*index[3*t], b=3*index[3*t+1], c=3*index[3*t+2];
      const ax=p[a], ay=p[a+1], az=p[a+2], bx=p[b], by=p[b+1], cx=p[c], cy=p[c+1];
      const x0=Math.max(0,Math.ceil(Math.min(ax,bx,cx)-.5));
      const x1=Math.min(width-1,Math.floor(Math.max(ax,bx,cx)-.5));
      const y0=Math.max(0,Math.ceil(Math.min(ay,by,cy)-.5));
      const y1=Math.min(height-1,Math.floor(Math.max(ay,by,cy)-.5));
      if (x0>x1 || y0>y1) continue;
      const det=(bx-ax)*(cy-ay)-(by-ay)*(cx-ax);
      if (!det || !Number.isFinite(1/det)) continue;
      const dx=(cy-ay)/det, dy=(ax-cx)/det, ex=(ay-by)/det, ey=(bx-ax)/det;
      const fx=-dx-ex, zb=p[b+2]-az, zc=p[c+2]-az;
      rows -= y1-y0+1;
      check(rows >= 0, "Preview scanline budget exceeded");
      for (let y=y0; y<=y1; y++) {
        // Clip each scanline against all three barycentric half-spaces.
        const u=dx*(.5-ax)+dy*(y+.5-ay), v=ex*(.5-ax)+ey*(y+.5-ay), w=1-u-v;
        if ((!dx && u < -eps) || (!ex && v < -eps) || (!fx && w < -eps)) continue;
        const first=Math.ceil(Math.max(x0,dx>0?(-eps-u)/dx:x0,ex>0?(-eps-v)/ex:x0,fx>0?(-eps-w)/fx:x0));
        const last=Math.floor(Math.min(x1,dx<0?(-eps-u)/dx:x1,ex<0?(-eps-v)/ex:x1,fx<0?(-eps-w)/fx:x1));
        if (last<first) continue;
        samples -= last-first+1;
        check(samples >= 0, "Preview fragment budget exceeded");
        for (let x=first, k=y*width+x; x<=last; x++,k++) {
          const b1=u+dx*x, b2=v+ex*x, z=az+zb*b1+zc*b2;
          if (t !== focus) {
            if (z>near) { result.cutaway = true; continue; }
            if (z<=depth[k] || (focus>=0 && triangle[k]===focus)) continue;
          } else result.focusVisible = true;
          depth[k] = z;
          triangle[k] = t;
          // Reuse this buffer as barycentric scratch until the visibility pass ends.
          uv[2*k] = b1;
          uv[2*k+1] = b2;
        }
      }
    }
  }

  function paint(rgb, texture, u, v) {
    // Clamp at the edge. Interpolate linear premultiplied texels so fully
    // transparent RGB never bleeds into a painted stroke.
    const {data,width,height} = texture;
    const x=Math.min(width-1,Math.max(0,u*width-.5));
    const y=Math.min(height-1,Math.max(0,v*height-.5));
    const i=Math.floor(x), j=Math.floor(y), s=x-i, t=y-j;
    const a=4*(i+j*width), b=i+1<width?a+4:a, c=j+1<height?a+4*width:a, d=c+b-a;
    const wa=(1-s)*(1-t)*data[a+3]/255, wb=s*(1-t)*data[b+3]/255;
    const wc=(1-s)*t*data[c+3]/255, wd=s*t*data[d+3]/255;
    const keep=1-wa-wb-wc-wd;
    for (let k=0; k<3; k++) {
      rgb[k] = keep*rgb[k]+wa*linear[data[a+k]]+wb*linear[data[b+k]]+
        wc*linear[data[c+k]]+wd*linear[data[d+k]];
    }
  }

  function shade(object, camera, result, texture, checker, highlight) {
    const {normal:n,uv:map,index,slot,colors,chart} = object;
    const {eye,right,up} = camera, {triangle,uv,rgba,width,height} = result;
    const rgb = [0,0,0];
    for (let k=0; k<triangle.length; k++) {
      const t = triangle[k];
      if (t<0) continue;
      const i=index[t*3], j=index[t*3+1], l=index[t*3+2];
      const b=uv[2*k], c=uv[2*k+1], a=1-b-c;
      const u=clamp(a*map[2*i]+b*map[2*j]+c*map[2*l]);
      const v=clamp(a*map[2*i+1]+b*map[2*j+1]+c*map[2*l+1]);
      uv[2*k]=u; uv[2*k+1]=v;
      const x=k%width, y=(k-x)/width, selected=highlight>=0 && chart[t]===highlight;
      if (selected && (!x || !y || x===width-1 || y===height-1 ||
          chart[triangle[k-1]]!==highlight || chart[triangle[k+1]]!==highlight ||
          chart[triangle[k-width]]!==highlight || chart[triangle[k+width]]!==highlight)) {
        rgba[4*k]=255; rgba[4*k+1]=186; rgba[4*k+2]=99; rgba[4*k+3]=255;
        continue;
      }
      const material = colors[slot[t]];
      if (checker) {
        const light = (Math.min(15,u*16|0)^Math.min(15,v*16|0))&1;
        rgb[0]=light ? .62 : .036;
        rgb[1]=light ? .70 : .077;
        rgb[2]=light ? .72 : .104;
      } else {
        rgb[0]=material[0]; rgb[1]=material[1]; rgb[2]=material[2];
      }
      if (texture) paint(rgb,texture,u,v);
      const px=n[3*i]*a+n[3*j]*b+n[3*l]*c;
      const py=n[3*i+1]*a+n[3*j+1]*b+n[3*l+1]*c;
      const pz=n[3*i+2]*a+n[3*j+2]*b+n[3*l+2]*c;
      const nz=px*eye[0]+py*eye[1]+pz*eye[2], length=Math.sqrt(px*px+py*py+pz*pz);
      const gain=length>1e-9 ? (nz<0?-1:1)/length : 0;
      const nx=(px*right[0]+py*right[1]+pz*right[2])*gain;
      const ny=(px*up[0]+py*up[1]+pz*up[2])*gain;
      const front=gain ? nz*gain : 1;
      // A broad cool key and a narrow warm reflection face the camera.
      const key=clamp(-.44*nx+.54*ny+.715*front);
      const fill=clamp(.83*nx+.24*ny+.5*front);
      const rim=(1-front)**3;
      const soft=.15*clamp(-.26*nx+.34*ny+.90*front)**18;
      const strip=.25*clamp(.72*nx+.11*ny+.684*front)**32;
      const light=(.24+.79*key+.27*fill+.06*ny)*(.93+.13*(1-y/height));
      const tone=highlight<0 ? 1 : selected ? .92 : .65;
      rgba[4*k]=encode(tone*(rgb[0]*light+soft*.83+strip+.055*rim)+(selected ? .12 : 0));
      rgba[4*k+1]=encode(tone*(rgb[1]*light+soft+strip*.80+.10*rim)+(selected ? .047 : 0));
      rgba[4*k+2]=encode(tone*(rgb[2]*light+soft*1.2+strip*.55+.17*rim));
      rgba[4*k+3]=255;
    }
  }

  // Angles in radians. Positive yaw looks from +X and positive pitch from
  // above. A nonnegative focus uses a face-normal close-up and removes
  // fragments in front of that face without generating any cap geometry.
  // cutaway records actual foreground removal. focusVisible is false for
  // manual angles and for a collapsed face with no area to display.
  function draw(object, options) {
    const {width,height,yaw=0,pitch=0,focus=-1,texture=null,checker=false,highlight=-1} = options || {};
    check(Number.isInteger(width) && Number.isInteger(height) && width>0 && height>0 &&
      width*height<=8388608, "Invalid preview dimensions");
    check(Number.isFinite(yaw) && Number.isFinite(pitch), "Expected finite camera angles");
    check(Number.isInteger(focus) && focus>=-1 && focus<object.chart.length, "Invalid focus triangle");
    check(Number.isInteger(highlight) && highlight>=-1 && highlight<object.charts, "Invalid chart");
    check(typeof checker === "boolean", "Expected a boolean checker switch");
    if (texture !== null) {
      check(Number.isInteger(texture.width) && texture.width>0 && Number.isInteger(texture.height) &&
        texture.height>0 && typed(texture.data,"Uint8ClampedArray") &&
        texture.data.length===4*texture.width*texture.height, "Invalid RGBA texture");
    }
    const count = width*height;
    const result = {
      width, height, rgba:new Uint8ClampedArray(4*count),
      triangle:new Int32Array(count).fill(-1), uv:new Float32Array(2*count),
      cutaway:false, focusVisible:false,
    };
    const axes = camera(object,yaw,pitch,focus);
    const frame = project(object,axes,width,height);
    raster(object,frame,axes.focus,result,new Float64Array(count).fill(-Infinity));
    shade(object,axes,result,texture,checker,highlight);
    return result;
  }

  const api = Object.freeze({prepare, draw});
  root.PcfPaintRaster = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(globalThis);
