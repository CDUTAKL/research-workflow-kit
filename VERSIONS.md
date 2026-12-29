# 论文工具统一版本清单

当前候选版的绘图双技能为 3.0.0，来源提交和逐项目录摘要见 [skills.lock.json](skills.lock.json)。

## 历史快照

2026-12-16 · 四库均使用 main。下表固定本次代码提交，之后的导航和清单提交不改变代码。点击仓库名查看最新 main，点击短编号查看本次版本。

| 仓库 | 权限 | 代码提交 | 内容 |
|---|---|---|---|
| [EVCS-StationGraph-EventResidual](https://github.com/CDUTAKL/EVCS-StationGraph-EventResidual/tree/main) | 私有 | [8e20ac7](https://github.com/CDUTAKL/EVCS-StationGraph-EventResidual/commit/8e20ac75262e9c4995fb4bc23bc97a7c1cce1ce3) | 预测模型、P123/P4 研究脚本、19 个技能和双平台安装包 |
| [nice-agent](https://github.com/CDUTAKL/nice-agent/tree/main) | 公开 | [60448ed](https://github.com/CDUTAKL/nice-agent/commit/60448ed2b945eeb042146595b18b3e857a4517ed) | 学校格式审查、Mac 与 Windows 分页检查 |
| [drawio-skills](https://github.com/CDUTAKL/drawio-skills/tree/main) | 公开 | [ed06039](https://github.com/CDUTAKL/drawio-skills/commit/ed06039db38e6ba76445ab126a860677f9d5cb09) | 2.8.1 学术绘图、校准与导出质量检查 |
| [research-workflow-kit](https://github.com/CDUTAKL/research-workflow-kit/tree/main) | 公开 | [63d4ceb](https://github.com/CDUTAKL/research-workflow-kit/commit/63d4ceb723cb9a58fd89380fa1ef08b3d5cc6e11) | 科研流程、证据核查、增量审计与盲审 |

## Windows 和 Mac 使用同一版本

使用有权访问私有库的账号打开 [EVCS 技能总控](https://github.com/CDUTAKL/EVCS-StationGraph-EventResidual/blob/main/论文技能总控.md)，下载 [完整包](https://github.com/CDUTAKL/EVCS-StationGraph-EventResidual/raw/refs/heads/main/downloads/thesis-skills.zip)。解压后双击 Install-Windows.cmd 或 Install-Mac.command。无需重复安装其他仓库中的同名技能。学校模板仅随私有安装包分发。

本次 ZIP 的 SHA-256 为 `b703a5a8b3f70581ac392930226d336a707ab9dfb87fd6f75c197176d171e182`。

若看不到私有库，请先在浏览器核对登录账号，再在本地仓库执行 `git remote -v`。GitHub Desktop 的登录和本地克隆目录可独立于浏览器。不同仓库的 main 有各自的提交历史。
