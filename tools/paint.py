# SPDX-License-Identifier: MIT
"""Build a local UV workbench from a verified PCF paint GLB."""

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from pcf import paint_pack  # noqa: E402

ASSETS = ("paint.css", "paint-pack.js", "paint-raster.js", "paint-sheet.js", "paint-ui.js")


def page(
    *,
    zh=False,
    initial="",
    prefix="",
    catalogue="data/catalog.js",
    language=None,
    home="",
    inspect="",
    units=None,
    module_folder="",
    model="Paint.blend",
    powershell_host=False,
):
    """Render a static shell with optional links into a larger local catalogue."""

    def t(en, cn):
        return cn if zh else en

    def attr(value):
        return html.escape(str(value), quote=True)

    def action(key, label, title=None, *, mode="", disabled=False):
        extra = " disabled" if disabled else ""
        tooltip = f' title="{attr(title)}" aria-label="{attr(title)}"' if title else ""
        return f'<button type="button" id="{key}"{tooltip}{extra}{mode}>{label}</button>'

    def tools(key):
        return attr(prefix + key)

    def option(value, label):
        return f'<option value="{attr(value)}">{label}</option>'

    language = language or t("index.zh.html", "index.html")
    title = t("Paint templates", "涂装模板")
    back = f'<a href="{attr(home)}">{t("← Collection", "← 总览")}</a>' if home else ""
    directory = f' data-units="{attr(json.dumps(units, separators=(",", ":")))}"' if units else ""
    more = (
        f'<a hidden id="installed" data-url="{attr(inspect)}"{directory}>{t("Locate in module ↗", "在模块中定位 ↗")}</a>'
        if inspect
        else ""
    )
    downloads = (
        f'<div class="mini" id="modules" data-path="{attr(module_folder)}" hidden>'
        f'<p>{t("Paint module", "带 UV 模块")} <b id="partUnit"></b></p>'
        '<a id="partNative" download>Blender ↓</a> <a id="partGlb" download>GLB ↓</a> '
        '<a id="partSide" download>JSON ↓</a></div>'
        if module_folder and units
        else ""
    )
    option_module = (
        f'<label class="mode"><input id="light" type="checkbox">'
        f"{t('Apply to the smaller module only', '只在小型模块内应用涂装')}</label>"
        if downloads
        else ""
    )
    views = (
        ("quarter", "Three-quarter", "斜前方"),
        ("front", "Front", "正面"),
        ("back", "Rear", "背面"),
        ("left", "From +X", "从 +X 看"),
        ("right", "From −X", "从 −X 看"),
        ("top", "Top", "俯视"),
        ("bottom", "Underneath", "仰视"),
        ("custom", "Free view", "自选方向"),
    )
    sizes = [512, 1024, 2048, 4096]
    square = t("Square textures only. Up to 4096 px.", "仅接受正方形图像，最长边为 4096 像素。")
    bake_label = t(
        "GLB + JSON · Bake the visible colours into the chosen part. Install the toolkit with its surface dependencies first.",
        "GLB + JSON · 将颜色烘焙到所选零件的贴图。请先安装带 surface 依赖的工具包。",
    )
    if powershell_host:
        bake_label = t(
            "GLB + JSON · Return to the PCF directory in the PowerShell window where $python points to your environment with NumPy and Pillow. Run both lines together.",
            "GLB + JSON · 回到之前的 PowerShell 窗口，确认 $python 指向装有 NumPy 和 Pillow 的环境。在 PCF 目录中一起运行以下两行。",
        )
    host = ' data-host="powershell"' if powershell_host else ""
    return f"""<!doctype html>
<html lang="{t("en", "zh-CN")}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark">
<title>{title} · PCF Rim</title>
<link rel="stylesheet" href="{tools("paint.css")}">
</head>
<body data-first="{attr(initial)}" data-file="{attr(model)}">
<header>
  <div class="brand"><svg viewBox="0 0 40 40" width="36" height="36" fill="none" aria-hidden="true">
    <path stroke="#99d9e9" stroke-width="1.5" d="M4 12L20 3l16 9v16l-16 9L4 28ZM4 12l16 9 16-9M20 21v16"/>
    <path fill="#edbb76" d="M9 12l11-6 11 6-11 6Z"/>
  </svg>
  <h1><span>PCF RIM <i>/</i> UV0</span>{title}</h1></div>
  <nav>{back}<a href="#use">{t("How to use", "使用方法")}</a>
    <a id="language" href="{attr(language)}" lang="{t("zh-CN", "en")}">{t("中文", "English")}</a></nav>
</header>
<main>
<noscript>{t("Enable local scripts to read the selected mesh.", "请启用本地脚本以读取所选网格。")}</noscript>
<div class="workspace">
  <aside class="parts" aria-label="{t("Part catalogue", "零件目录")}">
    <h2><span>{t("Parts", "按零件选择")}</span><output id="found"></output></h2>
    <label class="search">
      <span class="sr">{t("Filter by ID", "按编号查找")}</span>
      <input id="search" type="search" spellcheck="false" autocomplete="off" placeholder="{t("Find an ID…", "搜索零件编号…")}">
    </label>
    <div class="step">
      {action("prev", "←", t("Previous match", "上一个匹配件"))}
      <div class="paging"><span id="ordinal" aria-hidden="true"></span><select id="parts" aria-label="{t("Matching part IDs", "匹配的零件编号")}"></select></div>
      {action("next", "→", t("Next match", "下一个匹配件"))}
    </div>
    <div id="matches"></div>
    <div id="linked"></div>{more}{downloads}
  </aside>
  <div class="identity">
    <div><span class="kicker">{t("Installed part", "装配编号")}</span>
      <h2 id="uid" dir="ltr">…</h2></div>
    <div class="totals">
      <span><b id="faces">—</b>{t("triangles", "三角面")}</span>
      <span><b id="charts">—</b>{t("islands", "UV 岛")}</span>
      <span><b id="coverage">—</b>{t("coverage", "面积利用率")}</span>
    </div>
  </div>
  <section class="model panel" aria-labelledby="model-heading">
    <div class="bar">
      <h2 id="model-heading"><i>01</i> {t("Part", "零件")}</h2>
      <select id="view" aria-label="{t("Viewing direction", "观察方向")}">
        {"".join(option(code, t(en, cn)) for code, en, cn in views)}</select>
      <label><input id="checker" type="checkbox">{t("Checker", "棋盘格")}</label>
    </div>
    <div class="plate">
      <canvas id="object" width="540" height="540" tabindex="0" aria-label="{t("Part view. Rotate with the arrow keys or drag. Click a face to find its island.", "零件视图。用方向键或拖动查看，点击表面寻找对应 UV 岛。")}"></canvas>
      <span class="flag" id="slice" hidden></span>
      <span class="mark" id="angles"></span>
    </div>
    <div class="rack">
      {action("whole", t("Whole", "整体"), t("Return to the complete part", "恢复整个零件"))}
      {action("focus", t("Face detail", "查看小面"), t("Look squarely at the selected triangle", "沿选中三角面的法线查看"), disabled=True)}
      <span id="mat"></span>
    </div>
    <p class="hint">{t("Drag to look around. Pick a face to locate it on the sheet.", "拖动查看不同方向。点击表面，在展开图中定位。")}</p>
  </section>
  <section class="layout panel" aria-labelledby="layout-heading">
    <div class="bar">
      <h2 id="layout-heading"><i>02</i> {t("UV layout", "UV 展开")}</h2>
      <label><input type="checkbox" id="wire">{t("Triangles", "三角线")}</label>
      <label><input type="checkbox" id="base" checked>{t("Colour", "底色")}</label>
    </div>
    <div class="plate uv">
      <canvas id="layout" width="540" height="540" tabindex="0" aria-label="{t("UV layout. Click a triangle, pan by dragging or use the arrow keys.", "UV 展开图。点选三角面，拖动或按方向键平移。")}"></canvas>
      <span class="mark" id="scale"></span>
    </div>
    <div class="rack">
      {action("less", "−", t("Zoom out", "缩小"))}
      {action("more", "+", t("Zoom in", "放大"))}
      {action("fit", t("Fit", "全图"))}
      {action("patch", t("Frame island", "定位 UV 岛"), disabled=True)}
      <span id="where"></span>
    </div>
    <p class="hint">{t("Pick an island to face its surface. Drag to pan.", "点击 UV 岛，转向对应的表面。放大后可拖动。")}</p>
  </section>
  <div class="info">
    <div class="choose">
      <label for="island">{t("Island", "UV 岛")}</label>
      {action("before", "‹", t("Previous island", "上一个 UV 岛"))}
      <input id="island" type="number" min="1" value="" step="1" inputmode="numeric" placeholder="—">
      {action("after", "›", t("Next island", "下一个 UV 岛"))}
      <span id="fraction"></span>
      {action("deselect", t("Deselect", "取消选择"), disabled=True)}
    </div>
    <p id="status" role="status" aria-live="polite">{t("Opening the part list…", "正在打开零件目录…")}</p>
  </div>
</div>
<section class="press">
  <div>
    <h2><i>03</i> {t("Export a guide", "导出底稿")}</h2>
    <div class="actions">
      <select id="size" aria-label="{t("Texture size", "纹理尺寸")}">
        {"".join(option(n, str(n) + " px") for n in sizes)}</select>
      {action("svg", "SVG")}
      {action("png", t("Lines · PNG", "线稿 · PNG"))}
      {action("flat", t("Colour · PNG", "色块 · PNG"))}
    </div>
    <p>{t("The guides cover the entire part. Toggle Triangles above for a fine wire drawing.", "模板始终使用整张 UV 图。上面的“三角线”选项同时控制线稿细节。")}</p>
  </div>
  <div>
    <h2><i>04</i> {t("Preview your artwork", "试涂一层颜色")}</h2>
    <div class="actions">
      <input id="colour" type="color" value="#e79b39" aria-label="{t("Fill colour", "填充色")}">
      {action("fill", t("Fill island", "填充选区"), disabled=True)}
      {action("erase", t("Erase", "擦除"), disabled=True)}
      {action("undo", t("Undo", "撤销"), disabled=True)}
      {action("reset", t("Clear layer", "清空图层"), disabled=True)}
    </div>
    <div class="actions">
      <input type="file" id="art" accept="image/png" hidden>
      {action("load", t("Open PNG…", "打开 PNG…"))}
      {action("save", t("Save transparent PNG", "保存透明 PNG"), disabled=True)}
    </div>
    <p id="layer-state" aria-live="polite">{square}</p>
    <button type="button" id="kept" hidden>{t("I have the PNG", "我已收到 PNG 文件")}</button>
  </div>
</section>
<details id="use">
  <summary>{t("Apply the artwork to one installed part", "将涂装应用到单个已安装零件")}</summary>
  <ol>
    <li>{t("Use the SVG or PNG as a guide. Paint on a new transparent layer in an image editor. Preserve the full square, hide the guides and save your artwork as an sRGB PNG with alpha.", "导出 SVG 或 PNG，在图像编辑器中另建透明图层作画。保留整个正方形画布，隐藏模板，保存带透明通道的 sRGB PNG。")}</li>
    <li>{t("Open the PNG here to check alignment, or test a colour with Fill island. Save the layer and confirm you received the PNG before changing parts. Only the overlay is saved. The base, highlights and outlines stay in the preview.", "在这里打开 PNG 检查对位，也可以填充 UV 岛试色。换件前先保存覆盖层并确认收到 PNG。文件中不会混入底色、选区和线稿。")}</li>
    <li>{t("Place the PNG in a working copy of the PCF toolkit. Run either command below from there. Match the input paths to the UV0 copy and choose fresh output names.", "将 PNG 放入 PCF 工具目录的工作副本中，在该目录运行下面任一命令。原工程要与展开图配套，输出用新的文件名。")}</li>
  </ol>
  {option_module}
  <p>{t("Blender · This editable copy embeds the original PNG on one installation.", "Blender · 单独解除选中件的共享，并嵌入原 PNG。")}</p>
  <pre><code id="command"></code></pre>
  <p>{bake_label}</p>
  <pre><code id="bake"{host}></code></pre>
  <p>{t("This is a local colour preview. It approximates lighting and does not simulate the production shaders. Thin faces may cover less than a pixel. For detailed work use the vector paths or adjust the layout in Blender.", "页面用简化照明预览颜色。摄影棚的节点材质另存，细小的三角面可能不到一个像素。精细编辑可使用矢量路径，或在 Blender 中调整展开。")}</p>
</details>
</main>
<footer><span>PCF RIM <i>/</i> UV0</span><span id="origin"></span></footer>
<script src="{tools("paint-pack.js")}"></script>
<script src="{attr(catalogue)}"></script>
<script src="{tools("paint-raster.js")}"></script>
<script src="{tools("paint-sheet.js")}"></script>
<script src="{tools("paint-ui.js")}"></script>
</body>
</html>
"""


def command_model(glb):
    """Use a project-relative input for the copyable command when possible.

    Avoid publishing absolute paths or pasting shell expressions into an
    example. External files keep the generic example filenames.
    """
    candidate = Path(glb)
    if candidate.suffix == ".glb" and not candidate.is_absolute() and not candidate.drive:
        if all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._ -]*", part) for part in candidate.parts):
            return candidate.with_suffix(".blend").as_posix()
    return "Paint.blend"


def build(glb, out, *, initial=""):
    """Produce a dedicated folder. Existing destinations are never replaced."""
    glb, out = Path(glb), Path(out)
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a new workbench directory")
    out = out.absolute()
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".pcf-uv-", dir=out.parent) as temp:
        ready = Path(temp) / "workbench"
        ready.mkdir()
        data = ready / "data"
        stats = paint_pack.write(glb, data)
        if paint_pack.verify(glb, data) != stats:
            raise ValueError("The packaged mesh data changed")
        for asset in ASSETS:
            shutil.copyfile(HERE / asset, ready / asset)
        for name, zh in (("index.html", False), ("index.zh.html", True)):
            html_text = page(zh=zh, initial=initial, model=command_model(glb))
            (ready / name).write_text(html_text, encoding="utf8", newline="\n")
        if out.exists() or out.is_symlink():
            raise FileExistsError("Output directory already exists")
        ready.rename(out)
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path, help="Audited paint GLB")
    parser.add_argument("out", type=Path, help="New folder")
    parser.add_argument("--part", default="", help="Optional initial part ID")
    args = parser.parse_args(argv)
    try:
        stats = build(args.glb, args.out, initial=args.part)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"PCF_PAINT_BOOK {stats['entries']} placements in {args.out / 'index.html'}")


if __name__ == "__main__":
    main()
