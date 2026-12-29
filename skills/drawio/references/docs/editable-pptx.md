# 可编辑 PPTX 导出与逐页验收

[CDUTAKL 维护分支](https://github.com/CDUTAKL/drawio-skills) 在[李永航原项目](https://github.com/bahayonghang/drawio-skills)基础上维护。下面的 Python 工作流独立于 Node 的 postprocess 命令。建议依次保留原稿、参考 PNG、可编辑候选稿及验收记录。

## 准备原稿

- 每个 SVG 或 draw.io 页面生成一张 16∶9 幻灯片，按命令行文件顺序和原文件页序排列。SVG 需要有宽高为正数的 `viewBox`。
- 单页 `figure.svg` 使用同目录下的 `figure.png`。多页 `model.drawio` 从 1 开始依次提供 `model.p1.png`、`model.p2.png`。使用已核对的独立原图，画幅和裁剪都要与对应页一致。
- 安装 Python 3.10+ 及 python-pptx 1.x、fonttools、lxml、Pillow 9.1+。渲染验收还需要 NumPy、PyMuPDF 1.25+ 和支持 `soffice` 命令的 LibreOffice。检查目标电脑的中文、西文和数学字体。
- 在 `skills/drawio` 目录运行。第一条命令只生成可编辑草稿。第二条重新读取原稿并在全新目录内连续导出和验收，最多四轮。

```sh
python3 scripts/academic/editable_pptx.py working.pptx figure.svg model.drawio
python3 scripts/academic/pptx_loop.py new-review figure.svg model.drawio
```

## 支持范围

| 输入 | 实际处理 | 使用边界 |
| --- | --- | --- |
| SVG 文字 | 保留普通文字、尾文、字号、粗斜体、颜色和内联 `tspan` 的 `baseline-shift` | 上下标是可编辑字符，公式保留为文本。独立定位的 `tspan` 先拆成单独的文字对象 |
| SVG 位置 | 支持多层 `translate`、本地 `use` 及单个文字对象旋转 | 先展开组旋转、矩阵、斜切、裁剪、蒙版及外部样式 |
| SVG 连线 | 直线、折线和直线段路径，可将本地 `marker-start`、`marker-end` 的简单路径或多边形转换为可编辑轮廓 | 轮廓与线段可以分别移动。复杂箭头、路径中间标记、箭头裁剪和描边特效需要先展开 |
| SVG 曲线 | 单个开放的无填充实线贝塞尔路径，支持 C、S、Q、T 的绝对和相对命令及混排直段，二次曲线精确升阶后保存为原生三次控制点 | 需声明 `fill="none"`，使用平头和斜接。闭合、多个子路径、曲线上的箭头、虚线、椭圆弧等需先拆分或显式改绘 |
| draw.io | 读取压缩与未压缩页面、基本框体、显式折线、常见双端箭头和边的 `value` 标签，按弧长和偏移定位 | 子单元格形式的边标签须先改为边值。专用图模、自动路由、复杂嵌套、HTML 数学与图片需专门处理 |
| PowerPoint | 保留原生文字、形状、连线与矩阵色块。关闭对象和主题阴影 | 连接器分段独立，移动节点后须复核连线。渐变近似为两色，不能保证跨平台字体和抗锯齿完全相同 |

一个 SVG `path` 含多个子路径时，`marker-start` 只放在整条路径首个顶点，`marker-end` 只放在最后一个顶点。若各段都需要箭头，拆成多个独立路径。支持数字坐标的 `refX` 与 `refY`，包括 `refX="0"` 的外伸箭头。箭头必须为本地直线段轮廓，无裁剪、嵌套标记或特殊变换。自动居中框在端点外侧覆盖 23 像素，超出框的细节请另加局部框。

每个可见文本片段都应明确字族和字号，支持从父组、文字对象继承，或在 `tspan` 中指定。缺失时仍可导出可编辑工作稿，但自动验收只渲染一轮，报告 `fontWarnings` 中的源对象、页码和锚点，拒绝自动选版。请先核实原图所用字体，不要把转换器的默认 Arial 与 16 像素当作原图字体。

遇到不支持的输入时，先在副本中展开几何或改用明确支持的简单图形。转换成功仅表示文件可写入。仍需核对文本、颜色、端点和特效，尤其是没有独立检测框的细小区域。

## 文字和公式怎样验收

- `pptx_loop.py` 默认逐页读取源文字、各段实际继承到的字体属性、基线和锚点。按源字号和字宽估计固定文字框，对有基线偏移的 `tspan` 另设上标或下标框。坐标不跟随候选改动，无需额外提供 `.regions.json`。报告中 `T001` 表示本页文字对象，`object` 对应 SVG 标识、元素路径或 draw.io 单元格。
- 每个框单独执行 0.035 的有效像素 RGB 验收。另核对 PPT 原生文字和上、下标方向。PDF 非空白字符按内容、坐标和出现次数逐个匹配，同名文字按位置分配，不能复用。记录基线和字体，并在每个字符位置检查是否有可见对比。可见字符检查不代表已对位图做 OCR，也不等于每个字符像素一致。
- `evidence` 只表示文字证据。`matched` 仍需像素过线，`failed` 提示字符、位置或上下标错误，`manual` 表示尚无可靠判断。文字无法提取、位置歧义、未知中文字体或无可见对比时，查看 `manualReview` 和同框裁片，人工复核。
- 图表轴名可使用水平文字框旋转 +90° 或 −90°。脚本交叉检查源角度、PPT 原生角度、PDF 阅读方向、字符顺序、锚点和基线，按旋转后上方的方向判断上下标。大幅横向错位、任意斜角、原生竖排和方向不明的情形不能靠微调确认。查阅 `baselineAxis`、`sourceDirection`、`pdfDirections` 及 `axisCorrectionX`，并重看原图。
- 编号在每页内必须唯一。新生成的自由图元、曲线和独立箭头会刷新编号缓存。保存并重开时再次核对编号。排版轮次还锁定字符、对象顺序和全部非文字图元，移动一个箭头也会中止选版。若旧稿出现 `Duplicate shape ID`，请从对应源图重新导出，避免按重复编号修错对象。
- 大字号偏移时，依据实际 PDF 基线增加位置候选。LibreOffice 把上下标偏移截为整百分比时，仅在预测误差变小时试用邻近的整百分比。两者都须重新导出并按原框验收。脚本不会修改参考图，也不会把 PPT 原生文字换成轮廓或截图。
- 首轮优先校正基线。第二轮起，各页未移动的标签可以单独精调。如果仍有可确认文字内容但局部误差超限的对象，脚本最多安排两批 LibreOffice 试排。只调整原生文本框的位置、字号、字距和上下标偏移。首批位置调整不超过 1 个画布像素，字号调整不超过 0.5%。第二批为此前仍在移动的对象保留首次试排机会，并细调已改善但仍超限的对象。对单个文字段中汉字与英数字之间的一个空格，可按 PDF 实测额外间距调整原生字符间距，保留原空格和后续字符。即使额外间距导致字符越出原框，也只允许在已确认文字且有间距证据时试排，越框的原轮次仍判失败。报告中的 `mixedSpacing` 是 PDF 字符原点与空格右沿的测量值，不能单独用来判断最终间距是否达标。
- 试排只用于提议修改。每批最多临时生成 240 页、60,000 个对象，每个原始页面最多 48 种试排。已通过的标签、位置有歧义的重叠标签和无法匹配的文字不参与试排。超过预算的对象仍按原标准验收。每个标签的正文框和所有脚标框均不得退化，且至少一框改善才能合并。合并后的整套文稿须重新渲染、提取文字、逐框验收。原有四轮整套导出的上限保持不变。
- 查看 `typographyProbe` 了解候选参数和试排误差。查看 `labelRegressions` 确认回退对象和可恢复的原轮次。如果整套复验中任一已确认的文字框变差，该轮不能入选。回退后若文稿重复，尚未试排的标签可使用相同原稿的已核验证据继续试排。还有下一轮时仅把该对象恢复为前次已核验版本并重新导出。选版仍以整套最终 PDF 为准。小字号字体的替代、字形差异及抗锯齿可能导致局部指标持续超限，须在目标平台查明原因。
- 至少三个汉字组成的单一水平文字段会试排两档正负字距。每个间隔变化上限为 0.75 个画布像素或字号的 3%，取较小值。该组候选的整行累计变化最多 5 像素，不增加试排页数预算。原始汉字仍在同一段内，可直接编辑。
- 独立调用 `pptx_review.review` 核对含文字的幻灯片时，传入本次 `export` 返回的 `manifest`。单独传入一张 PDF 和一套图片无法验证原始文字对象。

## 判读结果

1. 脚本用独立的 LibreOffice 用户配置导出 PDF。按 1920 × 1080 画布居中比较，参考图按 96.5% 的可用范围缩放。仅在 LibreOffice 工作流中补偿实测的 58% 上下标二次缩小。其他版本和 PowerPoint 可能采用不同的字形度量。参考 PNG 与原画布比例不同时，以任一边计算另一边的理论像素数。两种差值中较小者不足 1 像素时按源比例统一定位，`referenceGeometry` 记录输入尺寸、差值、原框、实际比较框及偏移。超出舍入范围直接拒绝，请检查裁边。
2. 每页和每个可见子路径的首尾分别检查。每个端点独立取两个 46 × 46 像素框。一个沿线段内侧，另一个以端点为中心，同时覆盖向外延伸的箭头。靠页边时裁至画布。未声明箭头的端点同样检查，以发现漏画和多画。需要额外检查公式、分叉或局部标签时，在对应 PNG 旁添加 `figure.regions.json` 或 `model.p1.regions.json`。文件内容例如 `[[1171,517,1217,563]]`，每个框按左、上、右、下给出整数像素，右、下为开区间。
3. 根据源线段对转角、三向接触和长直段中部加查局部框。报告中的 `L001` 表示连线，`R0001` 表示本页的检测区域。`directions` 保存线段起止坐标和实际声明的箭头端，不能单靠绘制顺序推断数据流。对于实线的默认直角斜接，转换器额外放置同色可编辑小方形补齐外角。修改折线时同步移动它。曲线按控制点和导数上界加设相邻间距至多 36 像素的局部检测框，导出时保留原生控制点。曲线交叉和连接语义另请人工核对。
4. 两条直线在内部相交时记录 `crossing`，不自动添加连接节点。三向接触记录为 `branch` 候选，多向重合记录为 `ambiguous`。请逐项检查 `manualReview` 和配套裁片，对照源文件确认该处是否确实连通。像素相符只能证明所查区域的外观接近。缺少图元语义的交点、重叠线或被遮盖的线仍需人工判读。
5. 与 `figure_qa.py` 使用同一算法。任一图像任一 RGB 通道小于 245 的像素计入比较。各通道绝对差取平均再除以 255。每个区域均须有有效像素且误差不超过 0.035。灰度均值仅用于选择合格轮次，不能抵消局部失败。误差不代表还原率。
6. 查看 `qa.json` 中的逐页、逐框数据、选中轮次和 `stopReason`。每轮按 PPTX 包内演示内容去重，循环回到先前候选时停止。只有渲染过的轮次保留同名 PPTX 与 PDF 对。独立的 `calibrate_type.py` 同样跳过重复校准方案，核验阶段只复用本次运行的相同方案及其配套渲染，重读并复核标签。无合格轮次时命令以非零状态退出，只保留诊断文件。参考 PNG 缺失时，报告列出缺失的文件名、页码和源文件，此时还没有可供比对的裁片。渲染对比失败或需要人工确认的区域在 `roundN-crops` 下分别保留参考图及实际 PDF 的同框裁片，文件名含幻灯片页码和区域编号。修订源文件后换新目录复验，不得放宽阈值。
7. 打开配套的 `selected.pdf` 和 `selected.pptx`，核对普通文字与上下标、双向箭头、拓扑、线与标签遮挡以及图例。验收脚本也会临时修改并重开原生对象。最终仍须在实际使用平台核验，报告测试环境和未覆盖项目。

## English quick reference

Keep native object IDs unique on each slide. Calibration preserves all text content, object order and non-text geometry. Regenerate a deck with conflicting IDs from its approved source. For horizontal text rotated by ±90°, verify the reading direction, anchor and script offsets in the PDF. Other angles require manual review.

Use one matching PNG per source page. For multiple draw.io pages use `model.p1.png`, `model.p2.png` and so on. The first command produces an unchecked working deck. The second performs LibreOffice-specific compensation and compares final PDF pages and two 46 × 46 crops per connector end (inward and centered) against the approved references. Optional `*.regions.json` files add boxes in 1920 × 1080 slide pixels. The maximum active RGB error is 0.035 per region. Blank regions fail. Original label and script boxes remain fixed across rounds. Native text and positioned PDF characters must match one-to-one. Uncertain label evidence blocks automatic selection even when the whole page passes. Up to two batches of temporary native text variants may propose changes to failed labels. Only a fresh full-deck render can qualify. A gain in one text region cannot offset a regression in another region of that label. Inspect bends, line interiors, and contact points. A crossing does not imply a junction. Resolve `manualReview` entries against source semantics before delivery. Keep `qa.json` and inspect the selected PDF and editable deck on the target platform.

Each path has only one start and one end marker even across multiple subpaths. Numeric `refX="0"` is supported for simple outward markers. Add manual boxes for tips extending beyond the 23-pixel centered half-width. The subset covers translated SVG groups, simple text runs, local polygonal markers, straight segments and basic draw.io page geometry including edge values. Open solid unfilled SVG Béziers remain editable, including exact quadratic-to-cubic conversion. Expand unsupported transforms, arcs, curve markers and clips separately. Set font family and size directly or through inheritance. Missing typography blocks automatic selection. Reference frames follow source geometry only within subpixel raster rounding. A repeated deck stops the loop without another export. Manually verify stencil shapes, gradients, label overlap, text substitutions and routing. The renderer-specific 58% script-size compensation applies only to the LibreOffice review workflow.

## 本地回归

拉取请求会在 Linux 上使用 LibreOffice 导出，并用独立的 SVG 渲染器生成参考图。查看该任务的摘要，可逐轮核对通过的区域和选版状态。原生 PowerPoint 和跨平台字体仍须实机验收。

在仓库根目录运行下列命令。第一项使用独立生成的 PDF 和图像样例，适用于持续集成。第二项额外需要 `rsvg-convert`、`soffice` 和可用的 Arial 字体。它会创建全新目录并保留原生幻灯片、PDF、局部指标及内侧或外侧箭头缺失、分叉错位、直段或曲线中途被遮挡的五个反例。多页示例单独核查页序、可提取文字和边标签，仍需人工检查外观。原有小字号混排示例保留在 `mixed-review`，单列整页、连接、文字和上下标结论。如果局部像素未通过，脚本验证拒选行为，不将该示例列为合格图。

```sh
python3 -B tests/pptx_export_tests.py
python3 -B tests/pptx_render_smoke.py .drawio-tmp/pptx-smoke
```
