# jianying-editor v1.0.0

> ## 🍎 macOS 增强分支
>
> 本仓库 fork 自 [isYangs/jianying-editor-skill](https://github.com/isYangs/jianying-editor-skill)。
> 上游当前版本在 macOS 上**无法安装也无法导入**（含一处平台无关的语法错误）；本分支修复了这些
> 问题，并补齐 macOS 的安装脚本、环境诊断、草稿自检与导出辅助。
>
> - 快速上手：[INSTALL-macOS.md](INSTALL-macOS.md)　·　一键安装：`bash setup_macos.sh`
> - 已安装剪映？直接跑 `bash run.sh examples/verify_macos_draft.py` 做真机自检
>
> 上游原版 README 内容保留在下方，未作删改。

**剪映 (JianYing) AI 自动化剪辑 Skill。** 通过自然语言告诉 AI 你想做什么视频，它帮你完成从写文案、配音、加字幕、选音乐、上特效到最终导出的整套流程。

## 功能特性

- **素材导入** - 视频、音频、图片一句话丢进时间轴
- **AI 配音** - 输入文案自动生成语音
- **字幕生成** - 根据配音自动拆句、逐句对齐字幕
- **自动配乐** - 本地音乐或剪映云端曲库
- **特效/转场/滤镜** - 按名字搜索剪映自带特效库
- **录屏 + 智能变焦** - 录制屏幕并自动添加缩放和红圈标记
- **网页动效转视频** - HTML/JS/Canvas 动画录屏变视频素材
- **自动导出** - 一键导出 MP4 (1080P~4K)

## 支持环境

| 平台 | 状态 | 说明 |
|:----:|:----:|------|
| Windows | ✅ | 完全支持，包括自动导出 |
| macOS | ✅ | 草稿全流程可用（创建/改/克隆/素材/字幕/关键帧/特效/TTS/录屏）；自动导出为实验性，见下 |

## 安装

复制以下命令发给 AI Agent：

```
帮我安装 jianying-editor skill：
cd <workspace>/skills && git clone https://github.com/isYangs/jianying-editor-skill.git jianying-editor && cd jianying-editor && pip install -r requirements.txt
```

## 依赖要求

- Python 3.8+
- ffmpeg (录屏功能必需)
- 剪映专业版 (自动导出需要 5.9 或更低版本)

## 相关链接

- [GitHub](https://github.com/isYangs/jianying-editor-skill)
- [SKILL.md](SKILL.md) - AI 说明书

---

## 🍎 macOS 分支说明（本 fork 追加）

本节由本 fork 追加，记录相对上游的改动与实测结论。

### 一、上游在 macOS 上的三个阻断点（已修复）

| # | 位置 | 性质 |
|:-:|------|------|
| 1 | `scripts/jy_wrapper.py` 中 `export_video()` 的 `else:` 分支只有注释、没有语句 | `IndentationError` —— **平台无关的语法错误**，Windows 上同样无法导入 |
| 2 | `requirements.txt` 含 `uiautomation==2.0.20` | Windows 专属库（依赖 pywin32），macOS 上 `pip install` 必然失败 |
| 3 | `examples/robust_auto_export.py` 顶层 `import winreg` / `uiautomation` | macOS 导入即崩溃，报错无指向性 |

修复方式依次为：补全分支体、给依赖加 `; sys_platform == "win32"` 平台标记、为 Windows-only 脚本加平台守卫（可读提示 + 非零退出码）。

### 二、新增的 macOS 工具

| 文件 | 作用 |
|------|------|
| `run.sh` | **统一入口**。自动探测解释器（`$JY_PYTHON` → `<SKILL_ROOT>/.venv` → 系统 `python3`）、注入 `JY_SKILL_ROOT` 与 ffmpeg 的 PATH。`--doctor` 一次性报告解释器/依赖/ffmpeg/剪映/平台 |
| `setup_macos.sh` | 一键创建 `.venv`、安装依赖、跑语法与导入自检（幂等） |
| `examples/verify_macos_draft.py` | **草稿真机自检**：生成含视频+音频+动画文本的草稿，校验落盘文件与元信息字段 |
| `tools/export/macos_exporter.py` | macOS 导出辅助（AppleScript 驱动 ⌘E），`--list` / `--dry-run` / `--diagnose` |
| `INSTALL-macOS.md` | 根因 / 修复 / 使用 / 限制 四段式说明与完整验证矩阵 |

**macOS 上请勿使用裸 `python`**，统一走入口脚本：

```bash
bash run.sh --doctor                                    # 环境诊断
bash run.sh examples/verify_macos_draft.py              # 草稿真机自检
bash run.sh scripts/draft_inspector.py list --limit 10  # 列出草稿
bash run.sh scripts/asset_search.py "复古" -c filters    # 检索特效
```

### 三、真机验证中发现并修复的四个缺陷

在剪映专业版 macOS **11.4.2**（bundle id `com.lemon.lvpro`）上实测时暴露：

| # | 缺陷 | 根因 |
|:-:|------|------|
| 1 | 探测不到剪映 | Mac 版 App 目录名是 **`VideoFusion-macOS.app`**，而非 `JianyingPro.app`。现改为按 bundle id 解析并对 `/Applications` 优先排序（避免选中外置盘上的旧副本） |
| 2 | 草稿元信息字段全空 | 上游把 `assets/draft_meta_info.json` 当**静态模板整份复制**，从不填 `draft_name` / `draft_fold_path` / `draft_root_path` / `tm_duration`，而剪映草稿列表依赖这些字段。现于保存时回填（`JyProject._patch_draft_meta_fields`） |
| 3 | 剪映索引指向的文件不存在 | macOS 剪映的 `root_meta_info.json` 中 `draft_json_file` 指向 **`draft_info.json`**，本库默认写的是 Windows 命名的 `draft_content.json`。现两者双写，且 `draft_inspector.py` 优先读前者 |
| 4 | `.recycle_bin` 被列为草稿 | 未过滤隐藏目录 |

### 四、验证状态

| 项目 | 结果 |
|------|:----:|
| 全量语法校验 / `jy_wrapper` 导入 / 依赖安装 | ✅ |
| 草稿生成与落盘、`draft_inspector` / `asset_search` / `api_validator` | ✅ |
| **剪映识别生成的草稿** | ✅ 剪映写入 `root_meta_info.json` 的 `all_draft_store`，`streaming_edit_draft_ready = true` |
| **自动导出（⌘E）** | ⚠️ 需人工授权「辅助功能 + 自动化（系统事件）」，无法程序化绕过 |

> 判定草稿是否被剪映接受，**不需要屏幕权限**：读剪映自己的索引即可 ——
> `~/Movies/JianyingPro/User Data/Projects/com.lveditor.draft/root_meta_info.json`

### 五、macOS 能力边界

| 能力 | 状态 |
|------|------|
| 草稿创建/保存/克隆、素材导入、字幕/文本/关键帧、特效/滤镜/转场、TTS 配音 | ✅ 完整可用 |
| 录屏与智能变焦 | ✅ `tools/recording/macos_recorder.py` |
| 剪映草稿列表识别 | ✅ 实测通过 |
| 自动导出 | ⚠️ 实验性。macOS 剪映**不提供 AppleScript 接口**（无 `sdef`），导出只能靠 `System Events` 注入 ⌘E 键盘事件，因此**辅助功能权限是硬性前提**；稳定路径仍是将 `remote_host` 指向 Windows Export Agent |
| `examples/robust_auto_export.py` | ❌ Windows 专属（现会给出可读提示并非零退出，属预期行为） |


