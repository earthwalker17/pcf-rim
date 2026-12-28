// SPDX-License-Identifier: MIT
"use strict";

// The page also works from file://. Only the supplied library can request a unit.
(() => {
  const $ = id => document.getElementById(id);
  const all = selector => document.querySelectorAll(selector);
  const chinese = /^zh(?:-|$)/i.test(document.documentElement.lang);
  const zh = {
    "Assembly inspector": "装配检查器", "Assembly": "总成", "Complete assembly files": "整件文件",
    "Download the assembly GLB": "下载整件 GLB", "Download the assembly JSON": "下载整件 JSON",
    "Download the Blender file": "下载 Blender 文件", "Library": "资料库", "Atlas": "图册",
    "Export textured GLB": "导出含贴图 GLB", "Retry": "重试",
    "Applies to GLB and JSON downloads. The preview and Blender file stay unchanged.": "只影响 GLB 与 JSON 下载。预览与 Blender 文件保持不变。",
    "Loading PBR files… Uncheck to cancel.": "正在读取 PBR 文件… 取消勾选即可停止。",
    "PBR unavailable. Retry or uncheck to download standard files.": "未能载入 PBR 文件。请重试，或取消勾选以下载标准版。",
    "PBR ready. The preview uses material factors.": "PBR 已就绪。预览仍按材质系数显示。",
    "PBR ready. This module uses material factors only.": "PBR 已就绪。此模块只使用材质系数，无需贴图。",
    "Preview uses material factors. Supported GLB exports keep embedded textures.": "预览只显示材质系数。导出支持的 GLB 时会保留内嵌贴图。",
    "Downloads paused.": "下载已暂停。",
    "Open files": "打开文件", "Dismiss": "关闭", "Reading geometry…": "正在读取几何数据…",
    "Drop the files here": "松开以载入文件", "Offline workspace": "离线工作区",
    "Inspect a local assembly": "检查本地总成", "Choose files": "选择文件",
    "Drop one PCF GLB here. Include its matching JSON to download individual parts.": "将一个 PCF GLB 拖到这里。附上配套的 JSON 后即可单独下载零件。",
    "Files stay on this device.": "文件只在本机读取。", "3D inspection": "三维检查", "Surface": "表面显示",
    "Material": "材质", "Clay": "素模", "Evidence": "依据", "Highlight": "标记选中件",
    "Toggle the selection highlight": "切换选中件的标记色与原色", "Assembly view": "总成视图",
    "Zoom in": "放大", "Zoom out": "缩小", "Fit visible parts": "框选全部可见件",
    "All parts are hidden.": "所有零件均已隐藏。", "Show all": "全部显示", "visible": "可见",
    "WebGL 2 is unavailable. Select a part for six still views. Add its matching JSON for mesh downloads.": "当前无法使用 WebGL 2。选择一个零件即可查看六个方向的静态图。配套 JSON 可用于下载网格。",
    "Single part · CPU": "单件全貌 · CPU", "Part study": "单件视图", "Shared scale": "统一标尺",
    "↓ Six views": "↓ 六视图", "Save six views of the whole part as a PNG": "保存整件的六个视图至 PNG 文件",
    "No still view for this part.": "此件暂无静态预览。", "Could not save the views.": "无法保存六视图。",
    "Arrow keys orbit. Shift and arrow keys pan. Plus and minus zoom. F fits the visible parts. Home resets the camera.": "方向键环绕，按住 Shift 平移，加减键缩放，F 框选可见件，Home 重置相机。",
    "Camera direction": "相机方向", "Front": "正面", "Back": "背面", "Left": "左侧", "Right": "右侧",
    "Top": "俯视", "Oblique": "斜视", "Reset camera": "重置相机", "Reset": "重置",
    "Click to select · Drag to orbit · Shift + drag to pan · Scroll to zoom": "单击选中 · 拖动环绕 · Shift 加拖动平移 · 滚轮缩放",
    "Tap to select · Drag to orbit · Two fingers to pan or zoom": "轻点选中 · 拖动环绕 · 双指平移或缩放",
    "Parts": "零件", "Details": "详情", "Search ID, material or source": "查找 ID、材质或来源",
    "Inspect a cross section": "检查剖面", "Section": "剖切", "Cut axis": "剖切轴",
    "Plane coordinate in metres": "平面坐标，单位为米", "Reverse the retained side": "切换保留的一侧",
    "Flip": "反向", "Centre": "居中", "Centre on the selected part or visible bounds": "以选中零件或可见范围的包围盒为中心",
    "Draw section": "绘制剖面", "Move the cutting plane": "移动剖切面",
    "glTF · Y up · Exports keep whole parts.": "glTF 坐标，Y 轴向上。零件导出保留完整网格。",
    "Close drawing": "关闭图纸", "Section drawing": "剖面线图", "Intersection lines of visible triangles": "可见零件与平面的交线",
    "Parts intersecting the plane": "经过剖切面的零件", "Inspect part": "查看该零件", "Enlarge": "放大图纸",
    "Download the line drawing": "下载矢量线图", "Download the line coordinates": "下载剖面坐标",
    "active": "未隐藏", "parts": "件", "segments": "段",
    "Enter a coordinate within the displayed range.": "请在标注范围内输入坐标。",
    "No lines at this level. Move the plane or show more parts.": "此位置没有交线。可移动剖面或显示更多零件。",
    "Unable to draw the section. Try isolating a smaller branch.": "无法绘制剖面。请先单独显示较小的分支。",
    "All parts hidden.": "已隐藏全部零件。",
    "Combine": "组合", "Choose parts": "组合零件", "Selected parts": "已选件数",
    "Make a selection across branches": "跨分支选择和下载零件", "Close without applying": "放弃选择并关闭",
    "Clear": "清空", "All": "全选", "From view": "按当前视图", "Checked only": "只看已选",
    "Filter parts": "筛选零件", "Search parts or use =ID for an exact match": "搜索零件或输入 =ID 精确匹配",
    "Matching parts": "匹配零件", "Add matches": "选中匹配项", "Remove matches": "取消匹配项",
    "Next page": "下一页", "Previous page": "上一页",
    "Show checked": "仅显示已选", "Could not export this set.": "无法导出这组零件。",
    "Whole meshes in this file’s coordinates. The section plane affects only the view.": "按当前文件坐标导出完整零件。剖切只影响视图。",
    "Add JSON to export.": "附加 JSON 后可导出。", "Download checked parts as GLB": "下载所选组合 GLB",
    "Download checked parts as JSON": "下载所选组合 JSON",
    "Search parts": "查找零件", "No matching parts.": "未找到匹配零件。", "Clear selection": "取消选择",
    "Visible only": "只列可见件", "List visible parts only": "零件表只列出三维视图中可见的零件",
    "Subassembly": "子装配", "Subassembly root": "选择子装配根节点", "Save branch": "下载分支",
    "Isolate branch": "仅看分支", "Hide branch": "隐藏分支", "Show branch": "显示分支",
    "Download the branch as GLB": "下载分支 GLB", "Download the branch as JSON": "下载分支 JSON",
    "Includes all descendants in this file, even hidden parts.": "包含当前文件内的所有下级零件，也包括已经隐藏的零件。",
    "Could not save this branch.": "无法下载这个分支。",
    "Isolate": "仅看此件", "Hide": "隐藏", "Show": "显示", "Catalogue": "目录",
    "Select a part in the list or the view to inspect it.": "从列表或视图中选择一个零件，查看详情。",
    "glTF coordinates in metres, Y up": "glTF 坐标，单位为米，Y 轴向上",
    "Min": "最小", "Max": "最大", "Size": "尺寸", "Save part": "下载单件",
    "Download this part as GLB": "下载单件 GLB", "Download this part as JSON": "下载单件 JSON",
    "Add the matching JSON to save individual parts.": "添加配套 JSON 后即可下载单件。", "Add JSON": "添加 JSON",
    "Selected part": "选中零件", "Parent": "父节点", "Role": "用途", "Triangles": "三角面",
    "Materials": "材质", "Source": "来源", "Hidden": "已隐藏", "Film": "电影", "Production": "制作资料",
    "Product": "商品", "Inferred": "推断", "Example": "示例", "Design": "设计", "Unknown": "未知",
    "Could not load the assembly.": "无法载入总成。", "Could not save this part.": "无法下载此件。",
    "Select one GLB and optionally one JSON.": "请选择一个 GLB，可随附一个 JSON。",
    "The JSON does not match this PCF assembly.": "JSON 与当前 PCF 总成不匹配。",
    "Optional. This export reads the entire textured assembly once.": "可选。带贴图导出会临时读取整台机甲的贴图版。",
    "Invalid assembly key.": "装配编号无效。",
    "This part ID is absent from the current unit.": "当前单元没有这个零件 ID。",
    "The extractor only supports individual mesh parts.": "导出工具只支持独立网格零件。"
  };
  const t = label => chinese && Object.hasOwn(zh, label) ? zh[label] : label;
  if (chinese) {
    document.title = t("Assembly inspector") + " · PCF";
    for (const el of all("[data-ui]")) el.textContent = t(el.textContent);
    for (const attr of ["title", "aria-label", "placeholder"]) {
      for (const el of all("[" + attr + "]")) el.setAttribute(attr, t(el.getAttribute(attr)));
    }
    $("other").lang = "en";
    $("other").textContent = "English";
  }

  const library = globalThis.PCFLibrary;
  const canvas = $("canvas"), list = $("list"), query = $("query");
  const viewer = globalThis.PCFRenderer.create(canvas);
  const integer = new Intl.NumberFormat(chinese ? "zh-CN" : "en");
  const colours = new Map([
    ["film", "#58c8e8"], ["production", "#8d9deb"], ["product", "#4ec2aa"],
    ["inferred", "#e7a464"], ["example", "#80aeca"], ["design", "#b992d6"],
    ["unknown", "#8999a6"]
  ]);
  const evidence = key => colours.has(key) ? key : "unknown";
  const label = key => t(key[0].toUpperCase() + key.slice(1));
  const press = (el, value) => el.setAttribute("aria-pressed", String(value));
  const hidden = new Set();
  let current, selected = null, only = false, mark = true, finish = "material";
  let request = 0, cached = null, focusItem = null;
  const textured = $("pbr-export");
  let pbr = null, composite = null, extraOption = null;

  function add(container, tag, value) {
    const el = document.createElement(tag);
    el.textContent = value;
    container.append(el);
    return el;
  }

  function notice(message, error) {
    $("message").textContent = t(message) + (error?.message ? " " + error.message : "");
    $("notice").hidden = !message;
  }
  $("dismiss").onclick = () => notice("");

  function panel(name) {
    $("panel").dataset.panel = name;
    for (const button of all("#tabs button")) press(button, button.dataset.panel === name);
    if (name === "parts" && selected) revealRow(current.index.get(selected).button);
  }
  for (const button of all("#tabs button")) button.onclick = () => panel(button.dataset.panel);

  const sheet = globalThis.PCFSheet.create({
    viewer, t, notice, sendFile, evidence: key => label(evidence(key)),
  });
  const partRow = () => selected ? current.index.get(selected).row : null;
  $("sheet").onclick = () => sheet.save(partRow());
  function available() {
    $("workspace").classList.toggle("no-webgl", !viewer.available);
    let face = document.querySelector('[data-view][aria-pressed="true"]');
    if (!face && !viewer.available) {
      face = document.querySelector('[data-view="quarter"]');
      press(face, true);
    }
    sheet.show(partRow(), face?.dataset.view || "quarter");
  }
  function resize() {
    if (!current) return;
    viewer.resize();
    available();
  }
  if (globalThis.ResizeObserver) new ResizeObserver(resize).observe($("surface"));
  window.addEventListener("resize", resize);
  canvas.addEventListener("webglcontextlost", available);
  canvas.addEventListener("webglcontextrestored", resize);
  window.addEventListener("pagehide", event => { if (!event.persisted) viewer.dispose(); });

  const plane = globalThis.PCFPlane.create({
    viewer, t, select, redraw: () => draw(), resize, format: integer.format,
  });
  const choice = $("branch-choice");
  let members = [], visibleList = false;
  function branchButton() {
    const off = members.every(id => hidden.has(id));
    $("branch-hide").textContent = t(off ? "Show branch" : "Hide branch");
  }
  function branch() {
    members = choice.value ? viewer.members(choice.value) : [];
    $("branch-name").textContent = choice.value;
    $("branch-name").title = choice.title = choice.value;
    branchButton();
  }
  choice.onchange = branch;
  $("branch").ontoggle = () => {
    if ($("branch").open && !$("branch").hidden) $("branch").scrollIntoView({block:"nearest"});
    if (selected) revealRow(current.index.get(selected).button);
  };
  function branchChoices() {
    const entries = selected ? viewer.branches(selected) : [];
    const previous = choice.value;
    $("branch").hidden = !entries.length;
    $("branch-files").hidden = !current.manifest;
    choice.replaceChildren();
    for (const {id,count} of entries) {
      const unit = chinese ? "件" : count === 1 ? "part" : "parts";
      const text = integer.format(count) + " " + unit + " · " + id;
      const option = add(choice, "option", text);
      option.value = id;
      if (id === previous) option.selected = true;
    }
    branch();
  }
  function visibility(id) {
    const el = current.index.get(id).button;
    const muted = hidden.has(id);
    el.classList.toggle("muted", muted);
    el.title = id + (muted ? " · " + t("Hidden") : "");
    el.setAttribute("aria-label", el.title);
  }

  function draw(fit = false) {
    const count = only ? 1 : current.index.size - hidden.size;
    const section = plane.refresh(current.rows, selected, only, hidden);
    viewer.show({selected, only, hidden: [...hidden], finish, mark, section});
    if (fit && count) viewer.fit();
    available();
    $("blank").hidden = !!count || !viewer.available;
    $("legend").hidden = finish !== "evidence";
    $("visible").textContent = integer.format(count) + " / " + integer.format(current.index.size) + " " + t(section ? "active" : "visible");
    list.classList.toggle("solo", only);
    for (const el of all("[data-restore]")) el.disabled = !only && !hidden.size;
    press($("isolate"), only);
    $("hide").textContent = t(hidden.has(selected) ? "Show" : "Hide");
    if (selected) visibility(selected);
    branchButton();
    const filtered = Boolean(only || hidden.size);
    $("listed").hidden = !filtered;
    if (visibleList) {
      visibleList = filtered;
      search();
    }
    press($("listed"), visibleList);
    if (selected) revealRow(current.index.get(selected).button);
  }

  function metres(number) {
    if (!number) return "0";
    if (Math.abs(number) < .0001 || Math.abs(number) >= 1e5) return number.toExponential(2);
    return number.toFixed(Math.abs(number) < .1 ? 5 : 3);
  }

  function details() {
    const row = selected ? current.index.get(selected).row : current.total;
    const unit = current.unit;
    $("scope").textContent = t(selected ? "Selected part" : "Assembly");
    $("identity").textContent = selected || current.title;
    $("clear").hidden = $("actions").hidden = !selected;
    $("prompt").hidden = !!selected;
    $("catalog").hidden = !(selected && unit?.catalog);
    if (!$("catalog").hidden) $("catalog").href = unit.catalog + "#part=" + encodeURIComponent(selected);
    $("exports").hidden = !selected || !current.manifest;
    $("pair").hidden = !!library || !!current.manifest;
    branchChoices();
    const facts = $("facts");
    facts.replaceChildren();
    function field(name, value) {
      add(facts, "dt", t(name));
      add(facts, "dd", value || "—");
    }
    if (selected) {
      field("Evidence", label(evidence(row.evidence)));
      if (row.role) field("Role", row.role);
      if (row.parent) field("Parent", row.parent);
    }
    field("Triangles", integer.format(row.triangles));
    field("Materials", selected ? row.materials.join(", ") : integer.format(row.materials.size));
    if (selected) field("Source", row.source);
    $("axes").replaceChildren();
    const [lo, hi] = row.bounds;
    for (let i = 0; i < 3; i++) {
      const tr = add($("axes"), "tr", "");
      add(tr, "th", "XYZ"[i]).scope = "row";
      for (const v of [lo[i], hi[i], hi[i] - lo[i]]) add(tr, "td", metres(v));
    }
    $("info").scrollTop = 0;
  }

  function revealRow(el) {
    if (el.hidden || !list.clientHeight) return;
    if (el.offsetTop < list.scrollTop) list.scrollTop = el.offsetTop;
    const bottom = el.offsetTop + el.offsetHeight;
    if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
  }

  function rove(el) {
    if (focusItem) focusItem.tabIndex = -1;
    focusItem = el;
    if (el) el.tabIndex = 0;
  }
  function search() {
    const words = query.value.toLowerCase().trim().split(/\s+/);
    let n = 0, first;
    for (const entry of current.index.values()) {
      const id = entry.row.id;
      const visible = !hidden.has(id) && (!only || selected === id);
      const match = (!visibleList || visible) && words.every(w => entry.text.includes(w));
      entry.button.hidden = !match;
      if (match) {
        n++;
        first ||= entry.button;
      }
    }
    $("empty").hidden = !!n;
    $("count").textContent = integer.format(n);
    list.scrollTop = 0;
    const item = current.index.get(selected)?.button;
    rove(item && !item.hidden ? item : first);
  }
  $("listed").onclick = () => {
    visibleList = !visibleList;
    press($("listed"), visibleList);
    search();
    if (selected) revealRow(current.index.get(selected).button);
  };
  query.oninput = search;
  query.onkeydown = event => {
    if (event.isComposing) return;
    const first = list.querySelector("button:not([hidden])");
    if (event.key === "Enter" && first) {
      const id = query.value.trim();
      select(current.index.get(id)?.button.hidden === false ? id : first.dataset.id);
    } else if (event.key === "ArrowDown" && first) {
      event.preventDefault();
      first.focus();
    }
  };
  list.onclick = event => {
    const el = event.target.closest("button");
    if (el) select(el.dataset.id);
  };
  list.onkeydown = event => {
    const key = event.key;
    if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(key)) return;
    event.preventDefault();
    const items = Array.from(list.querySelectorAll("button:not([hidden])"));
    const at = items.indexOf(event.target);
    const next = key === "Home" ? items[0] : key === "End" ? items.at(-1)
      : items[at + (key === "ArrowDown" ? 1 : -1)];
    if (next) {
      rove(next);
      next.focus();
    }
  };

  function select(id, push = true) {
    if (id && !current.index.has(id)) {
      notice("This part ID is absent from the current unit.");
      id = null;
    }
    if (selected) press(current.index.get(selected).button, false);
    const fit = only;
    selected = id;
    cached = null;
    if (id) {
      hidden.delete(id);
      const item = current.index.get(id).button;
      if (item.hidden) {
        query.value = "";
        search();
      }
      press(item, true);
      rove(item);
      revealRow(item);
    } else {
      only = false;
    }
    panel(id ? "info" : "parts");
    details();
    draw(fit);
    if (library) address(!push);
  }

  $("clear").onclick = () => select(null);
  $("hide").onclick = () => {
    const fit = only || hidden.size === current.index.size;
    only = false;
    if (!hidden.delete(selected)) hidden.add(selected);
    draw(fit);
  };
  $("isolate").onclick = () => {
    hidden.delete(selected);
    only = !only;
    draw(true);
  };
  function applyVisibility(next) {
    only = false;
    for (const id of current.index.keys()) {
      if (hidden.has(id) === next.has(id)) continue;
      if (next.has(id)) hidden.add(id);
      else hidden.delete(id);
      visibility(id);
    }
    draw(true);
  }
  $("branch-only").onclick = () => {
    const keep = new Set(members);
    visibleList = true;
    query.value = "";
    applyVisibility(new Set([...current.index.keys()].filter(id => !keep.has(id))));
  };
  $("branch-hide").onclick = () => {
    const next = new Set(hidden);
    const show = members.every(id => hidden.has(id));
    for (const id of members) {
      if (show) next.delete(id);
      else next.add(id);
    }
    applyVisibility(next);
  };
  const combinations = globalThis.PCFSelection.create({
    t, format:integer.format, download,
    begin() {
      cached = null;
      const visible = [...current.index.keys()].filter(id => !hidden.has(id) && (!only || selected === id));
      return {index:current.index, visible, paired:!!current.manifest};
    },
    apply(ids) {
      const keep = new Set(ids);
      if (selected && !keep.has(selected)) select(null);
      query.value = "";
      visibleList = true;
      applyVisibility(new Set([...current.index.keys()].filter(id => !keep.has(id))));
      panel("parts");
    },
    extract(ids) {
      return globalThis.PCFExtract.visible(exportBytes(),current.manifest,ids);
    },
  });
  for (const button of all("[data-restore]")) button.onclick = () => applyVisibility(new Set());
  $("mark").onclick = () => { mark = !mark; press($("mark"), mark); draw(); };
  for (const button of all("[data-finish]")) button.onclick = () => {
    finish = button.dataset.finish;
    for (const el of all("[data-finish]")) press(el, button === el);
    draw();
  };

  // The pointer coordinates passed to the renderer are CSS pixels, including
  // on high-density screens. No part transforms or time-based motion are used.
  const pointers = new Map();
  let tap = null;
  function direction(name) {
    for (const el of all("[data-view]")) press(el, name === el.dataset.view);
    if (name) viewer.direction(name);
    if (!viewer.available) available();
  }
  function orbit(dx, dy) {
    viewer.orbit(dx, dy);
    direction(null);
  }
  for (const el of all("[data-view]")) el.onclick = () => direction(el.dataset.view);
  $("reset").onclick = () => direction("quarter");
  $("near").onclick = () => viewer.zoom(1.25);
  $("far").onclick = () => viewer.zoom(.8);
  $("fit").onclick = () => viewer.fit();
  canvas.oncontextmenu = event => event.preventDefault();
  canvas.onpointerdown = event => {
    if (event.button > 2) return;
    const {pointerId, clientX: x, clientY: y} = event;
    canvas.setPointerCapture(pointerId);
    const pan = event.button !== 0 || event.shiftKey;
    pointers.set(pointerId, {x, y, pan});
    tap = !pan && pointers.size === 1 ? {x, y} : null;
  };
  canvas.onpointermove = event => {
    const prev = pointers.get(event.pointerId);
    if (!prev) return;
    const x = event.clientX, y = event.clientY;
    if (tap && Math.hypot(tap.x-x, tap.y-y) < 4) return;
    tap = null;
    const dx = x-prev.x, dy = y-prev.y;
    if (pointers.size === 2) {
      const other = [...pointers.values()].find(p => p !== prev);
      const before = Math.hypot(prev.x-other.x, prev.y-other.y);
      const after = Math.hypot(x-other.x, y-other.y);
      if (before > 3 && after > 3) viewer.zoom(after/before);
      viewer.pan(dx/2, dy/2);
    } else if (pointers.size === 1) {
      if (prev.pan || event.shiftKey) viewer.pan(dx,dy);
      else orbit(dx,dy);
    }
    prev.x = x;
    prev.y = y;
  };
  canvas.onpointerup = event => {
    if (!pointers.delete(event.pointerId) || !tap) return;
    const bounds = canvas.getBoundingClientRect();
    if (Math.hypot(tap.x-event.clientX, tap.y-event.clientY) < 4) {
      select(viewer.pick(event.clientX-bounds.left, event.clientY-bounds.top));
    }
    tap = null;
  };
  canvas.onpointercancel = canvas.onlostpointercapture = event => {
    if (pointers.delete(event.pointerId)) tap = null;
  };
  canvas.addEventListener("wheel", event => {
    event.preventDefault();
    const units = [1,16,canvas.clientHeight][event.deltaMode] || 1;
    viewer.zoom(Math.exp(Math.max(-1, Math.min(1, -event.deltaY*units*.0016))));
  }, {passive: false});
  canvas.onkeydown = event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const key = event.key;
    if (key.startsWith("Arrow")) {
      const dx = key === "ArrowLeft" ? -24 : key === "ArrowRight" ? 24 : 0;
      const dy = key === "ArrowUp" ? -24 : key === "ArrowDown" ? 24 : 0;
      if (event.shiftKey) viewer.pan(dx,dy);
      else orbit(dx,dy);
    } else if (key === "+" || key === "=") viewer.zoom(1.25);
    else if (key === "-") viewer.zoom(.8);
    else if (key.toLowerCase() === "f") viewer.fit();
    else if (key === "Home") direction("quarter");
    else return;
    event.preventDefault();
  };
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !$("section-dialog").open && !$("selection-dialog").open &&
        selected && event.target !== query &&
        event.target !== $("unit") && event.target !== choice) {
      select(null);
    }
  });

  function manifestIndex(doc, rows) {
    if (!doc || doc.schema_version !== 1 || doc.basis !== "glTF" ||
        doc.units !== "m" || !Array.isArray(doc.parts)) return null;
    const parts = new Map();
    for (const item of doc.parts) {
      if (typeof item?.id !== "string" || !item.id || parts.has(item.id)) return null;
      if (item.kind === "batch") throw new Error(t("The extractor only supports individual mesh parts."));
      if (item.kind !== "part" && item.kind !== "group") return null;
      parts.set(item.id, item);
    }
    if (doc.parts.filter(p => p.kind === "part").length !== rows.length) return null;
    return rows.every(r => parts.get(r.id)?.kind === "part") ? parts : null;
  }

  // This precheck enables the download controls. PCFExtract does the
  // authoritative validation of geometry, hierarchy and installation records.
  function pair(manifest) {
    let parts;
    try {
      parts = manifestIndex(manifest, current.rows);
      if (!parts) notice("The JSON does not match this PCF assembly.");
    } catch (error) {
      notice(error.message);
    }
    combinations.close();
    current.manifest = parts ? manifest : null;
    cached = null;
  }

  // The viewer has already validated the GLB header. Read only its JSON
  // chunk for this hint, even when the file is outside the export profile.
  function hasImages(bytes) {
    const length = new DataView(bytes).getUint32(12, true);
    const text = new TextDecoder().decode(new Uint8Array(bytes, 20, length));
    if (!text.includes('"images"')) return false;
    const {images} = JSON.parse(text);
    return Array.isArray(images) && images.length > 0;
  }

  function offersPBR() {
    return typeof current?.readFinish === "function" ||
      (current?.unit?.finish === true && typeof library?.loadFinish === "function");
  }
  function exportBytes() {
    if (!current?.manifest || $("workspace").inert ||
        (pbr && (!pbr.bytes || pbr.key !== current.unit?.key))) {
      throw new Error(t("Downloads paused."));
    }
    return pbr ? pbr.bytes : current.bytes;
  }
  function exportControls() {
    const state = !pbr ? "off" : pbr.bytes ? "ready" : pbr.failed ? "error" : "loading";
    const paused = state === "loading" || state === "error";
    const status = t({
      off:current?.readFinish ? "Optional. This export reads the entire textured assembly once."
        : "Applies to GLB and JSON downloads. The preview and Blender file stay unchanged.",
      loading:"Loading PBR files… Uncheck to cancel.",
      error:"PBR unavailable. Retry or uncheck to download standard files.",
      ready:pbr?.mapped ? "PBR ready. The preview uses material factors."
        : "PBR ready. This module uses material factors only."
    }[state]);
    $("app").dataset.pbr = state;
    $("pbr-controls").hidden = !offersPBR();
    textured.checked = !!pbr;
    $("pbr-state").textContent = status;
    $("pbr-retry").hidden = state !== "error";
    $("selection-state").textContent = pbr ? status : "";
    // The dialog manages its own empty-selection buttons. Disable their
    // fieldset independently so users can still edit or apply a selection.
    $("selection-files").disabled = paused;
    for (const id of ["part-glb", "part-json", "branch-glb", "branch-json"]) {
      $(id).disabled = paused;
    }
    const unit = current?.unit;
    if (!unit) return;
    for (const type of ["glb", "json", "blend"]) {
      const link = $("whole-" + type);
      // A derived catalogue entry has no file URL. Its two downloads must
      // refer to the exact bytes and sidecar now open in the viewer.
      const inline = type !== "blend" && typeof unit.read === "function";
      link.hidden = !inline && !unit[type];
      if (inline || (type !== "blend" && pbr)) {
        // Drop the original URL even for middle-click and Save Link As.
        // Construct a Blob only for the file explicitly requested.
        link.removeAttribute("href");
        link.setAttribute("role", "button");
        link.setAttribute("aria-disabled", String(paused));
        link.tabIndex = paused ? -1 : 0;
      } else {
        link.removeAttribute("role");
        link.removeAttribute("aria-disabled");
        link.removeAttribute("tabindex");
        if (unit[type]) link.href = unit[type];
        else link.removeAttribute("href");
      }
    }
  }
  function clearExport() {
    cached = pbr = null;
    combinations.close();
  }
  async function changePBR() {
    if (!offersPBR() || $("workspace").inert) return;
    clearExport();
    const ticket = pbr = textured.checked ? {key:current.unit.key} : null;
    exportControls();
    if (!ticket) return;
    // A fresh token distinguishes retries, cancellation and returning to
    // the same unit. Neither the renderer nor the section tool sees this GLB.
    try {
      const bytes = current.readFinish ? await current.readFinish(() => ticket === pbr)
        : await library.loadFinish(ticket.key);
      if (pbr !== ticket) return;
      if (!current.manifest) throw new Error(t("The JSON does not match this PCF assembly."));
      ticket.mapped = globalThis.PCFExtract.inspect(bytes, current.manifest).mapped;
      ticket.bytes = bytes;
    } catch {
      if (pbr !== ticket) return;
      ticket.failed = true;
    }
    exportControls();
  }
  textured.onchange = changePBR;
  $("pbr-retry").onclick = changePBR;
  function inlinePair() {
    return !!pbr || typeof current?.unit?.read === "function";
  }
  for (const type of ["glb", "json"]) {
    const link = $("whole-" + type);
    link.onkeydown = event => {
      if (inlinePair() && (event.key === "Enter" || event.key === " ")) {
        event.preventDefault();
        link.click();
      }
    };
    link.onclick = event => {
      if (!inlinePair()) return;
      event.preventDefault();
      if ($("workspace").inert || !current.manifest || (pbr && !pbr.bytes)) return;
      download({glb:exportBytes(), manifest:current.manifest}, type, current.unit.key);
    };
  }

  function download(data, format, name) {
    exportBytes();
    const json = format === "json";
    const file = new Blob([json ? JSON.stringify(data.manifest, null, 2) + "\n" : data.glb],
      {type: json ? "application/json" : "model/gltf-binary"});
    sendFile(file, name + (pbr ? "-pbr" : "") + "." + format);
  }
  function sendFile(file, name) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = name;
    document.body.append(link);
    try { link.click(); }
    finally {
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    }
  }

  function save(format, subtree = false) {
    const id = subtree ? choice.value : selected;
    const mode = subtree ? "branch" : "one";
    try {
      notice("");
      // Keep only one export in memory. A selection can itself be the root
      // of a larger branch, so its ID alone cannot identify a cached pair.
      if (cached?.mode !== mode || cached.id !== id) {
        cached = null;
        cached = {mode, id, ...globalThis.PCFExtract[mode](exportBytes(), current.manifest, id)};
      }
      const name = (subtree ? "branch-" : "part-") + id.replace(/[^A-Za-z0-9_.-]+/g, "_").slice(0,160);
      download(cached,format,name);
    } catch (error) {
      notice(subtree ? "Could not save this branch." : "Could not save this part.", error);
    }
  }
  $("part-glb").onclick = () => save("glb");
  $("part-json").onclick = () => save("json");
  $("branch-glb").onclick = () => save("glb", true);
  $("branch-json").onclick = () => save("json", true);

  function open(bytes, manifest, title, unit, part) {
    const rows = viewer.load(bytes);
    plane.reset();
    combinations.close();
    const total = {materials: new Set(), triangles: 0, bounds: [Array(3).fill(Infinity), Array(3).fill(-Infinity)]};
    const index = new Map(), categories = new Set();
    const fragment = document.createDocumentFragment();
    for (const row of rows) {
      const key = evidence(row.evidence);
      categories.add(key);
      total.triangles += row.triangles;
      row.materials.forEach(name => total.materials.add(name));
      for (let i = 0; i < 3; i++) {
        total.bounds[0][i] = Math.min(total.bounds[0][i], row.bounds[0][i]);
        total.bounds[1][i] = Math.max(total.bounds[1][i], row.bounds[1][i]);
      }
      const button = add(fragment, "button", "");
      button.type = "button";
      button.tabIndex = -1;
      button.title = button.dataset.id = row.id;
      button.style.setProperty("--swatch", colours.get(key));
      press(button, false);
      add(button, "span", row.id);
      const text = [row.id, row.role, row.parent, row.source, row.evidence, label(key),
        ...row.materials].join(" ").toLowerCase();
      index.set(row.id, {row, text, button});
    }
    current = {bytes, manifest: null, title, unit, rows, index, total};
    if (manifest !== undefined) pair(manifest);
    choice.replaceChildren();
    $("branch").open = false;
    pointers.clear();
    tap = selected = null;
    hidden.clear();
    only = visibleList = false;
    query.value = "";
    list.replaceChildren(fragment);
    $("legend").replaceChildren();
    for (const [key, colour] of colours) {
      if (categories.has(key)) add($("legend"), "span", label(key)).style.setProperty("--swatch", colour);
    }
    $("welcome").hidden = true;
    $("workspace").hidden = false;
    $("local").hidden = !!library;
    $("filename").textContent = title;
    $("texture-note").hidden = !!unit || !hasImages(bytes);
    $("texture-note").textContent = $("texture-note").hidden ? "" :
      t("Preview uses material factors. Supported GLB exports keep embedded textures.");
    if (unit?.read && unit !== composite) {
      // Keep just the last recipe, never its loaded buffers. This also
      // permits switching back via the menu and browser history.
      extraOption?.remove();
      composite = unit;
      extraOption = add($("unit"), "option", unit.title);
      extraOption.value = unit.key;
    }
    if (unit) $("unit").value = unit.key;
    for (const el of all("[data-view]")) press(el, el.dataset.view === "quarter");
    search();
    resize();
    select(part || null, false);
  }

  function busy(value) {
    $("busy").hidden = !value;
    $("workspace").inert = value;
    $("whole").inert = value || !current?.unit;
    $("other").inert = value;
    if (value) $("pbr-controls").hidden = true;
    else exportControls();
  }

  async function load(read, unit = null, part = null) {
    const ticket = ++request;
    clearExport();
    notice("");
    busy(true);
    try {
      // A derived reader can skip expensive extraction if a newer request
      // superseded it while waiting for a shared source file.
      const data = await read(() => ticket === request);
      if (ticket !== request) return;
      if (data.glb) open(data.glb, data.manifest, unit ? unit.title : data.title, unit, part);
      else {
        pair(data.manifest);
        details();
      }
      // Replacing either input ends the example session. In particular a
      // newly attached sidecar must not be offered as the supplied original.
      current.readFinish = data.readFinish;
      current.example = data.example;
      $("example-files").hidden = !current.example;
    } catch (error) {
      if (ticket !== request) return;
      notice("Could not load the assembly.", error);
      if (current?.unit) {
        $("unit").value = current.unit.key;
        address(true);
      } else if (library) $("unit").selectedIndex = -1;
    } finally {
      if (ticket === request) busy(false);
    }
  }

  function example() {
    const decode = lines => Uint8Array.from(atob(lines.join("")), c => c.charCodeAt(0));
    const glb = decode(globalThis.PCFCover.glb);
    const json = decode(globalThis.PCFCover.json);
    const manifest = JSON.parse(new TextDecoder("utf-8", {fatal:true}).decode(json));
    return {glb:glb.buffer, manifest, title:"Inspection cover · CC BY-NC 4.0", example:{glb,json}};
  }
  for (const ext of ["glb", "json"]) $("example-" + ext).onclick = () => {
    if (!current?.example || $("workspace").inert) return;
    const type = ext === "json" ? "application/json" : "model/gltf-binary";
    sendFile(new Blob([current.example[ext]], {type}), "installed." + ext);
  };

  function files(input) {
    const glb = input.filter(f => /\.glb$/i.test(f.name));
    const json = input.filter(f => /\.json$/i.test(f.name));
    if (glb.length > 1 || json.length > 1 || glb.length + json.length !== input.length ||
        (!glb.length && (!current || !json.length))) {
      notice("Select one GLB and optionally one JSON.");
      return;
    }
    load(async () => {
      const bytes = await glb[0]?.arrayBuffer();
      let manifest;
      if (json.length) {
        const text = await json[0].text();
        try { manifest = JSON.parse(text.replace(/^\uFEFF/, "")); }
        catch { manifest = null; }
      }
      return {glb: bytes, manifest, title: glb[0]?.name};
    });
  }
  function choose(accept) {
    const input = $("files");
    input.accept = accept;
    input.multiple = accept.includes(",");
    input.value = "";
    input.click();
  }
  for (const button of all("[data-open]")) button.onclick = () => choose(".glb,.json");
  $("attach").onclick = () => choose(".json");
  $("files").onchange = event => files([...event.target.files]);
  document.addEventListener("dragover", event => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = library ? "none" : "copy";
    $("drop").hidden = !!library;
  });
  document.addEventListener("dragleave", event => {
    if (!event.relatedTarget) $("drop").hidden = true;
  });
  document.addEventListener("drop", event => {
    event.preventDefault();
    $("drop").hidden = true;
    if (!library) files([...event.dataTransfer.files]);
  });

  function address(replace) {
    let hash = "#unit=" + encodeURIComponent(current.unit.key);
    if (selected) hash += "&part=" + encodeURIComponent(selected);
    if (library.other) $("other").href = library.other.split("#")[0] + hash;
    if (location.hash === hash) return;
    if (!replace) location.hash = hash;
    else {
      try { history.replaceState(null, "", hash); }
      catch { location.replace(hash); }
    }
  }
  function route() {
    const params = new URLSearchParams(location.hash.slice(1));
    const key = params.get("unit");
    let unit = library.units.find(u => u.key === key);
    if (key !== null && typeof library.derive === "function") {
      try {
        if (params.getAll("unit").length !== 1) throw new Error(t("Invalid assembly key."));
        if (!unit) unit = composite?.key === key ? composite : library.derive(key);
        if (!unit || unit.key !== key || !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,155}$/.test(key)) {
          throw new Error(t("Invalid assembly key."));
        }
      } catch (error) {
        load(() => { throw error; });
        return;
      }
    }
    unit ??= library.units[0];
    const part = params.get("part") || null;
    if (unit !== current?.unit) {
      $("unit").value = unit.key;
      load(valid => unit.read ? unit.read(valid) : library.load(unit.key), unit, part);
    } else {
      // A back navigation can supersede an in-flight read of a different unit.
      ++request;
      busy(false);
      $("unit").value = unit.key;
      if (part !== selected) {
        combinations.close();
        select(part, false);
      }
      else address(true);
    }
  }
  if (library) {
    $("library").hidden = $("links").hidden = false;
    $("home").hidden = !library.home;
    $("other").hidden = !library.other;
    if (library.home) $("home").href = library.home;
    for (const unit of library.units) add($("unit"), "option", unit.title).value = unit.key;
    $("unit").onchange = () => { location.hash = "#unit=" + encodeURIComponent($("unit").value); };
    window.addEventListener("hashchange", route);
    route();
  } else {
    $("welcome").hidden = false;
    if (globalThis.PCFCover) {
      $("example").hidden = $("example-credit").hidden = false;
      $("example").onclick = () => load(example);
    }
  }
})();
