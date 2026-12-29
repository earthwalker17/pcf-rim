// SPDX-License-Identifier: MIT
// A local colour proof. All edits stay in memory until a PNG is saved.
(() => {
  'use strict';
  // UV coordinates always refer to encoded scanlines. A browser may
  // otherwise rotate a square decal from EXIF without changing its size.
  // Omit only those chunks from a temporary Blob, even after the IDATs.
  async function previewPng(file) {
    const bad = () => { throw new Error('Invalid overlay PNG'); };
    if (file.size < 45 || file.size > 80 * 1024 * 1024) bad();
    const head = new DataView(await file.slice(0,33).arrayBuffer());
    const size = head.getUint32(16);
    if (head.getUint32(0) !== 0x89504e47 || head.getUint32(4) !== 0x0d0a1a0a ||
        head.getUint32(8) !== 13 || head.getUint32(12) !== 0x49484452 ||
        size < 1 || size > 4096 || head.getUint32(20) !== size) bad();
    let alpha = [4,6].includes(head.getUint8(25));
    let idat = false, end = false, start = 0, offset = 0, view;
    const parts = [];
    for (let at=33; at+12<=file.size;) {
      // Read headers in short blocks. Skip compressed data and leave
      // chunk checksums, filtering and decompression to the PNG decoder.
      if (!view || at+8 > offset+view.byteLength) {
        offset = at;
        view = new DataView(await file.slice(at,at+4096).arrayBuffer());
      }
      const kind = view.getUint32(at-offset+4);
      const next = at + 12 + view.getUint32(at-offset);
      if (next > file.size || kind === 0x6163544c) bad(); // acTL
      if (kind === 0x65584966) { // eXIf
        if (parts.length) bad();
        parts.push(file.slice(start,at));
        start = next;
      }
      if (kind === 0x74524e53 && !idat) alpha = true; // tRNS
      if (kind === 0x49444154) idat = true;
      if (kind === 0x49454e44) {
        end = next === at + 12;
        break;
      }
      at = next;
    }
    if (!alpha || !idat || !end) bad();
    if (!parts.length) return {source:file, size};
    parts.push(file.slice(start));
    return {source:new Blob(parts, {type:'image/png'}), size};
  }

  function decalPrefix(host) {
    return host === 'powershell' ?
      '$env:PYTHONPATH = "src"\n& $python -B -m pcf.decal ' : 'python -m pcf.decal ';
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {previewPng, decalPrefix};
    return;
  }

  const $ = id => document.getElementById(id);
  const cn = document.documentElement.lang.startsWith('zh');
  const t = (english, chinese) => cn ? chinese : english;
  const count = n => n.toLocaleString(cn ? 'zh-CN' : 'en');
  const percent = n => (n * 100).toFixed(n < .01 ? 3 : 1) + '%';
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const message = (s, bad = false) => {
    $('status').textContent = s;
    $('status').classList.toggle('bad', bad);
  };
  const raster = globalThis.PcfPaintRaster, sheet = globalThis.PcfPaintSheet;
  const pack = globalThis.PcfPaintPack;
  if (!pack?.entries?.length || !raster || !sheet) {
    message(t('Extract all files and enable local scripts.', '请完整解压文件，并启用本地脚本。'), true);
    return;
  }
  const rows = new Map(pack.entries.map(e => [e.id, e]));
  const linked = new Map();
  for (const { key, id } of pack.entries) {
    if (!linked.has(key)) linked.set(key, []);
    linked.get(key).push(id);
  }
  const directions = {
    quarter: [32, 17], front: [0, 0], back: [180, 0], left: [90, 0],
    right: [-90, 0], top: [0, 90], bottom: [0, -90],
  };
  const language = $('language').getAttribute('href');
  const start = document.body.dataset.first;
  const stemOf = id => id.replace(/[^A-Za-z0-9._-]/g, '_').slice(0, 128);
  const filename = id => stemOf(id) + '.overlay.png';
  const fromHash = () => new URLSearchParams(location.hash.slice(1)).get('part');
  const checkLeave = () => !dirty || confirm($('kept').hidden
    ? t('Discard the unsaved paint layer?', '丢弃尚未保存的涂装图层吗？')
    : t('Did you receive the PNG? OK discards this layer. Cancel to keep editing.',
        '已收到 PNG 文件吗？选“确定”会丢弃当前图层，选“取消”可保留并继续编辑。'));
  const layout = $('layout'), object = $('object');
  const texture = document.createElement('canvas');
  const paint = texture.getContext('2d', {willReadFrequently:true});
  const layerInfo = $('layer-state').textContent;
  const undo = [];
  let dirty = false, ink = null, revision = 0, historyBytes = 0;
  let matches = [], generation = 0, active = null;
  let mesh, part, map, frame, paths, triangle = -1, island = -1;
  let yaw, pitch, focus = -1, view, handle = 0, zoom = 1, cx = .5, cy = .5;
  let changed3D = false, changedUV = false;
  $('size').value = '2048';

  function degree() {
    return Math.PI / 180;
  }

  function dimension(canvas) {
    const target = canvas.getBoundingClientRect().width * clamp(window.devicePixelRatio, 1.15, 2);
    return clamp(Math.round(target), 288, 1000);
  }

  // A draw request replaces only the affected static views. No idle loop.
  function invalidate(model = true, uv = true) {
    changed3D ||= model;
    changedUV ||= uv;
    if (handle || !active) return;
    handle = requestAnimationFrame(() => {
      handle = 0;
      if (changed3D) drawPart();
      if (changedUV) drawMap();
      changed3D = changedUV = false;
    });
  }

  function aimAt(n) {
    // Preserve context on the first pick. Only the explicit detail button
    // magnifies one triangle and cuts away other surfaces in front of it.
    const { index, normal } = part;
    const a = 3*index[3*n], b = 3*index[3*n+1], c = 3*index[3*n+2];
    const [x,y,z] = [0,1,2].map(k => normal[a+k]+normal[b+k]+normal[c+k]);
    if (Math.hypot(x,y,z) > 1e-6) {
      rotate(Math.atan2(x,z)/degree(), Math.atan2(y,Math.hypot(x,z))/degree());
    } else pose('quarter');
  }

  function cursor(ctx, width) {
    if (triangle < 0) return '';
    let count = 0, xm = 0, ym = 0;
    const indices = frame.triangle;
    for (let i=0; i<indices.length; i++) {
      if (indices[i] === triangle) {
        xm += i%width;
        ym += Math.floor(i/width);
        count++;
      }
    }
    if (!count) return focus < 0 ? t('Face out of view · use Face detail', '该面不可见，点“查看小面”') : '';
    ctx.save();
    ctx.beginPath();
    ctx.arc(xm/count+.5, ym/count+.5, 6.5, 0, 2*Math.PI);
    ctx.strokeStyle = '#09151f';
    ctx.lineWidth = 3.7;
    ctx.stroke();
    ctx.strokeStyle = '#fff';
    ctx.lineWidth = 1.8;
    ctx.stroke();
    ctx.restore();
    return '';
  }

  function drawPart() {
    const width = dimension(object);
    if (object.width !== width) object.width = object.height = width;
    frame = raster.draw(part, {
      width, height: width, yaw: yaw * degree(), pitch: pitch * degree(),
      focus, texture: ink, checker: $('checker').checked, highlight: island,
    });
    const ctx = object.getContext('2d');
    ctx.putImageData(new ImageData(frame.rgba, width, width), 0, 0);
    $('angles').textContent = focus >= 0
      ? t('Face ', '面 ') + (focus + 1)
      : Math.round(yaw) + '°  /  ' + Math.round(pitch) + '°';
    const notice = cursor(ctx, width);
    const cut = frame.cutaway ? t('Foreground clipped', '前景已裁切') : '';
    const hidden = focus >= 0 && !frame.focusVisible ? t('Below display resolution', '小于显示精度') : '';
    $('slice').textContent = [cut, hidden, notice].filter(Boolean).join(' · ');
    $('slice').hidden = !cut && !hidden && !notice;
    $('view').value = focus < 0 ? view : 'custom';
  }

  function facePath(faces) {
    const out = new Path2D();
    for (const n of faces) {
      const p = map.points[n];
      out.moveTo(p[0], p[1]);
      out.lineTo(p[2], p[3]);
      out.lineTo(p[4], p[5]);
      out.closePath();
    }
    return out;
  }

  function edgePath(segments) {
    const out = new Path2D();
    for (const [u,v,x,y] of segments) {
      out.moveTo(u, v);
      out.lineTo(x, y);
    }
    return out;
  }

  function fillBase(ctx) {
    paths.fills.forEach((path, i) => {
      ctx.fillStyle = mesh.materials[i].color;
      ctx.fill(path);
    });
  }

  function guide(ctx, pixels, preview) {
    const base = preview && $('base').checked;
    ctx.lineCap = 'round';
    if ($('wire').checked) {
      ctx.lineWidth = (preview ? .72 : .6) / pixels;
      ctx.strokeStyle = preview ? '#c4e1ec57' : '#173d537f';
      ctx.stroke(paths.seams);
    }
    ctx.lineWidth = (preview ? 1.08 : 1) / pixels;
    ctx.strokeStyle = base ? '#a5cbdedb' : preview ? '#a5d7e9' : '#173d53';
    ctx.stroke(paths.rim);
  }

  function drawMap() {
    const width = dimension(layout);
    if (layout.width !== width) layout.width = layout.height = width;
    const ctx = layout.getContext('2d'), side = width * zoom;
    ctx.clearRect(0, 0, width, width);
    ctx.save();
    ctx.setTransform(side, 0, 0, side, width * .5 - cx * side, width * .5 - cy * side);
    if ($('base').checked) fillBase(ctx);
    if (ink) ctx.drawImage(texture, 0, 0, 1, 1);
    guide(ctx, side, true);
    if (island >= 0) {
      ctx.fillStyle = '#ffad3550';
      ctx.fill(paths.island);
      ctx.lineWidth = 1.6 / side;
      ctx.strokeStyle = '#ffc271';
      ctx.stroke(paths.island);
      ctx.fillStyle = '#ffd7929f';
      ctx.fill(paths.region);
      const [x,y] = sheet.centre(map, triangle);
      ctx.lineWidth = 1.7 / side;
      ctx.strokeStyle = '#ffffff';
      ctx.beginPath();
      ctx.arc(x,y,6 / side,0,2*Math.PI);
      ctx.stroke();
    }
    ctx.restore();
    $('scale').textContent = zoom.toFixed(zoom % 1 ? 1 : 0) + '×';
    $('less').disabled = zoom <= 1;
    $('more').disabled = zoom >= 256;
  }

  function region(n, where = 'map') {
    if (!active) return;
    triangle = n;
    island = n < 0 ? -1 : part.chart[n];
    const yes = island >= 0;
    for (const key of ['focus','patch','deselect','fill']) $(key).disabled = !yes;
    $('erase').disabled = !yes || !ink;
    $('island').value = yes ? island + 1 : '';
    $('mat').replaceChildren();
    $('fraction').textContent = yes ? percent(map.islands[island].area) : '';
    if (yes) {
      const mat = mesh.materials[mesh.slot[n]];
      const chip = document.createElement('i');
      chip.style.backgroundColor = mat.color;
      $('mat').append(chip, mat.name);
      paths.island = facePath(map.islands[island].faces);
      paths.region = facePath([triangle]);
      const [x,y] = sheet.centre(map, triangle);
      $('where').textContent = x.toFixed(3) + ', ' + y.toFixed(3);
      if (where !== 'model') aimAt(n);
      if (where !== 'map' && (Math.abs(x - cx) * zoom > .46 || Math.abs(y - cy) * zoom > .46)) {
        navigate(zoom, x, y);
      }
      message(t('Island ', 'UV 岛 ') + (island + 1) + '  ·  ' +
        count(map.islands[island].faces.length) + t(' faces', ' 个三角面') +
        '  ·  ' + t('Triangle ', '选中面 ') + (triangle + 1));
    } else {
      focus = -1;
      $('where').textContent = '';
      message(t('Select a face in either view.', '在任意视图中点选一个面。'));
    }
    invalidate();
  }

  function gotoIsland(n) {
    if (active && Number.isInteger(n)) {
      const k = (n + part.charts) % part.charts;
      region(map.islands[k].largest, 'number');
      centreIsland();
    }
  }

  function navigate(z, x, y) {
    zoom = clamp(z, 1, 256);
    const d = .5 / zoom;
    cx = clamp(x, d, 1 - d);
    cy = clamp(y, d, 1 - d);
    invalidate(false);
  }

  function centreIsland() {
    if (island < 0) return;
    const [x0,y0,x1,y1] = map.islands[island].bounds;
    navigate(.78 / Math.max(x1 - x0, y1 - y0), (x1+x0)*.5, (y1+y0)*.5);
  }

  function pose(key) {
    focus = -1;
    view = key;
    if (directions[key]) [yaw, pitch] = directions[key];
    invalidate(true, false);
  }

  function rotate(h, v) {
    yaw = ((h % 360 + 540) % 360) - 180;
    pitch = clamp(v, -90, 90);
    pose('custom');
  }

  function visibleRange(index) {
    // Only a small window of potentially long IDs needs individual buttons.
    const first = clamp(index - 45, 0, Math.max(0, matches.length - 91));
    const list = document.createElement('div');
    for (const id of matches.slice(first, first + 91)) {
      const pick = document.createElement('button');
      pick.type = 'button';
      pick.textContent = id;
      pick.tabIndex = -1;
      if (id === active?.id) pick.setAttribute('aria-current', 'true');
      pick.onclick = () => openPart(id);
      list.append(pick);
    }
    $('matches').replaceChildren(list);
    const current = list.querySelector('[aria-current]');
    if (current) $('matches').scrollTop = current.offsetTop - $('matches').clientHeight * .4;
  }

  function filter(rebuild = false) {
    const q = $('search').value.toLowerCase().trim().split(/\s+/);
    if (rebuild) {
      matches = [...rows.keys()].filter(id => q.every(token => id.toLowerCase().includes(token)));
      const fragment = document.createDocumentFragment();
      for (const id of matches) fragment.append(new Option(id, id));
      if (!matches.length) fragment.append(new Option(t('No matches', '未找到'), ''));
      $('parts').replaceChildren(fragment);
      $('parts').disabled = !matches.length;
      $('prev').disabled = $('next').disabled = !matches.length;
      $('found').textContent = count(matches.length) + ' / ' + count(rows.size);
    }
    const n = matches.indexOf(active?.id);
    $('parts').selectedIndex = matches.length ? n : 0;
    $('parts').title = n < 0 ? '' : matches[n];
    $('ordinal').textContent = n < 0 ? t('Choose', '选择') : count(n+1) + ' / ' + count(matches.length);
    visibleRange(Math.max(n, 0));
  }

  function link(id) {
    const hash = '#part=' + encodeURIComponent(id);
    try {
      if (location.hash !== hash) history.replaceState(null, '', hash);
    } catch {
      // Some file viewers block history changes. Replace only the fragment.
      if (location.hash !== hash) location.replace(hash);
    }
    $('language').href = language + hash;
    const installed = $('installed');
    let unit;
    if (installed) {
      const units = JSON.parse(installed.dataset.units || '{}');
      unit = Object.keys(units).find(key => units[key].includes(id));
      const path = installed.dataset.url.replace('{unit}', encodeURIComponent(unit || ''));
      installed.href = path + (path.includes('#') ? '&' : '#') + hash.slice(1);
      installed.hidden = !!installed.dataset.units && !unit;
    }
    let file = document.body.dataset.file;
    let glb = file.replace(/\.blend$/i, '.glb');
    if ($('modules')) {
      const group = $('modules');
      const valid = !!unit && /^[a-zA-Z0-9][\w.-]*$/.test(unit);
      group.hidden = !valid;
      $('light').disabled = !valid;
      if (valid) {
        const base = group.dataset.path;
        $('partUnit').textContent = unit;
        $('partNative').href = base + 'units/' + unit + '.blend';
        $('partGlb').href = base + 'kit/' + unit + '.glb';
        $('partSide').href = base + 'kit/' + unit + '.json';
        if ($('light').checked) {
          const dir = file.slice(0, file.lastIndexOf('/')+1);
          file = dir + 'units/' + unit + '.blend';
          glb = dir + 'kit/' + unit + '.glb';
        }
      }
    }
    $('command').textContent = /^[\w.-]+$/.test(id) && !id.startsWith('-')
      ? 'python tools/run_blender.py --threads 1 blender/apply_paint.py "' +
        file + '" "Painted.blend" --id "' + id + '" --image "' + filename(id) + '"'
      : t('Supply this exact part ID as a separate --id argument.', '请将完整编号作为 --id 参数传给脚本。');
    $('bake').textContent = /^[\w.-]+$/.test(id) && !id.startsWith('-')
      ? decalPrefix($('bake').dataset.host) + '"' + glb + '" "Painted.glb" --id "' +
        id + '" --image "' + filename(id) + '"'
      : $('command').textContent;
  }

  function setActive(row, data, objectData, layoutData) {
    active = row;
    mesh = data;
    part = objectData;
    map = layoutData;
    frame = null;
    paths = { fills: map.fills.map(facePath), rim: edgePath(map.rim), seams: edgePath(map.seams) };
    const { id, key, triangles } = row;
    $('uid').textContent = id;
    $('faces').textContent = count(triangles);
    $('charts').textContent = count(part.charts);
    $('coverage').textContent = percent(map.coverage);
    $('island').max = part.charts;
    const family = linked.get(key);
    const shared = family.length > 1;
    $('linked').textContent = shared
      ? t('Shared layout × ', '共用此布局的安装位 × ') + family.length
      : t('One installation', '仅用于此安装位');
    if (shared) {
      const menu = document.createElement('select');
      menu.setAttribute('aria-label', t('Linked placements', '共享安装位'));
      for (const name of family) {
        const opt = new Option(name.length > 17 ? '…' + name.slice(-16) : name, name);
        opt.title = name;
        menu.add(opt);
      }
      menu.title = id;
      menu.value = id;
      menu.onchange = () => {
        const name = menu.value;
        menu.value = id;
        openPart(name);
      };
      $('linked').append(menu);
    }
    if (!matches.includes(id)) {
      $('search').value = '';
      filter(true);
    } else {
      filter();
    }
    link(id);
    pose('quarter');
    navigate(1, .5, .5);
    region(-1);
    empty();
  }

  async function openPart(id) {
    if (!id || !rows.has(id)) {
      message(t('Unknown part ID.', '找不到该编号。'), true);
      return;
    }
    if (id === active?.id || (active && !checkLeave())) {
      generation++;
      link(active.id);
      filter();
      return;
    }
    const current = ++generation;
    const old = revision;
    const row = rows.get(id);
    message(t('Loading ', '正在读取 ') + id + '…');
    try {
      const data = await pack.load(id);
      if (generation !== current) return;
      if (old !== revision && !checkLeave()) {
        link(active.id);
        filter();
        return;
      }
      const objectData = raster.prepare(data, row.world);
      setActive(row, data, objectData, sheet.prepare(data, objectData));
    } catch (error) {
      if (generation !== current) return;
      if (active) link(active.id);
      filter();
      message(t('Could not open this part. ', '无法打开该件。') + error.message, true);
    }
  }

  function step(direction) {
    if (!matches.length) return;
    const i = matches.indexOf(active?.id);
    const n = i < 0 ? (direction > 0 ? 0 : matches.length-1)
      : (i + direction + matches.length) % matches.length;
    openPart(matches[n]);
  }

  function drag(canvas, isUV) {
    let start = null;
    const point = ev => {
      const rect = canvas.getBoundingClientRect();
      return [(ev.clientX - rect.left)/rect.width, (ev.clientY - rect.top)/rect.height];
    };
    canvas.onpointerdown = ev => {
      if (!active || !ev.isPrimary || ev.button !== 0) return;
      const [u,v] = point(ev);
      start = { pointer:ev.pointerId, u, v, cx, cy, yaw, pitch, moved:false };
      canvas.setPointerCapture(ev.pointerId);
    };
    canvas.onpointermove = ev => {
      if (!start || start.pointer !== ev.pointerId) return;
      const [u,v] = point(ev), x = u-start.u, y = v-start.v;
      if (!start.moved && Math.max(Math.abs(x), Math.abs(y))*canvas.clientWidth < 4) return;
      start.moved = true;
      if (isUV) navigate(zoom, start.cx - x/zoom, start.cy - y/zoom);
      else rotate(start.yaw-x*170, start.pitch+y*135);
    };
    canvas.onlostpointercapture = () => { start = null; };
    canvas.onpointerup = ev => {
      if (!active || !start || start.pointer !== ev.pointerId) return;
      const moved = start.moved;
      start = null;
      if (moved) return;
      const [u,v] = point(ev);
      if (isUV) {
        region(sheet.pick(map, cx+(u-.5)/zoom, cy+(v-.5)/zoom));
      } else if (frame && u>=0 && v>=0 && u<1 && v<1) {
        const at = Math.floor(v*frame.height)*frame.width + Math.floor(u*frame.width);
        region(frame.triangle[at], 'model');
      }
    };
    canvas.onkeydown = ev => {
      if (!active || ev.altKey || ev.metaKey || ev.ctrlKey) return;
      if (ev.key === 'Escape') region(-1);
      const move = { ArrowUp:[0,-1], ArrowDown:[0,1], ArrowLeft:[-1,0], ArrowRight:[1,0] }[ev.key];
      if (!move) return;
      ev.preventDefault();
      const [dx,dy] = move;
      if (isUV) navigate(zoom, cx+.15*dx/zoom, cy+.15*dy/zoom);
      else rotate(yaw+dx*10,pitch-dy*10);
    };
  }

  function updateLayer(file = '') {
    ++revision;
    $('kept').hidden = true;
    $('save').disabled = $('reset').disabled = !ink;
    $('erase').disabled = island < 0 || !ink;
    $('undo').disabled = !undo.length;
    $('size').disabled = !!ink;
    if (ink) {
      paint.putImageData(ink, 0, 0);
      $('layer-state').textContent = ink.width + ' × ' + ink.height + ' px · ' +
        (file || (dirty ? t('Unsaved overlay', '覆盖层尚未保存') : t('Overlay', '涂装覆盖层')));
    } else {
      $('layer-state').textContent = layerInfo;
    }
    invalidate();
  }

  function empty() {
    ink = null;
    dirty = false;
    texture.width = texture.height = 1;
    undo.length = historyBytes = 0;
    for (const opt of [...$('size').options]) if (opt.dataset.extra) opt.remove();
    if (!$('size').value) $('size').value = '2048';
    updateLayer();
  }

  function change(erase = false) {
    if (!active || island < 0 || (erase && !ink)) return;
    const size = Number($('size').value);
    const indices = sheet.pixels(map, island, size);
    if (!indices.length) {
      message(t('This island misses all pixel centres. Try a larger sheet or an SVG.',
                '当前分辨率下没有像素中心落在岛内。请提高尺寸或改用 SVG。'), true);
      return;
    }
    const first = !ink;
    if (first) {
      texture.width = texture.height = size;
      ink = paint.createImageData(size, size);
    }
    const bits = new Uint32Array(ink.data.buffer);
    const old = new Uint32Array(indices.length);
    const hex = $('colour').value;
    const paintValue = erase ? 0 : new Uint32Array(Uint8Array.of(
      parseInt(hex.slice(1,3),16), parseInt(hex.slice(3,5),16), parseInt(hex.slice(5),16), 255
    ).buffer)[0];
    for (let i = 0; i < indices.length; ++i) {
      const k = indices[i];
      old[i] = bits[k];
      bits[k] = paintValue;
    }
    const bytes = old.byteLength + indices.byteLength;
    undo.push({old, indices, first, bytes});
    historyBytes += bytes;
    while (undo.length > 1 && (undo.length > 24 || historyBytes > 48 * 1024 * 1024)) {
      historyBytes -= undo.shift().bytes;
    }
    dirty = true;
    updateLayer();
    message(count(indices.length) + t(' pixel centres inside island ', ' 个像素已更新，UV 岛 ') + (island + 1));
  }

  function undoChange() {
    if (!undo.length) return;
    const {old, indices, first, bytes} = undo.pop();
    if (first) empty();
    else {
      const bits = new Uint32Array(ink.data.buffer);
      for (let i = 0; i < indices.length; ++i) bits[indices[i]] = old[i];
      historyBytes -= bytes;
      dirty = true;
      updateLayer();
    }
    message(t('Last change undone.', '已撤销上次修改。'));
  }

  function download(blob, name) {
    if (!blob) throw new Error(t('Could not encode this file.', '文件编码失败。'));
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = name;
    document.body.append(link);
    try {
      link.click();
    } finally {
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 12000);
    }
    message(t('Requested download of ', '已请求下载 ') + name);
  }

  function saveLayer() {
    if (!active || !ink) return;
    const name = filename(active.id), n = revision;
    texture.toBlob(blob => {
      if (blob) {
        // <a download> cannot tell us whether the browser blocked the
        // request or the user cancelled it. Keep the current edits guarded.
        try {
          download(blob, name);
        } catch {
          message(t('The download could not start. Try again.', '无法开始下载，请重试。'), true);
          return;
        }
        if (n === revision && dirty) {
          $('layer-state').textContent =
            t('Check Downloads before confirming. Look for ', '请检查下载目录，确认收到文件后再点击下方按钮。') + name;
          $('kept').hidden = false;
        }
      } else message(t('The browser could not save this layer.', '浏览器未能保存该图层。'), true);
    }, 'image/png');
  }

  async function readLayer(file) {
    if (!active || !file || !checkLeave()) return;
    const id = active, current = revision;
    const error = t('Use a single square PNG with transparency, up to 4096 px and 80 MiB.',
                    '请选择带透明通道的单张正方形 PNG，尺寸不超过 4096 像素和 80 MiB。');
    let bitmap;
    try {
      const {source,size} = await previewPng(file);
      bitmap = await createImageBitmap(source);
      if (bitmap.width !== size || bitmap.height !== size) throw new Error(error);
      if (active !== id || revision !== current) return;
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = size;
      const ctx = canvas.getContext('2d', {willReadFrequently:true});
      ctx.drawImage(bitmap, 0, 0);
      const data = ctx.getImageData(0, 0, size, size);
      if (![...$('size').options].some(opt => opt.value === String(size))) {
        const opt = new Option(size + ' px', size);
        opt.dataset.extra = '1';
        $('size').add(opt);
      }
      $('size').value = String(size);
      undo.length = historyBytes = 0;
      dirty = false;
      ink = data;
      texture.width = texture.height = size;
      updateLayer(file.name);
      message(source === file
        ? t('PNG loaded for a local preview.', '已载入 PNG 供本地预览。')
        : t('Preview uses the stored pixels. EXIF rotation is ignored.',
            '预览按文件中的像素顺序显示，已忽略 EXIF 方向。'));
    } catch {
      message(error, true);
    } finally {
      bitmap?.close();
    }
  }

  function saveGuide(mode) {
    if (!active) return;
    const size = Number($('size').value);
    const stem = stemOf(active.id) + '.' + size;
    if (mode === 'svg') {
      const source = sheet.svg(map, active.id, size, $('wire').checked);
      download(new Blob([source], {type:'image/svg+xml'}), stem + '.uv.svg');
      return;
    }
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = size;
    const ctx = canvas.getContext('2d');
    ctx.scale(size, size);
    if (mode === 'png') guide(ctx, size, false);
    else fillBase(ctx);
    const name = stem + (mode === 'png' ? '.uv.png' : '.base.png');
    canvas.toBlob(blob => {
      if (blob) download(blob, name);
      else message(t('Try a smaller template.', '请尝试较小的模板。'), true);
      canvas.width = canvas.height = 1;
    }, 'image/png');
  }

  if ($('light')) $('light').onchange = () => { if (active) link(active.id); };
  $('view').onchange = ev => pose(ev.target.value);
  $('whole').onclick = () => pose('quarter');
  $('focus').onclick = () => {
    focus = triangle;
    invalidate(true, false);
  };
  $('checker').onchange = () => invalidate(true, false);
  for (const key of ['wire','base']) $(key).onchange = () => invalidate(false);
  $('fit').onclick = () => navigate(1,.5,.5);
  $('more').onclick = () => navigate(zoom*2, cx, cy);
  $('less').onclick = () => navigate(zoom*.5, cx, cy);
  $('patch').onclick = centreIsland;
  $('deselect').onclick = () => region(-1);
  $('island').onchange = ev => {
    const value = ev.target.valueAsNumber;
    if (active && Number.isInteger(value) && value > 0 && value <= part.charts) gotoIsland(value-1);
    else if (active) {
      ev.target.value = island < 0 ? '' : island+1;
      message(t('Choose an island between 1 and ', '请输入 UV 岛编号，范围为 1 至 ') + part.charts, true);
    }
  };
  $('before').onclick = () => gotoIsland(island < 0 ? -1 : island-1);
  $('after').onclick = () => gotoIsland(island+1);
  $('fill').onclick = () => change(false);
  $('erase').onclick = () => change(true);
  $('undo').onclick = undoChange;
  $('reset').onclick = () => {
    if (checkLeave()) {
      empty();
      message(t('Layer cleared.', '覆盖层已清空。'));
    }
  };
  $('load').onclick = () => $('art').click();
  $('art').onchange = ev => {
    readLayer(ev.target.files[0]);
    ev.target.value = '';
  };
  $('save').onclick = saveLayer;
  $('kept').onclick = () => {
    if ($('kept').hidden || !dirty || !ink) return;
    dirty = false;
    $('kept').hidden = true;
    $('layer-state').textContent = t('PNG confirmed · ', '已确认保存 · ') + filename(active.id);
    $('save').focus({preventScroll:true});
    message(t('Ready to switch parts.', '现在可以切换零件。'));
  };
  for (const kind of ['svg','png','flat']) $(kind).onclick = () => saveGuide(kind);
  $('search').oninput = () => filter(true);
  $('search').onkeydown = ev => {
    if (ev.key === 'Enter') {
      const typed = $('search').value.trim();
      if (rows.has(typed) || matches.length) openPart(rows.has(typed) ? typed : matches[0]);
    }
  };
  $('parts').onchange = ev => openPart(ev.target.value);
  $('prev').onclick = () => step(-1);
  $('next').onclick = () => step(1);
  $('origin').textContent = 'GLB   /   SHA-256   ' + pack.glb_sha256.slice(0, 16) + '…';
  $('origin').title = pack.glb_sha256;
  $('use').addEventListener('toggle', () => {
    if ($('use').open && location.hash === '#use') $('use').scrollIntoView({block:'start'});
  });
  window.addEventListener('beforeunload', ev => {
    if (!dirty) return;
    ev.preventDefault();
    ev.returnValue = '';
  });
  window.addEventListener('hashchange', () => {
    if (location.hash === '#use') {
      $('use').open = true;
      if (active) link(active.id);
      $('use').scrollIntoView({block:'start'});
    } else if (fromHash() && fromHash() !== active?.id) {
      openPart(fromHash());
    }
  });
  drag(layout,true);
  drag(object,false);
  layout.addEventListener('wheel', ev => {
    if (!active || ev.ctrlKey || ev.metaKey || !ev.deltaY) return;
    ev.preventDefault();
    const rect = layout.getBoundingClientRect();
    const x = (ev.clientX-rect.left)/rect.width-.5;
    const y = (ev.clientY-rect.top)/rect.height-.5;
    const z = clamp(zoom * (ev.deltaY < 0 ? 1.4 : 1/1.4), 1, 256);
    navigate(z, cx+x*(1/zoom-1/z), cy+y*(1/zoom-1/z));
  }, {passive:false});
  window.addEventListener('resize', () => invalidate());
  filter(true);
  const requested = fromHash() || start;
  const initial = rows.has(requested) ? requested : rows.has(start) ? start : matches[0];
  openPart(initial).then(() => {
    if (requested && requested !== initial) message(
      t('Unknown part. Showing ', '未找到该编号，当前显示 ') + initial, true);
  });
})();
