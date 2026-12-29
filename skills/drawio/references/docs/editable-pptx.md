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
| SVG 连线 | 直线、折线和直线段路径，可将本地 `marker-start`、`marker-end` 的简单路径或多边形转换为可编辑轮廓 | 轮廓与线段可以分别移动。复杂箭头、曲线、路径中间标记、箭头裁剪和描边特效需要先展开 |
| draw.io | 读取压缩与未压缩页面、基本框体、显式折线、常见双端箭头和边的 `value` 标签，按弧长和偏移定位 | 子单元格形式的边标签须先改为边值。专用图模、自动路由、复杂嵌套、HTML 数学与图片需专门处理 |
| PowerPoint | 保留原生文字、形状、连线与矩阵色块。关闭对象和主题阴影 | 连接器分段独立，移动节点后须复核连线。渐变近似为两色，不能保证跨平台字体和抗锯齿完全相同 |

一个 SVG `path` 含多个子路径时，`marker-start` 只放在整条路径首个顶点，`marker-end` 只放在最后一个顶点。若各段都需要箭头，拆成多个独立路径。支持数字坐标的 `refX` 与 `refY`，包括 `refX="0"` 的外伸箭头。箭头必须为本地直线段轮廓，无裁剪、嵌套标记或特殊变换。自动居中框在端点外侧覆盖 23 像素，超出框的细节请另加局部框。

遇到不支持的输入时，先在副本中展开几何或改用明确支持的简单图形。转换成功仅表示文件可写入。仍需核对文本、颜色、端点和特效，尤其是没有独立检测框的细小区域。

## 判读结果

1. 脚本用独立的 LibreOffice 用户配置导出 PDF。按 1920 × 1080 画布居中比较，参考图按 96.5% 的可用范围缩放。仅在 LibreOffice 工作流中补偿实测的 58% 上下标二次缩小。其他版本和 PowerPoint 可能采用不同的字形度量。
2. 每页和每个可见子路径的首尾分别检查。每个端点独立取两个 46 × 46 像素框。一个沿线段内侧，另一个以端点为中心，同时覆盖向外延伸的箭头。靠页边时裁至画布。未声明箭头的端点同样检查，以发现漏画和多画。需要额外检查公式、分叉或局部标签时，在对应 PNG 旁添加 `figure.regions.json` 或 `model.p1.regions.json`。文件内容例如 `[[1171,517,1217,563]]`，每个框按左、上、右、下给出整数像素，右、下为开区间。
3. 根据源线段对转角、三向接触和长直段中部加查局部框。报告中的 `L001` 表示连线，`R0001` 表示本页的检测区域。`directions` 保存线段起止坐标和实际声明的箭头端，不能单靠绘制顺序推断数据流。对于实线的默认直角斜接，转换器额外放置同色可编辑小方形补齐外角。修改折线时同步移动它。
4. 两条直线在内部相交时记录 `crossing`，不自动添加连接节点。三向接触记录为 `branch` 候选，多向重合记录为 `ambiguous`。请逐项检查 `manualReview` 和配套裁片，对照源文件确认该处是否确实连通。像素相符只能证明所查区域的外观接近。缺少图元语义的交点、重叠线或被遮盖的线仍需人工判读。
5. 与 `figure_qa.py` 使用同一算法。任一图像任一 RGB 通道小于 245 的像素计入比较。各通道绝对差取平均再除以 255。每个区域均须有有效像素且误差不超过 0.035。灰度均值仅用于选择合格轮次，不能抵消局部失败。误差不代表还原率。
6. 查看 `qa.json` 中的逐页、逐框数据和选中轮次。无合格轮次时命令以非零状态退出，只保留诊断文件。参考 PNG 缺失时，报告列出缺失的文件名、页码和源文件，此时还没有可供比对的裁片。渲染对比失败或需要人工确认的区域在 `roundN-crops` 下分别保留参考图及实际 PDF 的同框裁片，文件名含幻灯片页码和区域编号。修订源文件后换新目录复验，不得放宽阈值。
7. 打开配套的 `selected.pdf` 和 `selected.pptx`，核对普通文字与上下标、双向箭头、拓扑、线与标签遮挡以及图例。验收脚本也会临时修改并重开原生对象。最终仍须在实际使用平台核验，报告测试环境和未覆盖项目。

## English quick reference

Use one matching PNG per source page. For multiple draw.io pages use `model.p1.png`, `model.p2.png` and so on. The first command produces an unchecked working deck. The second performs LibreOffice-specific compensation and compares final PDF pages and two 46 × 46 crops per connector end (inward and centered) against the approved references. Optional `*.regions.json` files add boxes in 1920 × 1080 slide pixels. The maximum active RGB error is 0.035 per region. Blank regions fail. Inspect bends, line interiors, and contact points. A crossing does not imply a junction. Resolve `manualReview` entries against source semantics before delivery. Keep `qa.json` and inspect the selected PDF and editable deck on the target platform.

Each path has only one start and one end marker even across multiple subpaths. Numeric `refX="0"` is supported for simple outward markers. Add manual boxes for tips extending beyond the 23-pixel centered half-width. The subset covers translated SVG groups, simple text runs, local polygonal markers, straight segments and basic draw.io page geometry including edge values. Flatten unsupported transforms, curves and clips into editable objects before export. Manually verify stencil shapes, gradients, label overlap, text substitutions and routing. The renderer-specific 58% script-size compensation applies only to the LibreOffice review workflow.

## 本地回归

在仓库根目录运行下列命令。第一项使用独立生成的 PDF 和图像样例，适用于持续集成。第二项额外需要 `rsvg-convert`、`soffice` 和可用的 Arial 字体。它会创建全新目录并保留原生幻灯片、PDF、局部指标及内侧或外侧箭头缺失、分叉错位、直段中途被遮挡的四个反例。多页示例单独核查页序、可提取文字和边标签，仍需人工检查外观。

```sh
python3 -B tests/pptx_export_tests.py
python3 -B tests/pptx_render_smoke.py .drawio-tmp/pptx-smoke
```
