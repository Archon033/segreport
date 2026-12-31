# 报告视觉规范（v0.3.3）

segreport 的 HTML 报告从 v0.2.0 起采用**论文 / 技术报告**版式。这份文档写给以后改模板的人：先看方向和禁用清单，再动手。

## 为什么改

v0.1 的模板是深色到青绿的渐变页头、胶囊徽章、圆角卡片加阴影、四张同款卡片图，读起来像通用产品宣传页。用 Impeccable 检测 v0.1 输出时，2D 与 3D 报告各有 7 条发现，其中 4 条是文字对比度不足，另有表格贴边、侧边强调条、破折号过密。它的问题不在配色本身，而在版式语法不像评测文档：读者要先过滤掉装饰，才能找到数字。

## 方向

- **单栏文档**：正文最宽约 1000 px，居中；窄屏自动收窄为单列。
- **纸与墨**：微暖纸色底，深墨字，细线分隔；不用阴影、渐变、圆角卡片和悬浮感。
- **衬线正文**：标题与正文用 Georgia / Palatino 系，中文回退到宋体；数字用 `tabular-nums` 对齐。元数据标签、表头用无衬线小字。
- **一个强调色**：暗红只出现在章节号上；图表用低饱和墨蓝、赭石、墨绿、暗红，选色克制。强调色不做大面积底色。
- **编号可引用**：章节 1–6，图表 `Figure N` / `图 N` 连续编号；图注在图下，表题在表上（表格用表头说明列义）。

v0.2.1 进一步细化了以下规则：

- **单报告六节**：摘要、图表、最差案例、逐例指标、方法与口径、限制。方法一节以复现命令结尾，限制独立成节。
- **图表**：柱顶数值标在误差棒上沿之上并保留顶部留白；每张内联 SVG 的内部 id 带逐图唯一前缀，根节点带 `role="img"` 与本地化的 `aria-label`，图注与可读名称一致。
- **compare 摘要表**：两级分组表头。指标、配对案例数各自跨两行；基线 A、候选 B；配对差 Δ(B−A) 分为均值 / 95% CI；胜负分为 B 更好 / A 更好 / 持平；未定义分为仅 A / 仅 B / 均未定义。组间以细竖线分隔，数据列和顺序不变。
- **窄屏与打印**：宽表在窄屏于容器内横向滚动，摘要表首列保持可见，滚动容器可聚焦并有本地化名称；打印时取消固定列，表头跨页重复，表格行不跨页拆开。

## 设计 token

| 用途 | 值 |
| --- | --- |
| 纸色 `--paper` | `#fbfaf7` |
| 墨色（标题）`--ink` | `#1c1917` |
| 正文 `--body` | `#292524` |
| 次要文字 `--muted` | `#57534e` |
| 分隔线 `--rule` / `--hair` | `#d6d3d1` / `#e7e2d9` |
| 强调 `--accent` | `#8a2f1f` |
| 提示底色 `--tint` | `#f4eee2` |
| 代码底色 `--code` | `#f0ebe1` |
| 正文字体 | `Georgia, "Times New Roman", "Songti SC", "SimSun", "Noto Serif CJK SC", serif` |
| 元信息 / 表头字体 | `"Helvetica Neue", Arial, "Microsoft YaHei", sans-serif` |
| 等宽字体 | `Consolas, "Liberation Mono", Menlo, "Courier New", monospace` |

图表颜色（`src/segreport/report/charts.py`）：DSC `#1f3a5f`、IoU `#5b84a8`、Precision `#3f6b4f`、Recall `#7fa08a`、HD95 `#8a2f1f`、ASD `#c08552`。图表字体为衬线、以路径嵌入 SVG（不依赖查看方字体），背景透明，轴线细、去掉上/右边框、只有浅灰横向网格。

## 禁用清单

`tests/test_report_style.py` 会对中英文报告和 demo 输出做自动检查，以下字符串不得出现在报告 HTML 中（大小写不敏感）：

- `linear-gradient`、`box-shadow`、`border-radius`、`backdrop-filter`：不用渐变、阴影、圆角卡片、毛玻璃。
- `<script`、`<link`、`<iframe`、`src="http`、`href="http`：报告自包含、无脚本、无外部资源。
- 胶囊徽章、全大写小标题压在标题上方（kicker）、同款卡片网格。
- 大面积高饱和色或彩虹色板；图表不使用 matplotlib 默认色环或青绿+紫组合。

必须保留：`@media print` 与 `@page { size: A4; margin: 16mm 16mm 18mm; }` 打印规则；语义化章节标题与中英文图注；`<pre><code>` 复现命令可换行。

## 原生 DOCX / PDF 导出（v0.3.0）

原生导出是同一份报告视图的另一种排版载体，不是重新设计，也不是 HTML 的逐像素复制品。生成器为 `report/export_docx.py` 与 `report/export_pdf.py`，内容由后端无关的 `report/export_model.py` 提供；数字、文字与图表都来自 HTML 已经使用的同一份 view。

- **共享版式语言**：延续「纸与墨」：标题深墨 `#1c1917`、正文深暖灰、章节编号暗红 `#8a2f1f`、细线分隔；不用阴影、渐变、圆角卡片或彩色大底。提示框浅暖底 `#f4eee2`、复现命令浅米底 `#f0ebe1` 加细边框。原生文件只使用白底/浅底，不做整页纸色铺底。
- **结构一致**：单报告六节（摘要、图表、最差案例、逐例指标、方法与口径、限制），compare 四节（配对摘要、退化画廊、逐例配对、方法/限制/复现）。DOCX 用真正的 Title / Heading 1 / Heading 2 样式；PDF 用对应的字号层级。
- **页面**：A4。标题、元数据、摘要、图表、画廊与叙述纵向；宽表（单报告逐例指标、compare 摘要与逐例配对）放在真正的横向页。DOCX 用 landscape section，PDF 用 landscape page template；横纵切换不能留空白页。页脚含生成说明与页码。
- **表格**：原生表格，不是图片。表头加粗、浅暖底或上下细线，跨页时重复表头，数据行不跨页拆开。数字列右对齐，文本列左对齐并可换行；12 列 compare 摘要与 14 列逐例表必须在横向页完整可见，不截断数字。DOCX 表格可继续在 Word 中编辑。自 v0.3.3 起，小结表的全部行与其后紧随的注释在 Word 中作为同一分页单元；对比摘要最后的说明留在横向节内，不被单独推到空白纵向页。大型逐例表仍可跨页并重复表头。这些规则经 Microsoft Word 2021 真实导出复查。PDF 摘要中每个标签的标题、指标表与紧随的说明是一组，放不下时整组移动，不能让说明单独落页；紧接着对比摘要表的说明同样如此（v0.3.1）。
- **图**：图表与叠加图作为自包含 PNG 嵌入，保持长宽比，不拉伸。每个图有本地化图注 `Figure N` / `图 N`（全文档连续编号）或 `Table` 以外不加装饰。DOCX 内嵌图片带替代文本（`docPr descr`）；compare 的退化画廊将 A/B 两张图并排。HTML 仍保留内联 SVG 与 base64 PNG；原生导出单独把图表渲染为 PNG。
- **文字**：DOCX 正文西文 Georgia、中文 East Asian 字体 SimSun（宋体）；表头/元数据可用无衬线；命令用等宽 Consolas，并允许长命令换行。DOCX 存储 Unicode、不嵌入字体。PDF 英文用 matplotlib 自带 DejaVu Serif（粗体/斜体）及等宽 DejaVu Sans Mono；中文 PDF 需要一个支持中文的 TrueType 字体：自动探测 Windows DengXian、Linux Droid Sans Fallback 等常见字体，或由 `--pdf-font PATH` 指定。字体以子集嵌入；可见字符缺字形时明确报错，不静默输出方框。中文正文在 PDF 中按 CJK 规则断行。
- **不宣称的事**：DOCX 不做字体嵌入，最终字形由 Word 决定；PDF 不是 tagged PDF，未做无障碍认证；二者都不保证与 HTML 分页、颜色、间距逐像素相同。原生导出失败时不留半成品，也不改变 HTML/CSV/JSON。

## 改完怎么验

在仓库根目录（下面的工具是一次性调用，不需要装进项目依赖）：

```bash
# 1. 重新生成示例与测试
pytest
segreport demo --out demo_out --lang zh

# 2. Impeccable 确定性规则检测（退出码 0 = 无发现，2 = 有发现，1 = 扫描失败）
npx -y impeccable detect demo_out/report_2d.html --json
npx -y impeccable detect demo_out/report_3d.html

# 3. 全页截图：桌面 1280、手机 390，用肉眼看一遍
npx -y playwright@latest screenshot --full-page --viewport-size=1280,900 "file:///$(pwd)/demo_out/report_2d.html" .review/after_2d.png
npx -y playwright@latest screenshot --full-page --viewport-size=390,844 "file:///$(pwd)/demo_out/report_2d.html" .review/after_2d_mobile.png
```

Windows 上 `file:///path/to/segreport/.review/report_2d.html` 这种写法即可；如果临时目录权限异常，设置 `TMP` / `TEMP` / `MPLCONFIGDIR` 到可写目录。`.review/` 是本地检查目录，不进版本库。

截图重点看三处：页头信息是否齐全、图表标签是否被遮挡、390 px 宽时是否出现整页横向溢出（表格在自己的容器内滚动是允许的）。

## 已知残留与说明

- Impeccable 的 `em-dash-overuse` 为提示级规则，会把复现命令里的 `--gt`、`--pred` 等 CLI 选项计作 `--`。这些是命令语法，不是正文感叹式破折号；若出现该提示，先确认是否只来自 `<pre>` 内的命令。
- Impeccable 只覆盖通用网页反模式，不替代人眼：数字对齐、图注与图对应、中文断行仍需看截图。
- Playwright 下载浏览器与 Impeccable 缓存都在开发机本地，不属于运行时依赖；报告本身仍离线可看。
