// SPDX-License-Identifier: MIT
/* CPU stills of a single static PCF mesh. Takes one readGLB object and
 * orthographic axes [right, up, eye] in glTF world space. The background
 * is transparent. No canvas, GPU, DOM or external assets are required.
 */
(function (root) {
  "use strict";

  const MAX_TRIANGLES = 250000;
  const MAX_ROWS = 8000000;
  const MAX_SAMPLES = 64000000;
  const isArray = a => Array.isArray(a) || (ArrayBuffer.isView(a) && Number.isInteger(a.length));
  const dot = (a,b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
  const cross = (a,b) => [
    a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0],
  ];

  function check(condition, message) {
    if (!condition) throw new Error(message);
  }
  function vector(a, n, name) {
    check(isArray(a) && a.length === n, "Invalid " + name);
    for (let i=0; i<n; i++) check(Number.isFinite(a[i]), "Nonfinite " + name);
    return a;
  }

  function project(object, axes) {
    check(Array.isArray(axes) && axes.length === 3, "Expected right, up and eye axes");
    for (let i=0; i<3; i++) {
      const a = vector(axes[i], 3, "camera axis");
      check(Math.abs(dot(a,a)-1) < 1e-5, "Expected unit camera axes");
      for (let j=0; j<i; j++) check(Math.abs(dot(a,axes[j])) < 1e-5, "Nonorthogonal camera axes");
    }
    const m = vector(object?.transform, 16, "mesh transform");
    check(!m[3] && !m[7] && !m[11] && m[15] === 1, "Expected an affine mesh transform");
    const parts = object.mesh?.parts;
    check(Array.isArray(parts) && parts.length && parts.length <= 4095,
      "Expected a mesh with 1 to 4095 primitives");

    // Premultiply the column-major model matrix by the camera axes. A common
    // translation cancels on centring. Taking all differences relative to one
    // indexed vertex preserves small dimensions at very large world offsets.
    const p = axes.map(a => [0,4,8].map(i => a[0]*m[i] + a[1]*m[i+1] + a[2]*m[i+2]));
    const [u,v,w] = p;
    const cofactor = [cross(v,w), cross(w,u), cross(u,v)];
    const det = dot(u,cofactor[0]);
    check(det && Number.isFinite(det), "Singular mesh transform");
    // The common magnitude of 1/det disappears at normalisation. Keep its
    // sign for mirrored instances, and scale the cofactors before interpolation.
    const scale = Math.sign(det) * Math.max(...cofactor.flat().map(Math.abs));
    const normal = cofactor.map(row => row.map(x => x/scale));
    const lo = [Infinity,Infinity,Infinity], hi = [-Infinity,-Infinity,-Infinity];
    let origin, total = 0;
    for (const part of parts) {
      const {position, indices} = part;
      check(isArray(position) && position.length % 3 === 0 &&
        (indices == null || isArray(indices)), "Invalid mesh arrays");
      const count = indices ? indices.length : position.length/3;
      check(count > 0 && count % 3 === 0 && (part.count == null || part.count === count),
        "Invalid triangle count");
      total += count/3;
      check(total <= MAX_TRIANGLES, "Proof triangle budget exceeded");
      for (let i=0; i<count; i++) {
        const j = indices ? indices[i] : i;
        check(Number.isInteger(j) && j >= 0 && j < position.length/3, "Invalid vertex index");
        const k = 3*j;
        if (!origin) origin = [position[k],position[k+1],position[k+2]];
        const x = position[k]-origin[0], y = position[k+1]-origin[1], z = position[k+2]-origin[2];
        for (let d=0; d<3; d++) {
          const a = p[d], value = x*a[0] + y*a[1] + z*a[2];
          lo[d] = Math.min(lo[d], value);
          hi[d] = Math.max(hi[d], value);
        }
      }
    }
    const extent = hi.map((value,i) => value-lo[i]);
    check(extent.every(Number.isFinite), "Nonfinite projected vertex or dimension");
    const center = lo.map((value,i) => value+extent[i]*.5);
    return {parts, p, normal, origin, center, extent, span:extent.slice(0,2)};
  }

  function measure(object, axes) {
    return project(object,axes).span;
  }

  const white = [1,1,1], black = [0,0,0], defaultSurface = [1,1];
  function surface({mat}) {
    const color = vector(mat?.color ?? white, 3, "base colour");
    const emission = vector(mat?.emission ?? black, 3, "emission");
    const factors = vector(mat?.surface ?? defaultSurface, 2, "metallic and roughness");
    check(color.every(x => x>=0 && x<=1) && factors.every(x => x>=0 && x<=1) &&
      emission.every(x => x>=0), "Invalid material factors");
    const metal = factors[0], rough = Math.max(.07,factors[1]);
    const diffuse = [0,0,0], specular = [0,0,0], edge = [0,0,0];
    const coat = .096*metal*(1-metal)*(1-rough);
    for (let c=0; c<3; c++) {
      const f0 = .04*(1-metal)+color[c]*metal;
      diffuse[c] = color[c]*(1-.84*metal);
      specular[c] = f0+coat;
      edge[c] = Math.max(0,1-.6*rough-f0);
    }
    return {diffuse, specular, edge, emission,
      blur:.014 + rough*rough*(.94-.4*metal),
      gloss:.12+1.53*(1-rough)*(.32+.68*metal)};
  }

  // Four rotated sample positions per pixel. Each sample takes eight bytes:
  // a float depth and a compact 12-bit material / 20-bit hemisphere normal.
  // The two full buffers plus straight RGBA output take 36 bytes per pixel.
  const sampleX = [.375,.875,.125,.625], sampleY = [.125,.375,.625,.875];
  function pack(x,y,z) {
    const length = Math.abs(x)+Math.abs(y)+Math.abs(z);
    if (!(length > 0)) return 0;
    const sign = z < 0 ? -511 : 511;
    return (Math.round(511 + sign*x/length) << 10) | Math.round(511 + sign*y/length);
  }

  function raster(frame, image) {
    const {parts, p, normal, origin, center, extent} = frame;
    const {width,height,ppm,depth,tag} = image;
    const size = Math.max(extent[0],extent[1]);
    if (!size) return;
    // Work in units of the longest projected dimension. Keep large shared
    // scales out of all cross products, including for a partially cut-off mesh.
    const pixels = Math.min(Number.MAX_VALUE, size*ppm);
    if (pixels < .125) return;
    const step = 1/pixels, range = extent[2] || size;
    const q = new Float64Array(18);
    let remainingRows = MAX_ROWS, remainingSamples = MAX_SAMPLES;

    function vertex(k, i, position, normals) {
      const x = position[i]-origin[0], y = position[i+1]-origin[1], z = position[i+2]-origin[2];
      for (let d=0; d<3; d++) {
        const a = p[d];
        q[k+d] = (x*a[0]+y*a[1]+z*a[2]-center[d]) / (d===2 ? range : size);
      }
      if (normals) {
        const a = normals[i], b = normals[i+1], c = normals[i+2];
        check(Number.isFinite(a) && Number.isFinite(b) && Number.isFinite(c), "Invalid vertex normal");
        for (let d=0; d<3; d++) {
          const row = normal[d];
          q[k+3+d] = a*row[0]+b*row[1]+c*row[2];
        }
      }
    }

    function triangle(slot, smooth) {
      const ax=q[0], ay=-q[1], az=q[2], bx=q[6], by=-q[7], bz=q[8];
      const cx=q[12], cy=-q[13], cz=q[14];
      const area = (bx-ax)*(cy-ay) - (by-ay)*(cx-ax);
      if (!area || !Number.isFinite(1/area)) return;
      const x0 = Math.max(0, Math.floor(width*.5 + pixels*Math.min(ax,bx,cx)));
      const x1 = Math.min(width-1, Math.floor(width*.5 + pixels*Math.max(ax,bx,cx)));
      const y0 = Math.max(0, Math.floor(height*.5 + pixels*Math.min(ay,by,cy)));
      const y1 = Math.min(height-1, Math.floor(height*.5 + pixels*Math.max(ay,by,cy)));
      if (x0>x1 || y0>y1) return;
      remainingRows -= 4*(y1-y0+1);
      check(remainingRows >= 0, "Proof scanline budget exceeded");

      // The projection's Y axis is down. Use the actual face normal when
      // there are no normals or an interpolated normal collapses to zero.
      const dzA = (az-cz)*range/size, dzB = (bz-cz)*range/size;
      const flat = pack((cy-ay)*dzB-(cy-by)*dzA, (bx-cx)*dzA-(ax-cx)*dzB, -area);
      const dxA = (by-cy)*step/area, dyA = (cx-bx)*step/area;
      const dxB = (cy-ay)*step/area, dyB = (ax-cx)*step/area;
      const dxC = (ay-by)*step/area, dyC = (bx-ax)*step/area;
      const atA = (bx*cy-by*cx)/area, atB = (cx*ay-cy*ax)/area, atC = (ax*by-ay*bx)/area;
      for (let s=0; s<4; s++) {
        const x = sampleX[s]-width*.5, y = sampleY[s]-height*.5;
        for (let row=y0; row<=y1; row++) {
          const a = atA+dxA*x+dyA*(row+y);
          const b = atB+dxB*x+dyB*(row+y);
          const c = atC+dxC*x+dyC*(row+y);
          // Intersect the three barycentric half-spaces with the scanline.
          // This bounds the work even for thin diagonal facets and fillets.
          if ((!dxA && a<0) || (!dxB && b<0) || (!dxC && c<0)) continue;
          const start = Math.ceil(Math.max(x0, dxA>0 ? -a/dxA : x0,
            dxB>0 ? -b/dxB : x0, dxC>0 ? -c/dxC : x0)-1e-8);
          const end = Math.floor(Math.min(x1, dxA<0 ? -a/dxA : x1,
            dxB<0 ? -b/dxB : x1, dxC<0 ? -c/dxC : x1)+1e-8);
          if (start>end) continue;
          remainingSamples -= end-start+1;
          check(remainingSamples >= 0, "Proof sample budget exceeded");
          let j = (row*width+start)*4+s;
          for (let col=start; col<=end; col++, j+=4) {
            const u = a+dxA*col, v = b+dxB*col;
            const z = Math.fround(cz+(az-cz)*u+(bz-cz)*v);
            if (tag[j] && depth[j]>=z) continue;
            depth[j] = z;
            let packed = flat;
            if (smooth) {
              const w = 1-u-v;
              packed = pack(u*q[3]+v*q[9]+w*q[15], u*q[4]+v*q[10]+w*q[16],
                u*q[5]+v*q[11]+w*q[17]) || flat;
            }
            tag[j] = slot | packed;
          }
        }
      }
    }

    for (let i=0; i<parts.length; i++) {
      const {position, normal:n, indices} = parts[i];
      check(n == null || (isArray(n) && n.length===position.length), "Invalid vertex normals");
      const count = indices ? indices.length : position.length/3;
      for (let j=0; j<count; j+=3) {
        vertex(0, 3*(indices ? indices[j] : j), position,n);
        vertex(6, 3*(indices ? indices[j+1] : j+1), position,n);
        vertex(12, 3*(indices ? indices[j+2] : j+2), position,n);
        triangle((i+1)<<20, n != null);
      }
    }
  }

  function smooth(a,b,x) {
    const u = Math.max(0,Math.min(1,(x-a)/(b-a)));
    return u*u*(3-2*u);
  }

  // Apply a shoulder before resolving coverage, then encode the average
  // display-linear light from covered samples only. Alpha stays unassociated.
  function tone(x) {
    if (x > 1e6) return 1;
    return x*(x+.092)/(x*(x+.87)+.146);
  }
  const transfer = new Uint8ClampedArray(8193);
  for (let i=0; i<transfer.length; i++) {
    const v = i/8192;
    transfer[i] = 255*(v<=.0031308 ? 12.92*v : 1.055*v**(1/2.4)-.055);
  }

  function resolve(frame, image, materials, rgba) {
    const {width,height,ppm,depth,tag} = image;
    const depthPixels = Math.min(1e60,frame.extent[2]*ppm);
    const modelSize = Math.max(...frame.extent);
    const pixelScale = 1/(modelSize*ppm), zScale = frame.extent[2]/modelSize;
    const radius = Math.min(30,Math.max(4,Math.min(width,height)*.035));
    const reach2 = 3.6*radius*radius;
    const offsets = new Int32Array(24);
    for (let i=0; i<12; i++) {
      const r = 1.25+(radius-1.25)*(i+.5)/12;
      const angle = .31+i*2.39996323;
      offsets[i*2] = Math.round(r*Math.cos(angle));
      offsets[i*2+1] = Math.round(r*Math.sin(angle));
    }

    // The depth neighbourhood is in projected pixel units. Sample the same
    // subpixel in each neighbour, ignoring empty space and distant surfaces.
    function ambient(x,y,i,nx,ny,nz) {
      let blocked = 0;
      for (let k=0; k<offsets.length; k+=2) {
        const dx = offsets[k], dy = offsets[k+1];
        if (x+dx<0 || x+dx>=width || y+dy<0 || y+dy>=height) continue;
        const j = i+4*(dx+width*dy);
        if (!tag[j]) continue;
        const dz = (depth[j]-depth[i])*depthPixels;
        const d2 = dx*dx+dy*dy+dz*dz;
        if (d2 >= reach2) continue;
        const horizon = (nx*dx-ny*dy+nz*dz)/Math.sqrt(d2);
        blocked += Math.max(0,horizon-.092)*(1-d2/reach2);
      }
      return Math.max(.39,1-.173*blocked);
    }

    const rgb = new Float64Array(3);
    function shade(x,y,i,nx,ny) {
      const code = tag[i], mat = materials[(code>>>20)-1];
      let nz = Math.max(0,511-Math.abs(nx)-Math.abs(ny));
      const inv = 1/Math.sqrt(nx*nx+ny*ny+nz*nz);
      nx*=inv; ny*=inv; nz*=inv;
      const ao = ambient(x,y,i,nx,ny,nz);
      const key = Math.max(-.12,-.488*nx+.674*ny+.555*nz);
      const fill = Math.max(0,.862*nx+.255*ny+.437*nz);
      const edge = Math.max(0,.668*nx+.585*ny-.46*nz);
      const t = 1-nz, t2 = t*t, grazing = t2*t2*t;

      // Intersect a reflection with a finite studio environment. Offsetting
      // by the surface point gives flat machined faces a smooth light gradient.
      let rx = 2*nx*nz + .76*(x+.5-width*.5)*pixelScale;
      let ry = 2*ny*nz + .76*(height*.5-y-.5)*pixelScale;
      let rz = 2*nz*nz-1 + .76*depth[i]*zScale;
      const length = Math.sqrt(rx*rx+ry*ry+rz*rz);
      rx/=length; ry/=length; rz/=length;
      const {blur,gloss} = mat;
      const sky = smooth(-.69,.84,ry);
      const flag = .21+.79*smooth(.021,.15+blur,Math.abs(ry+.185-.11*rx));
      const ceiling = (1-smooth(.078,.13+blur,Math.abs(ry-.72-.1*rx))) *
        smooth(-.55,.36,rz)*(.62+.38*smooth(-.5,.5,-rx));
      const strip = (1-smooth(.026,.048+blur,Math.abs(rx-.21*ry+.47))) *
        smooth(-.47,.25,rz)*(1-smooth(.44,.94,Math.abs(ry)));
      const side = (1-smooth(.052,.078+blur,Math.abs(rz+.55-.12*ry))) * smooth(-.5,.25,rx);
      const bounce = (1-smooth(.03,.064+blur,Math.abs(ry+.7+.18*rx))) * smooth(-.5,.32,rz);
      const rim = grazing*(.56+.44*ny);
      for (let c=0; c<3; c++) {
        const direct = c===0 ? .237+.075*ny+1.52*key+.33*fill+.55*edge :
          c===1 ? .269+.094*ny+1.44*key+.46*fill+.82*edge :
                  .343+.128*ny+1.28*key+.68*fill+1.19*edge;
        const reflection = c===0 ? flag*(.062+.375*sky)+gloss*(2.48*ceiling+3.32*strip+2.57*side+1.91*bounce) :
          c===1 ? flag*(.077+.469*sky)+gloss*(2.82*ceiling+2.81*strip+3.63*side+1.65*bounce) :
                  flag*(.096+.64*sky)+gloss*(3.3*ceiling+2.21*strip+5.45*side+1.44*bounce);
        const fresnel = mat.specular[c]+mat.edge[c]*grazing;
        const light = mat.diffuse[c]*Math.max(0,direct)+fresnel*reflection+
          rim*(c===0 ? .118 : c===1 ? .172 : .248);
        rgb[c] = tone(ao*light + mat.emission[c]);
      }
    }

    for (let y=0, i=0; y<height; y++) {
      for (let x=0; x<width; x++, i+=4) {
        const a=tag[i], b=tag[i+1], c=tag[i+2], d=tag[i+3];
        if (!(a|b|c|d)) continue;
        // Reuse one lighting evaluation across an unbroken surface. Average
        // close normals only. Preserve separate samples across hard edges,
        // material changes and silhouettes, including interior cutouts.
        const delta = (a^b)|(a^c)|(a^d);
        let nx = (a>>>10)&1023, ny = a&1023, single = delta===0;
        if (!single && !(delta>>>20)) {
          const xb = (b>>>10)&1023, xc = (c>>>10)&1023, xd = (d>>>10)&1023;
          const yb = b&1023, yc = c&1023, yd = d&1023;
          if (Math.max(nx,xb,xc,xd)-Math.min(nx,xb,xc,xd)<=8 &&
              Math.max(ny,yb,yc,yd)-Math.min(ny,yb,yc,yd)<=8) {
            single = true;
            nx = (nx+xb+xc+xd)*.25;
            ny = (ny+yb+yc+yd)*.25;
          }
        }
        if (single) {
          shade(x,y,i,nx-511,ny-511);
          rgba[i] = transfer[Math.round(rgb[0]*8192)];
          rgba[i+1] = transfer[Math.round(rgb[1]*8192)];
          rgba[i+2] = transfer[Math.round(rgb[2]*8192)];
          rgba[i+3] = 255;
        } else {
          let r=0, g=0, blue=0, count=0;
          for (let j=i; j<i+4; j++) {
            if (tag[j]) {
              shade(x,y,j,((tag[j]>>>10)&1023)-511,(tag[j]&1023)-511);
              r+=rgb[0]; g+=rgb[1]; blue+=rgb[2]; count++;
            }
          }
          rgba[i] = transfer[Math.round(r*8192/count)];
          rgba[i+1] = transfer[Math.round(g*8192/count)];
          rgba[i+2] = transfer[Math.round(blue*8192/count)];
          rgba[i+3] = count*255/4;
        }
      }
    }
  }

  function render(object, axes, width, height, ppm = null) {
    check(Number.isInteger(width) && width>=1 && width<=1536, "Proof width must be an integer from 1 to 1536");
    check(Number.isInteger(height) && height>=1 && height<=1536, "Proof height must be an integer from 1 to 1536");
    check(ppm===null || (Number.isFinite(ppm) && ppm>0), "Expected a finite positive ppm or null");
    const frame = project(object,axes);
    const [du,dv] = frame.span;
    if (ppm===null) {
      ppm = du || dv ? Math.min(Number.MAX_VALUE,.88*width/du,.88*height/dv) : 1;
    }
    const materials = frame.parts.map(surface);
    const rgba = new Uint8ClampedArray(width*height*4);
    if (du && dv) {
      const image = {width,height,ppm,depth:new Float32Array(rgba.length),tag:new Uint32Array(rgba.length)};
      raster(frame,image);
      resolve(frame,image,materials,rgba);
    }
    return {width,height,rgba,ppm,span:frame.span};
  }

  const api = Object.freeze({measure,render});
  root.PCFProof = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(globalThis);
