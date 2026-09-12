# macOS 适配说明（jianying-editor）

> 本文档记录该 Skill 在 macOS 上的不可用根因、已完成的修复、安装与使用方式。
> 适用版本：jianying-editor v1.0.0（上游 `isYangs/jianying-editor-skill`）

---

## 一、为什么原本不能在 Mac 上使用

排查后确认有 **三个独立断点**，其中第一个是致命的：

| # | 断点 | 性质 | 影响面 |
|:-:|------|------|--------|
| 1 | `scripts/jy_wrapper.py` 第 186 行 `else:` 分支下**只有注释、没有语句** | **语法错误**（`IndentationError`）| 平台无关 —— 该文件在 Windows 上同样无法导入，整个 Skill 直接不可用 |
| 2 | `requirements.txt` 含 `uiautomation==2.0.20` | Windows 专属库（依赖 `pywin32`/`comtypes`）| macOS 上 `pip install -r requirements.txt` **必然失败** |
| 3 | `examples/robust_auto_export.py` 顶层 `import winreg` / `import uiautomation` | Windows 专属模块 | macOS 上导入即抛 `ModuleNotFoundError`，报错信息无指向性 |

补充事实：**上游 README 已声明** macOS 的自动导出需要借助 Windows Agent —— 即导出是作者已知的平台差异，不属于本次修复范围。

原始报错：

```
Sorry: IndentationError: expected an indented block after 'else' statement on line 186
       (jy_wrapper.py, line 189)
```

---

## 二、已完成的修复

| 文件 | 修改内容 |
|------|---------|
| `scripts/jy_wrapper.py` | 补全 `export_video()` 的 Windows 本地导出分支（调用 `pyJianYingDraft.JianyingController.export_draft`），消除语法错误 |
| `requirements.txt` | `uiautomation` 追加平台标记 `; sys_platform == "win32"`，macOS/Linux 自动跳过 |
| `examples/robust_auto_export.py` | 文件首部加入平台守卫，非 Windows 直接给出可读提示并退出（退出码 2），替代崩溃堆栈 |
| `tools/export/macos_exporter.py` | **新增**：macOS 原生导出辅助（AppleScript UI 自动化），支持 `--list` / `--dry-run` |
| `setup_macos.sh` | **新增**：一键安装与自检脚本（默认在 `<SKILL_ROOT>/.venv` 建隔离环境）|
| `run.sh` | **新增**：统一运行入口，自动探测解释器并注入 `JY_SKILL_ROOT` 与 PATH |

核心库 `scripts/vendor/pyJianYingDraft/__init__.py` 原本**已正确**做了平台判断（仅在 `win32` 下导入 `jianying_controller`），这部分无需改动。

---

## 三、安装

### 3.1 一键安装

```bash
cd <SKILL_ROOT>          # 本技能所在目录
bash setup_macos.sh
```

脚本会完成：创建隔离 venv（默认 `<SKILL_ROOT>/.venv`）→ 安装依赖 → 语法校验 → 导入自检 → 可选依赖检查。

可用环境变量覆盖：

| 变量 | 作用 | 默认 |
|------|------|------|
| `JY_VENV` | 隔离环境位置 | `<SKILL_ROOT>/.venv` |
| `JY_BOOT_PYTHON` | 创建 venv 用的引导解释器 | PATH 中的 `python3` |
| `JY_PYTHON` | **运行时**指定解释器（`run.sh` 读取）| 自动探测 |

前置条件：macOS 自带 `python3`，或 `brew install python`；建议 `brew install ffmpeg`。

### 3.2 作为 Agent Skill 安装

本目录本身即符合 Skill 规范（含 `SKILL.md`）。复制或软链到所用 Agent 的 skills 目录即可，例如：

```bash
# WorkBuddy
cp -R <SKILL_ROOT> ~/.workbuddy/skills/jianying-editor

# Claude Code / 兼容 skills 的 Agent
cp -R <SKILL_ROOT> ~/.claude/skills/jianying-editor
```

---

## 四、运行方式（macOS 必读）

**不要使用裸 `python`** —— 系统解释器不含本 Skill 依赖。统一走 `run.sh`：

```bash
cd <SKILL_ROOT>

bash run.sh --doctor                                    # 环境诊断
bash run.sh scripts/draft_inspector.py list --limit 10   # 列出草稿
bash run.sh scripts/api_validator.py --json              # 环境自检
bash run.sh scripts/asset_search.py "复古" -c filters     # 检索滤镜
bash run.sh tools/export/macos_exporter.py --list         # 导出模块
bash run.sh                                              # 交互式 Python
```

`run.sh` 自动完成：设置 `JY_SKILL_ROOT` → 按序探测含依赖的解释器（`$JY_PYTHON` → `<SKILL_ROOT>/.venv` → WorkBuddy 托管环境 → 系统 `python3`）→ 注入 ffmpeg/ffprobe 的 PATH → cd 到目标脚本所在目录执行。
若探测到系统解释器且缺依赖，会打印明确告警而非抛出难读的 `ImportError`。

### 环境变量

Skill 通过 `JY_SKILL_ROOT` 定位自身根目录（`run.sh` 已自动注入，手工调用时需自行设置）：

```bash
export JY_SKILL_ROOT=<SKILL_ROOT>
```

---

## 五、macOS 上可用与不可用的能力

| 能力 | macOS | 说明 |
|------|:-----:|------|
| 草稿创建 / 保存 | ✅ | 写入 `~/Movies/JianyingPro/User Data/Projects/com.lveditor.draft` |
| 素材导入（视频/音频/图片）| ✅ | 含云端素材 |
| 字幕 / 文本 / 关键帧 | ✅ | |
| 特效 / 滤镜 / 转场检索与应用 | ✅ | 本地 CSV 资源库，离线可用 |
| TTS 配音 | ✅ | 需网络 |
| 屏幕录制 + 智能变焦 | ✅ | `ffmpeg` + `avfoundation` |
| 网页动效转视频 | ✅ | 需 `playwright install chromium` |
| **自动导出** | ⚠️ | 见下节三条路径 |

---

## 六、导出（macOS）

上游在 macOS 上不提供原生自动导出，可选三条路径：

**路径 A · 手动导出（最稳，默认推荐）**
生成草稿后用剪映打开，右上角「导出」。Skill 会打印草稿路径并自动在 Finder 中定位。

**路径 B · macOS 原生辅助（实验性，本次新增）**
```bash
bash run.sh tools/export/macos_exporter.py --list
bash run.sh tools/export/macos_exporter.py --name "草稿名" --output ~/Desktop/out.mp4 --dry-run
bash run.sh tools/export/macos_exporter.py --name "草稿名" --output ~/Desktop/out.mp4
```
前置条件：已安装剪映；系统设置 → 隐私与安全性 → **辅助功能 / 自动化** 中授权终端与 Python；
剪映需先手动打开目标草稿。
> 该路径依赖 ⌘E 快捷键（可 `--keystroke` 覆盖），无法在无头环境运行，**尚未在真机验证全部剪映版本**，请先 `--dry-run`。

**路径 C · 远程 Windows Export Agent（上游方案）**
在 Windows 机器上运行 `scripts/core/windows_export_agent.py`，macOS 侧指定：
```python
project.export_video("out.mp4", remote_host="http://<Windows-IP>:8765")
```

---

## 七、验证记录

| 项目 | 结果 |
|------|------|
| 全量语法校验（scripts/examples/tools/references）| ✅ 通过 |
| `jy_wrapper` 导入 | ✅ 成功，`is_macos = True` |
| 依赖安装 | ✅ 成功，`uiautomation` 被正确跳过 |
| `api_validator.py --json` | ✅ `{"ok": true}`，草稿生成成功 |
| `draft_inspector.py list` | ✅ 正确枚举草稿 |
| `asset_search.py "复古" -c filters` | ✅ 返回滤镜列表 |
| `examples/macos_demo.py` | ✅ 正常执行 |
| `tools/export/macos_exporter.py --list / --dry-run` | ✅ 正常（导出本体需真机验证）|
| 经 `run.sh` 调用上述核心命令 | ✅ 全部通过 |

验证环境：macOS（Apple Silicon），Python 3.13，ffmpeg 8.x。
**注意**：验证机未安装剪映，故草稿真机联调与导出触发未做端到端验证。

---

## 八、安全与合规说明

| 检查项 | 结果 |
|--------|------|
| 敏感目录读取（`.ssh` / Keychain / Cookies / `.aws` / token）| ✅ 零命中 |
| 外发网络行为 | ✅ 仅作者自建的局域网导出 Agent（`http://<IP>:8765`）与 TTS 接口，无第三方回传 |
| 危险执行（`eval` / `exec` / 反混淆）| ✅ 未发现；`subprocess` 用途均为 ffmpeg / `open` / 进程管理 |
| 依赖来源 | PyPI 公开包；`playwright` 需额外下载 Chromium（仅网页动效功能需要，可跳过）|

---

## 九、关于「在平台内使用」

部分 AI 客户端（如豆包 macOS 客户端）**不加载本地自定义 Python Skill** —— 其智能体工作区
`~/.doubao/.../agent_mode/workspace/.user_skills` 为空目录，且「工作任务」的本地电脑模式与虚拟桌面为 Windows 独占能力。

因此在这类平台上使用本 Skill 的正确方式是**本地安装运行**，而非依赖平台内置能力。
