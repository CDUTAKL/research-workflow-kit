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

## 先核对同一份 SVG 在不同环境中的渲染

在制作原图和导出幻灯片的环境中分别运行下列命令。需要 `rsvg-convert`。每次使用新报告名，保留核准的 SVG 与同名 PNG。支持多个自含 SVG，draw.io 文件仍走原生逐页检查。

```sh
python3 scripts/academic/pptx_source_probe.py source-check.json figure.svg
```

- 先比对两份报告的 `inputSha256`。只有输入文件、页序和固定区域都一致时，才比较不同环境的结果。程序按原生验收使用的坐标，检查正文、上下标、线端及线段。定位用的临时幻灯片不参与渲染。
- `changedPixels` 统计原尺寸下合成到白纸的不同像素。尺寸不同时为空。压缩和透明底色不影响这一项。另看 `conflicts` 的固定框编号、`sourceLabel` 和 `fontWarnings`。误差超过 0.035、缺少有效像素或缺少字体声明时，报告保留，进程返回 1。
- 同一个字体文件也可能因排版引擎选择不同而改变空格、符号和笔画边缘。先核对字体文件、字重、字体回退和导出环境，再在原生版调整字距。预检只解释偏差，不抵扣误差、不改阈值，也不授予交付状态。
- 对中文宋体、黑体等字库，PDF 的 PostScript 登记名可能不同于菜单中的字族名。遇到名称冲突时，程序只在本机登记名、字重、嵌入字形、字符映射及字宽证据完整时核准。桌面端额外核验仅限支持的单字节 TrueType 子集。保留不支持的字体和映射冲突以便人工核对。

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
- 编号在每页内必须唯一。保存并重开时核对图层、编号和全部文字。只有首轮后的一次细线试排可调整指定图元，之后的排版轮次锁定全部非文字图元。若旧稿出现 `Duplicate shape ID`，请从对应源图重新导出。
- 大字号偏移时，依据实际 PDF 基线增加位置候选。LibreOffice 把上下标偏移截为整百分比时，仅在预测误差变小时试用邻近的整百分比。两者都须重新导出并按原框验收。脚本不会修改参考图，也不会把 PPT 原生文字换成轮廓或截图。
- 首轮测量实际基线和字距，然后最多进行两批文字试排。系统分别记录西文与东亚字族。`mixedSpacing` 和 `axisSpacing` 表示横排和旋转轴名中，PDF 字符原点超过前一个空格右沿的距离。原生字距补偿仅在有实测证据时于原空格处分段。后续通过笔画投影估计行首和行尾的剩余偏移，必要时单独调整末词。保留原有字符、字号层次及上下标方向。越界对象即使能试排，本轮仍判失败。
- 试排只用于提议修改。每批最多临时生成 240 页、60,000 个对象，每个原始页面最多 48 种试排。已通过的标签、位置有歧义的重叠标签和无法匹配的文字不参与试排。超过预算的对象仍按原标准验收。每个标签的正文框和所有脚标框均不得退化，且至少一框改善才能合并。合并后的整套文稿须重新渲染、提取文字、逐框验收。原有四轮整套导出的上限保持不变。
- 查看 `typographyProbe` 了解候选参数和试排误差。查看 `labelRegressions` 确认回退对象和可恢复的原轮次。如果整套复验中任一已确认的文字框变差，该轮不能入选。回退后若文稿重复，尚未试排的标签可使用相同原稿的已核验证据继续试排。还有下一轮时仅把该对象恢复为前次已核验版本并重新导出。选版仍以整套最终 PDF 为准。小字号字体的替代、字形差异及抗锯齿可能导致局部指标持续超限，须在目标平台查明原因。
- 如果有 `fc-match` 且本机精确匹配的字库含 `trak` 字距表，先按源字号插值得到字距候选。缺表时使用常规试排。短西文和数字会检查落在相邻像素行的基线，并在微调字号时补偿行宽。两轮累计字号偏差限为原字号的 2%，另留 0.01 磅的文件精度。用不同操作系统或字体版本打开后仍须复核。
- 独立调用 `pptx_review.review` 核对含文字的幻灯片时，传入本次 `export` 返回的 `manifest`。单独传入一张 PDF 和一套图片无法验证原始文字对象。

## 细线和接点怎样校准

第一次完整导出后，`pptx_loop.py` 仅对定位明确、未带标记的水平或垂直实线试排。只沿法向试探位置和笔宽。相接的直角和 T 形接点同步移动，内部交叉处不自动建结点。箭头、曲线、斜线和无法确认归属的线段不参与自动移位。如需绝对锁定原图几何，可在执行前设置环境变量 `DRAWIO_FREEZE_STROKES=1`。

细线单独使用一批临时幻灯片，上限为 240 页、60,000 个图元。查看 `typographyProbe.kind` 为 `strokes` 的记录，其中 `strokeChanges` 按对象列出属性改动。下一轮起固定非文字对象，并在 `strokeVerification` 中记录原框复核结果。若影响范围内发生退步，或已有通过项变成失败，禁止选用该轮。任何试排页都不算正式导出。

## 论文输出与原生编辑器显示

需要在 PPT 修改、再为论文导出 SVG、PNG 和 PDF 时，可选用下方独立的回读流程。它从可编辑形状、文字段、连线及控制点还原页面，以 `rsvg-convert` 排版。安装 librsvg、Fontconfig 和相应中英文字库。示例均从本技能目录执行。每次使用未创建的新输出目录。

```sh
python3 scripts/academic/pptx_print.py create print-first figure.svg
python3 scripts/academic/pptx_print.py render print-first/editable.pptx print-reopened
python3 scripts/academic/pptx_print_check.py print-first/editable.pptx print-reopened print-proof figure.svg
```

1. 将 `editable.pptx` 与仅含画布宽高、排版模式的 `canvas.json` 一起保存。可另存修改后的 PPTX，重新执行 `render` 时用 `--canvas` 指定原画布。重导无需原图。`--scale` 设置 PNG 倍率，默认 3，范围为 1 到 12。`--svg-only` 可省略 librsvg，但仅有 SVG 无法完成全套验收。
2. 验收时另备独立原图和参考 PNG。`render.json` 校对 PPTX、画布及每页 SVG、PNG、PDF 的摘要。换过文字或线条后重新导出，并使用与编辑目标一致的经确认参考稿。脚本会比对原生对象、PNG 固定框与 PDF 文字证据。对 PDF 中已知的中文字体，还要核对是否回退到另一字族。对匿名中文子集，只有本机精确匹配且实际字形轮廓和字宽均可复验时才接受。查看 `print-qa.json` 中的 `pngPixelsWithinLimit`、`passed` 和手工复核项。
3. 回读用于本工具创建的标准可编辑稿。遇到多段换行、特殊字距、阴影、渐变、图片、分组及无法支持的样式，请改用桌面程序导出并复核。不要把针对 LibreOffice 调过字距的诊断稿作为标准回读输入。
4. 回读报告始终标明 `officeAppearanceVerified=false`。它能验证独立排版的交付文件。要确认在演示软件中的外观，仍须查看 `pptx_loop.py` 的实际渲染和目标平台内的显示效果。

## 区分渲染差异和实际排版错误

对不含外链、脚本、嵌入图片或样式表的 SVG，可运行以下独立对照。第一条命令先建立原生导出记录，后两条分别核查原生末轮与回读稿。多页时按原顺序提供全部 SVG。

```sh
python3 scripts/academic/pptx_loop.py review-svg figure.svg
python3 scripts/academic/pptx_control.py review-svg/qa.json office-control.json figure.svg
python3 scripts/academic/pptx_control.py print-proof/print-qa.json print-control.json figure.svg --print-folder print-reopened
```

即使正式流程因局部未通过退出，保留了完整轮次的 `qa.json` 也可用于诊断。脚本复算末轮或回读稿的原框误差，再让原 SVG 单独经 PDF 栅格化。`summary` 分开列出整页、逐页全项、正文、混排、脚标和端点。混排是正文的子集。`bothFailed` 表示两条路径在同一区域均未通过。先看 `originalCentersOutside`，再看 `originDistancePx`、`symbolFontChanges` 及原框裁片。`symbolProbes` 补充核对标点、数学符号及原稿越界字的局部墨迹，范围仅由原稿字形决定。若原稿自身在固定框上越界，应复核标注，不能移动验收框让本轮过线。对照仅用于定位问题，不能覆盖任何正式结论。

### 刻度与文字共用一个检查框时

给原生导出诊断加上 `--split-overlaps`。脚本分出参考 SVG 的文字层和几何层，检查重合成结果能否逐像素还原独立 PNG。只有字框、实际 PDF 字形、绘制记录和连续空白带能共同证明归属，才会给出 `attribution.status=split`。证据不足时查看拒绝原因，勿据此移动端点。

```sh
python3 scripts/academic/pptx_control.py review-svg/qa.json layers.json figure.svg --split-overlaps
```

若文字的 `shareOfError` 很高，而几何的 `meanError` 很低，先检查相邻数字的字体和基线。两个分量的 `contribution` 之和必须等于原始误差。原框未通过就继续保留失败记录。

### 混排、符号和版本核对

- 水平中英混排先读同一行实际字距、基线和行长，再用字号舍入量生成至多九种候选，仍受每轮试排上限约束。保留原空格，跳过已过线、富文本及证据不足的标签。无需其他图的预校准参数。
- 默认保留指定字族。若允许单个非 ASCII 符号沿用参考图实际显示的后备字体，可以单独试用 `DRAWIO_NATIVE_SYMBOLS=1 python3 scripts/academic/pptx_loop.py symbols-review figure.svg`。只尝试汉字混排行中孤立的符号。源端重排须与参考墨迹逐像素一致，静态 TrueType 字形与字宽须有独立证据。拆段后在完整演示文稿中重新核对字体、字符和位置。缺少证据沿用默认候选，复核失败不选用。此模式必须另报，不计入严格保留原字族的成绩。
- `inputSha256` 关联每页源文件、参考 PNG 和同名 `.regions.json` 的存在状态与内容。增删或移动手工检查框后请重新验收。原生模式还通过同目录的 `exports.json` 绑定质量报告与正式 PPTX、PDF，避免文件时间戳改变分数报告，投稿模式核对 `render.json` 和每份实际文件。在同一台电脑上重放 SVG，独立比对 PNG 像素和 PDF 可见内容。若 `sourceReferenceConflicts` 非空，检查是否混用版本或更换了渲染环境。老报告缺少指纹时须重新验收。同名文件和重新制作的清单都不能代替对照。
- 投稿回读遇到隐藏页、非默认背景、母版图案、复杂段落、双线及其他不支持的可见样式时会拒绝。保留编辑稿，改用目标桌面软件导出并复核。

### 可选的无空格混排组合稿

原稿如“节点A”和“定值15分钟”本身没有空格。若导出的 PDF 却在汉字和字母或数字之间自动留白，先核查原稿和单框版。接受按词组编辑的场景，再对未选中的 SVG 稿件运行下列命令。输入仍须与上次验收同序，输出指向全新目录。

```sh
python3 scripts/academic/pptx_phrases.py review-svg/qa.json phrase-check figure.svg
```

- 程序按首轮 PDF 的真实字符位置确认每个交界是否多出约 0.12 至 0.33 倍字号的间隙。仅尝试有明确字体、水平、无背景、单段且整行 3–48 个字符的未通过标签。带空格、公式、旋转、相互遮盖和字族不明的情况保留单框。
- 组合稿保留原有图层顺序、组合编号、字号、字体和字符。连续的中文词组与西文或数字串分开编辑，移动时可选择整个组合，修改字数后应重新检查间距。新增的子文本框各有独立编号。程序在临时副本中逐组改字、保存、重开并核对相邻词。
- 首次组合后，按实际笔画提出整词横移或统一字距调整。整词退步就撤回，重导后再按所有原框复核。未改善全部必要项目时返回非零状态。没有适用对象时不生成重复文件。
- 检查 `phrase-review.pptx`、`phrase-review.pdf` 与 `phrases.json`。只有 `nonRegressing` 为真且逐词与全页都核实后，才考虑使用。这个标志只检查是否退步，仍须核对 `pages[].checks`。组合稿属于独立诊断，保持 `selected` 为空，不参与原生四轮得分。原始单框版不变，组合稿也不可代入仅支持平面图元的投稿回读工具。

### 检查升级是否让旧图退步

```sh
python3 scripts/academic/pptx_control.py latest/qa.json comparison.json figure.svg --previous earlier/qa.json
```

两次都需要本版本格式的原生验收报告、相同的源稿和参考图，并保留各自实际导出的 PPTX、PDF。命令逐项重算末轮，按同一页、同一个检查框配对。`comparison` 分别列出新增通过、丢失通过和误差上升。任何一项原本通过而本次失败、整页联合判定退步，或整轮通过和选版状态丢失（`lostRoundPass`、`lostSelection`），都会先保存明细再返回非零退出码。即使总数上升，也应保留旧稿和退步记录。该命令不自动替换文件，也不能证明两次都未通过的图已合格。

## 判读结果

1. 脚本用独立的 LibreOffice 用户配置导出 PDF。按 1920 × 1080 画布居中比较，参考图按 96.5% 的可用范围缩放。仅在 LibreOffice 工作流中补偿实测的 58% 上下标二次缩小。其他版本和 PowerPoint 可能采用不同的字形度量。参考 PNG 与原画布比例不同时，以任一边计算另一边的理论像素数。两种差值中较小者不足 1 像素时按源比例统一定位，`referenceGeometry` 记录输入尺寸、差值、原框、实际比较框及偏移。超出舍入范围直接拒绝，请检查裁边。
2. 每页和每个可见子路径的首尾分别检查。每个端点独立取两个 46 × 46 像素框。一个沿线段内侧，另一个以端点为中心，同时覆盖向外延伸的箭头。靠页边时裁至画布。未声明箭头的端点同样检查，以发现漏画和多画。需要额外检查公式、分叉或局部标签时，在对应 PNG 旁添加 `figure.regions.json` 或 `model.p1.regions.json`。文件内容例如 `[[1171,517,1217,563]]`，每个框按左、上、右、下给出整数像素，右、下为开区间。
3. 根据源线段对转角、三向接触和长直段中部加查局部框。报告中的 `L001` 表示连线，`R0001` 表示本页的检测区域。`directions` 保存线段起止坐标和实际声明的箭头端，不能单靠绘制顺序推断数据流。对于实线的默认直角斜接，转换器额外放置同色可编辑小方形补齐外角。修改折线时同步移动它。曲线按控制点和导数上界加设相邻间距至多 36 像素的局部检测框，导出时保留原生控制点。曲线交叉和连接语义另请人工核对。
4. 两条直线在内部相交时记录 `crossing`，不自动添加连接节点。三向接触记录为 `branch` 候选，多向重合记录为 `ambiguous`。请逐项检查 `manualReview` 和配套裁片，对照源文件确认该处是否确实连通。像素相符只能证明所查区域的外观接近。缺少图元语义的交点、重叠线或被遮盖的线仍需人工判读。
5. 与 `figure_qa.py` 使用同一算法。任一图像任一 RGB 通道小于 245 的像素计入比较。各通道绝对差取平均再除以 255。每个区域均须有有效像素且误差不超过 0.035。灰度均值仅用于选择合格轮次，不能抵消局部失败。误差不代表还原率。
6. 查看 `qa.json` 中的逐页、逐框数据、选中轮次和 `stopReason`。每轮按 PPTX 包内演示内容去重，循环回到先前候选时停止。只有渲染过的轮次保留同名 PPTX 与 PDF 对。独立的 `calibrate_type.py` 同样跳过重复校准方案，核验阶段只复用本次运行的相同方案及其配套渲染，重读并复核标签。无合格轮次时命令以非零状态退出，只保留诊断文件。参考 PNG 缺失时，报告列出缺失的文件名、页码和源文件，此时还没有可供比对的裁片。渲染对比失败或需要人工确认的区域在 `roundN-crops` 下分别保留参考图及实际 PDF 的同框裁片，文件名含幻灯片页码和区域编号。修订源文件后换新目录复验，不得放宽阈值。
7. 打开配套的 `selected.pdf` 和 `selected.pptx`，核对普通文字与上下标、双向箭头、拓扑、线与标签遮挡以及图例。验收脚本也会临时修改并重开原生对象。最终仍须在实际使用平台核验，报告测试环境和未覆盖项目。

## English quick reference

Keep native object IDs unique on each slide. After a single optional, audited stroke probe, typography changes preserve text content, object order and all non-text geometry. Regenerate a deck with conflicting IDs from its approved source. For horizontal text rotated by ±90°, verify the reading direction, anchor and script offsets in the PDF. Other angles require manual review.

Use one matching PNG per source page. For multiple draw.io pages use `model.p1.png`, `model.p2.png` and so on. The first command produces an unchecked working deck. The second performs LibreOffice-specific compensation and compares final PDF pages and two 46 × 46 crops per connector end (inward and centered) against the approved references. Optional `*.regions.json` files add boxes in 1920 × 1080 slide pixels. The maximum active RGB error is 0.035 per region. Blank regions fail. Original label and script boxes remain fixed across rounds. Native text and positioned PDF characters must match one-to-one. Uncertain label evidence blocks automatic selection even when the whole page passes. Up to two batches of temporary native text variants may propose changes to failed labels. Only a fresh full-deck render can qualify. A gain in one text region cannot offset a regression in another region of that label. Inspect bends, line interiors, and contact points. A crossing does not imply a junction. Resolve `manualReview` entries against source semantics before delivery. Keep `qa.json` and inspect the selected PDF and editable deck on the target platform.

Each path has only one start and one end marker even across multiple subpaths. Numeric `refX="0"` is supported for simple outward markers. Add manual boxes for tips extending beyond the 23-pixel centered half-width. The subset covers translated SVG groups, simple text runs, local polygonal markers, straight segments and basic draw.io page geometry including edge values. Open solid unfilled SVG Béziers remain editable, including exact quadratic-to-cubic conversion. Expand unsupported transforms, arcs, curve markers and clips separately. Set font family and size directly or through inheritance. Missing typography blocks automatic selection. Reference frames follow source geometry only within subpixel raster rounding. A repeated deck stops the loop without another export. Manually verify stencil shapes, gradients, label overlap, text substitutions and routing. The renderer-specific 58% script-size compensation applies only to the LibreOffice review workflow.

## 本地回归

回读集成测试还需 Fontconfig 及 Noto Sans CJK SC、PingFang SC 或 Source Han Sans SC。拉取请求会在 Linux 上使用 LibreOffice 导出，并用独立的 SVG 渲染器生成参考图。查看该任务的摘要，可逐轮核对通过的区域和选版状态。原生 PowerPoint 和跨平台字体仍须实机验收。

在仓库根目录运行下列命令。第一项使用独立生成的 PDF 和图像样例，适用于持续集成。第二项额外需要 `rsvg-convert`、`soffice` 和可用的 Arial 字体。它会创建全新目录并保留原生幻灯片、PDF、局部指标及内侧或外侧箭头缺失、分叉错位、直段或曲线中途被遮挡的五个反例。多页示例单独核查页序、可提取文字和边标签，仍需人工检查外观。原有小字号混排示例保留在 `mixed-review`，单列整页、连接、文字和上下标结论。如果局部像素未通过，脚本验证拒选行为，不将该示例列为合格图。

```sh
python3 -B tests/pptx_render_smoke.py .drawio-tmp/pptx-smoke
python3 -B -m unittest discover -s tests -p 'pptx_*_tests.py'
python3 -B tests/pptx_print_smoke.py .drawio-tmp/print-smoke
```
