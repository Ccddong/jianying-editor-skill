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
| `tools/export/macos_exporter.py` | **新增**：macOS 原生导出辅助（AppleScript UI 自动化），支持 `--list` / `--dry-run` / `--diagnose` |
| `setup_macos.sh` | **新增**：一键安装与自检脚本（默认在 `<SKILL_ROOT>/.venv` 建隔离环境）|
| `run.sh` | **新增**：统一运行入口，自动探测解释器并注入 `JY_SKILL_ROOT` 与 PATH |

### 装好剪映后的真机联调又发现两处 macOS 兼容缺陷

上述三处修完后 Skill 已可运行，但在**真机（剪映 macOS 11.4.2）联调**时又暴露两个更细的兼容问题，一并修复：

| # | 缺陷 | 根因 | 修复 |
|:-:|------|------|------|
| 4 | 草稿虽被剪映登记，但 `draft_meta_info.json` 的 `draft_name` / `draft_fold_path` / `draft_root_path` / `tm_duration` **全为空** | 上游 `vendor/pyJianYingDraft/draft_folder.py` 只把 `assets/draft_meta_info.json` 当**静态模板整份复制**，从不填充动态字段 | `jy_wrapper.save()` 新增 `_patch_draft_meta_fields()`，保存后回填名称、绝对路径、根目录与总时长 |
| 5 | 剪映索引 `root_meta_info.json` 的 `draft_json_file` 指向 **`draft_info.json`**，而本库生成的是 **`draft_content.json`**（Windows 命名）| 两平台草稿内容文件名不同 | macOS 上保存时同步写出一份 `draft_info.json`；`draft_inspector.py` 改为优先读它 |

另一个易踩的坑：**macOS 版剪映的 .app 目录名是 `VideoFusion-macOS.app`（bundle id `com.lemon.lvpro`），不是 `JianyingPro.app`**。
仅按目录名探测会误判为「未安装」。现在统一改为 **bundle id 优先 + 动态扫描**，并处理了「同一台机器并存多份剪映」时选中旧副本的问题（`/Applications` 优先）。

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

**路径 A · 手动导出（最稳，默认推荐）**
生成草稿后用剪映打开，右上角「导出」。Skill 会打印草稿路径并自动在 Finder 中定位。
真机实测：剪映 macOS 11.4.2 能**自动发现并登记**该 Skill 生成的草稿（见第七节）。

**路径 B · macOS 原生辅助（实验性，本次新增）**
```bash
bash run.sh tools/export/macos_exporter.py --diagnose   # 先诊断链路
bash run.sh tools/export/macos_exporter.py --list
bash run.sh tools/export/macos_exporter.py --name "草稿名" --output ~/Desktop/out.mp4 --dry-run
bash run.sh tools/export/macos_exporter.py --name "草稿名" --output ~/Desktop/out.mp4
```

**权限是硬性前提（实测结论）**：剪映 macOS 端**不提供 AppleScript 脚本接口**（无 `sdef`），
因此只能通过 `System Events` 注入 ⌘E 键盘事件，而键盘事件注入**必须**有辅助功能权限。
实测在未授权状态下报错：

```
execution error: “System Events”遇到一个错误：发生权限违例。 (-10004)
```

授权步骤（一次性，需手动，脚本无法代做）：

1. **系统设置 → 隐私与安全性 → 辅助功能** → 勾选运行脚本的程序（终端 / Python / 所用 Agent 客户端）
2. **系统设置 → 隐私与安全性 → 自动化** → 允许该程序控制「**系统事件**」
3. **完全退出并重启该程序**（TCC 权限在进程启动时加载，不重启不生效）

授权后用 `--diagnose` 复查，`[3] 自动化权限` 应显示 ✅。若你的环境不便授权，用路径 A 即可 ——
草稿生成、素材、字幕、特效等全部自动化能力都不受影响，只有「最后点一下导出」需要手动。

**路径 C · 远程 Windows Export Agent（上游方案）**
在 Windows 机器上运行 `scripts/core/windows_export_agent.py`，macOS 侧指定：
```python
project.export_video("out.mp4", remote_host="http://<Windows-IP>:8765")
```

---

## 七、验证记录

### 7.1 基础环境（未装剪映时已完成）

| 项目 | 结果 |
|------|------|
| 全量语法校验（scripts/examples/tools/references）| ✅ 通过 |
| `jy_wrapper` 导入 | ✅ 成功，`is_macos = True` |
| 依赖安装 | ✅ 成功，`uiautomation` 被正确跳过 |
| `api_validator.py --json` | ✅ `{"ok": true}` |
| `draft_inspector.py list` | ✅ 正确枚举草稿 |
| `asset_search.py "复古" -c filters` | ✅ 返回滤镜列表 |
| 经 `run.sh` 调用上述核心命令 | ✅ 全部通过 |

### 7.2 真机联调（剪映专业版 macOS 11.4.2 已安装）

测试草稿：`Mac真机联调`，含视频（1920×1080）+ 音频 + 动画文本三条轨道。

| 项目 | 结果 | 证据 |
|------|:----:|------|
| 剪映 App 探测 | ✅ | 按 bundle id 定位到 `/Applications/VideoFusion-macOS.app` v11.4.2 |
| 草稿生成与落盘 | ✅ | `draft_content.json` 13.5 KB + `draft_info.json` 13.5 KB + `draft_meta_info.json` |
| 元信息字段回填 | ✅ | `tm_duration = 5185000`（5.185s，与音频轨道一致）|
| 素材解析 | ✅ | `draft_inspector summary`：videos 1 / audios 1 / texts 1 / speeds 2 |
| **剪映识别草稿** | ✅ | 剪映写入 `Projects/com.lveditor.draft/root_meta_info.json`，草稿登记于 `all_draft_store`，`streaming_edit_draft_ready = true` |
| 剪映接管与回写 | ✅ | 剪映为草稿分配新 `draft_id`，并回填 `draft_name` / `draft_fold_path` / `draft_root_path` |
| 环境自检覆盖剪映 | ✅ | `api_validator --json` → `jianying: {installed: true, app_version: "11.4.2", ...}` |
| **自动导出（⌘E 触发）** | ⚠️ 未完成 | 缺「辅助功能」授权，`System Events` 返回 -10004（详见第六节路径 B）|
| 剪映内打开草稿的画面表现 | ⏳ 待人工确认 | 需要你点开草稿查看；程序化验证已到「剪映登记成功」这一步 |

验证环境：macOS（Apple Silicon），Python 3.13.12，ffmpeg 8.1，剪映专业版 11.4.2。

### 7.3 可复跑的自检（推荐在换机 / 升级剪映后执行）

上表是**一次性的人工验证记录**；日常自检请用仓库自带脚本，它把这套检查固化了下来：

```bash
bash run.sh examples/verify_macos_draft.py            # 保留草稿，便于人工打开确认
bash run.sh examples/verify_macos_draft.py --clean    # 跑完自动清理
```

脚本会：生成含视频 + 音频 + 动画文本的草稿 → 校验 `draft_info.json` / `draft_content.json` 双写是否正常
→ 校验 `draft_meta_info.json` 的 `draft_name` / `draft_fold_path` / `draft_root_path` / `tm_duration` 是否已填
→ 打印下一步的人工确认指引。退出码 `0` 表示全部通过，`1` 表示字段缺失，`2` 表示前置条件不满足。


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
