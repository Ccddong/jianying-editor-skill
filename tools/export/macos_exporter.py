#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
macOS 导出辅助（实验性）

背景
----
剪映专业版 macOS 端未提供 CLI 或自动化 API。上游 Skill 在 macOS 上原本只有两条路：
  1) 远程 Windows Export Agent（scripts/core/windows_export_agent.py）
  2) 手动导出（scripts/core/macos_ops.py 的 MacOSExportGuide）

本模块补上第三条：在 macOS 本机通过 AppleScript / System Events 触发导出，
并在导出后校验输出文件是否落盘。

前置条件
-------
1. 已安装剪映专业版
2. 系统设置 → 隐私与安全性：
   - 「辅助功能」中勾选你的终端 / Python 解释器
   - 「自动化」中允许控制「剪映专业版」与「系统事件」
3. 剪映处于可交互状态；建议先手动在剪映中打开目标草稿

已知限制（务必阅读）
------------------
- 依赖图形界面，无法在无头环境运行
- 剪映版本升级可能改变快捷键或 UI，导致触发失败
- 默认使用 ⌘E（可被 --keystroke 覆盖）
- 作者未在真机上验证全部剪映版本，请先用 --dry-run 检查动作

用法
----
  python macos_exporter.py --list
  python macos_exporter.py --name "MyDraft" --output ~/Desktop/out.mp4 --dry-run
  python macos_exporter.py --name "MyDraft" --output ~/Desktop/out.mp4 --timeout 900
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

# 剪映各端的 bundle id。macOS 版剪映的 bundle id 为 com.lemon.lvpro，
# 但 .app 目录名是 VideoFusion-macOS（不是 JianyingPro），仅靠目录名探测会漏判。
BUNDLE_IDS = [
    "com.lemon.lvpro",   # 剪映专业版 (macOS / Windows 桌面端)
    "com.lemon.lv",      # CapCut
    "com.lemon.capcut",  # CapCut 备用
]

APP_CANDIDATES = [
    "/Applications/VideoFusion-macOS.app",
    "/Applications/JianyingPro.app",
    "/Applications/剪映专业版.app",
    os.path.expanduser("~/Applications/VideoFusion-macOS.app"),
    os.path.expanduser("~/Applications/JianyingPro.app"),
    os.path.expanduser("~/Applications/剪映专业版.app"),
]

# 进程名（pgrep -x 用完整进程名匹配，不做 15 字符截断）。
PROCESS_NAMES = ["VideoFusion-macOS", "JianyingPro", "剪映专业版", "CapCut"]


# --------------------------------------------------------------------------
# 环境探测
# --------------------------------------------------------------------------

def assert_macos() -> None:
    if sys.platform != "darwin":
        print("[中止] 本模块仅在 macOS 上可用（当前平台: %s）" % sys.platform)
        raise SystemExit(2)


def read_bundle_id(app_path: str) -> str | None:
    """读取 .app 的 CFBundleIdentifier（不依赖 plistlib 对二进制的兼容性）。"""
    plist = os.path.join(app_path, "Contents", "Info.plist")
    if not os.path.isfile(plist):
        return None
    try:
        import plistlib

        with open(plist, "rb") as fh:
            return plistlib.load(fh).get("CFBundleIdentifier")
    except Exception:
        try:
            res = subprocess.run(
                ["defaults", "read", plist, "CFBundleIdentifier"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return res.stdout.strip() or None
        except Exception:
            return None


def read_app_version(app_path: str) -> str | None:
    plist = os.path.join(app_path, "Contents", "Info.plist")
    if not os.path.isfile(plist):
        return None
    try:
        import plistlib

        with open(plist, "rb") as fh:
            d = plistlib.load(fh)
        return d.get("CFBundleShortVersionString") or d.get("CFBundleVersion")
    except Exception:
        return None


def _find_by_bundle_id() -> str | None:
    """用 Spotlight 按 bundle id 定位剪映——可覆盖任意安装位置。

    注意：同一台机器上可能并存多份剪映（例如 /Applications 与移动硬盘各一份），
    mdfind 的返回顺序不保证，因此显式按「标准位置优先」排序，避免选中旧副本。
    """
    hits: list[str] = []
    for bid in BUNDLE_IDS:
        try:
            res = subprocess.run(
                ["mdfind", "kMDItemCFBundleIdentifier == '%s'" % bid],
                capture_output=True,
                text=True,
                timeout=10,
            )
            for line in (res.stdout or "").splitlines():
                line = line.strip()
                if line.endswith(".app") and os.path.isdir(line):
                    hits.append(line)
        except Exception:
            continue

    if not hits:
        return None

    home_apps = os.path.expanduser("~/Applications") + os.sep

    def rank(path: str) -> int:
        if path.startswith("/Applications/"):
            return 0
        if path.startswith(home_apps):
            return 1
        return 2  # 外置卷 / 其他自定义位置

    return sorted(set(hits), key=lambda p: (rank(p), p))[0]


def find_app() -> str | None:
    """定位剪映 .app。顺序：bundle id 扫描 → 静态候选路径 → 目录名模糊匹配。"""
    app = _find_by_bundle_id()
    if app:
        return app

    for path in APP_CANDIDATES:
        if os.path.exists(path):
            return path

    # 最后兜底：扫 /Applications 下的目录名与自身 bundle id
    for base in ("/Applications", os.path.expanduser("~/Applications")):
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if not name.endswith(".app"):
                continue
            if "video" not in name.lower() and "jianying" not in name.lower() \
                    and "剪映" not in name and "capcut" not in name.lower():
                continue
            full = os.path.join(base, name)
            if read_bundle_id(full) in BUNDLE_IDS:
                return full
    return None


def activate_app(app_path: str) -> str:
    """返回激活用的 AppleScript 语句。优先 bundle id（实测最稳），回退应用名。"""
    bid = read_bundle_id(app_path)
    if bid:
        return 'tell application id "%s" to activate' % bid
    return 'tell application "%s" to activate' % app_display_name(app_path)


def app_display_name(app_path: str) -> str:
    base = os.path.basename(app_path)
    return base[:-4] if base.endswith(".app") else base


def drafts_root() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    skill_root = os.path.abspath(os.path.join(here, "..", ".."))
    scripts_dir = os.path.join(skill_root, "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        from core.macos_ops import get_jianying_drafts_root_macos

        root = get_jianying_drafts_root_macos()
        if root:
            return root
    except Exception:
        pass
    return os.path.expanduser(
        "~/Movies/JianyingPro/User Data/Projects/com.lveditor.draft"
    )


def list_drafts() -> list[str]:
    root = drafts_root()
    if not os.path.isdir(root):
        return []
    return sorted(
        d
        for d in os.listdir(root)
        if not d.startswith(".")  # 排除 .recycle_bin 等剪映内部目录
        and os.path.isdir(os.path.join(root, d))
    )


def running_pids() -> list[int]:
    pids: list[int] = []
    for name in PROCESS_NAMES:
        try:
            res = subprocess.run(
                ["pgrep", "-x", name], capture_output=True, text=True, timeout=5
            )
            if res.returncode == 0:
                pids += [int(x) for x in res.stdout.split() if x.isdigit()]
        except Exception:
            continue
    return sorted(set(pids))


def is_running() -> bool:
    return bool(running_pids())


def automation_permission_ok() -> tuple[bool, str]:
    """探测「自动化」权限：能否通过 System Events 读取进程列表。

    返回值 (ok, 说明)。失败时给出 -10004 等错误原文，便于区分
    TCC 未授权与沙箱限制。
    """
    script = 'tell application "System Events" to get name of every process'
    code, out, err = osascript(script, timeout=15)
    if code == 0 and out:
        return True, ""
    return False, err or ("无法访问 System Events（返回码 %s）" % code)


def check_permission() -> tuple[bool, str]:
    ok, err = automation_permission_ok()
    if not ok:
        return False, err
    if not is_running():
        return False, "剪映进程当前未运行（请先打开剪映并加载草稿）"
    return True, ""


# --------------------------------------------------------------------------
# AppleScript 执行
# --------------------------------------------------------------------------

def osascript(script: str, timeout: int = 30) -> tuple[int, str, str]:
    try:
        res = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return res.returncode, (res.stdout or "").strip(), (res.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", "osascript 超时"
    except Exception as exc:  # pragma: no cover
        return 1, "", str(exc)


# --------------------------------------------------------------------------
# 导出主流程
# --------------------------------------------------------------------------

def build_steps(app_path: str, keystroke: str) -> list[tuple[str, str]]:
    return [
        ("激活剪映窗口", activate_app(app_path)),
        ("等待窗口就绪", "delay 1.5"),
        (
            "触发导出快捷键 %s" % keystroke,
            'tell application "System Events" to keystroke "%s" using command down'
            % keystroke,
        ),
        ("等待导出面板出现", "delay 2.0"),
    ]


def wait_for_output(output_path: str, timeout: int, poll: float = 3.0) -> bool:
    """等待输出文件出现且大小稳定。"""
    deadline = time.time() + timeout
    last_size = -1
    stable_hits = 0
    while time.time() < deadline:
        if os.path.exists(output_path):
            size = os.path.getsize(output_path)
            if size > 0 and size == last_size:
                stable_hits += 1
                if stable_hits >= 3:
                    return True
            else:
                stable_hits = 0
            last_size = size
        time.sleep(poll)
    return os.path.exists(output_path) and os.path.getsize(output_path) > 0


def export(name: str, output: str, keystroke: str, timeout: int, dry_run: bool) -> int:
    app_path = find_app()
    if not app_path:
        if dry_run:
            app_path = APP_CANDIDATES[0]
            print("[dry-run] 未检测到剪映安装，按默认应用名推演动作。")
        else:
            print("[中止] 未找到剪映专业版，请先安装剪映。")
            print("       候选路径: %s" % ", ".join(APP_CANDIDATES))
            return 2

    print("剪映应用: %s" % app_path)
    print("          版本 %s / bundle id %s"
          % (read_app_version(app_path) or "?", read_bundle_id(app_path) or "?"))

    root = drafts_root()
    draft_path = os.path.join(root, name)
    if not os.path.isdir(draft_path):
        print("[中止] 未找到草稿 '%s'" % name)
        print("       草稿目录: %s" % root)
        available = list_drafts()
        if available:
            print("       现有草稿: %s" % ", ".join(available[:10]))
        return 2
    print("目标草稿: %s" % draft_path)

    output = os.path.abspath(os.path.expanduser(output))
    out_dir = os.path.dirname(output)
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    print("输出路径: %s" % output)

    if os.path.exists(output):
        print("[提示] 输出文件已存在，将被剪映覆盖。")

    steps = build_steps(app_path, keystroke)

    if dry_run:
        print("\n[dry-run] 将要执行的 AppleScript 动作：")
        for idx, (desc, script) in enumerate(steps, 1):
            print("  %d. %s" % (idx, desc))
            print("     osascript -e '%s'" % script)
        print("\n[dry-run] 未执行任何操作。")
        return 0

    # 前置检查
    if not is_running():
        print("[中止] 剪映当前未运行。")
        print("       请先打开剪映并加载草稿 '%s'，然后重新运行本命令。" % name)
        return 2

    ok, reason = check_permission()
    if not ok:
        print("[中止] %s" % reason)
        print("       原因：macOS 的键盘事件注入需要「自动化」权限（System Events）。")
        print("       修复：系统设置 → 隐私与安全性 → 自动化 → 允许你的终端/Python 控制")
        print("             「系统事件」；同时在「辅助功能」中勾选同一程序。")
        print("       授权后需完全退出并重启该终端程序，权限才会生效。")
        return 2

    print("\n[执行] 开始 AppleScript 导出流程（请勿操作键鼠）…")
    for desc, script in steps:
        code, out, err = osascript(script)
        if code != 0:
            print("[失败] %s: %s" % (desc, err))
            return 1
        print("  ✓ %s" % desc)

    print("\n[等待] 等待导出完成（最长 %d 秒）…" % timeout)
    print("       若剪映弹出导出设置对话框，请在剪映中点「导出」确认。")
    if wait_for_output(output, timeout):
        size_mb = os.path.getsize(output) / 1024 / 1024
        print("\n[完成] 导出成功: %s (%.2f MB)" % (output, size_mb))
        return 0

    print("\n[超时] 未检测到有效输出文件: %s" % output)
    print("       可能原因：快捷键不适用于当前剪映版本 / 导出对话框被取消 / 草稿未打开。")
    print("       建议改用 --dry-run 检查动作，或在剪映中手动导出。")
    return 1


# --------------------------------------------------------------------------
# 诊断
# --------------------------------------------------------------------------

def diagnose() -> int:
    """一次性报告导出链路的所有前置条件，便于定位卡点。"""
    print("=== macOS 剪映导出链路诊断 ===")
    print("平台: %s" % sys.platform)

    app = find_app()
    print("\n[1] 剪映应用")
    if app:
        print("    ✅ %s" % app)
        print("       版本 %s / bundle id %s"
              % (read_app_version(app) or "?", read_bundle_id(app) or "?"))
    else:
        print("    ❌ 未找到剪映（已尝试 bundle id 扫描与候选路径）")
        print("       候选: %s" % ", ".join(APP_CANDIDATES))

    print("\n[2] 运行状态")
    pids = running_pids()
    print("    %s%s" % ("✅ 运行中" if pids else "⚠️ 未运行（导出前需先打开剪映）",
                       (" PID=%s" % ",".join(map(str, pids))) if pids else ""))

    print("\n[3] 自动化权限（System Events 键盘事件注入）")
    ok, err = automation_permission_ok()
    if ok:
        print("    ✅ 可用")
    else:
        print("    ❌ 不可用: %s" % err)
        print("       修复: 系统设置 → 隐私与安全性 → 自动化 → 勾选允许控制「系统事件」")
        print("             并在「辅助功能」中勾选同一终端/Python 程序；改完须重启该程序")

    print("\n[4] 草稿目录")
    root = drafts_root()
    if os.path.isdir(root):
        writable = os.access(root, os.W_OK)
        print("    ✅ %s" % root)
        print("       可写: %s / 草稿数: %d"
              % ("是" if writable else "否", len(list_drafts())))
    else:
        print("    ❌ 不存在: %s" % root)
        print("       （剪映首次启动后会自动创建）")

    print("\n[5] 外部依赖")
    for tool in ("ffmpeg", "ffprobe"):
        res = subprocess.run(["which", tool], capture_output=True, text=True)
        print("    %-8s %s" % (tool, res.stdout.strip() or "❌ 未找到"))

    print("\n[6] 剪映自带接口")
    print("    标准 AppleScript 字典(sdef): %s"
          % ("有" if os.path.exists(os.path.join(app or "", "Contents", "Resources", "*.sdef"))
             else "无（须用 System Events UI 自动化，故依赖上述权限）"))

    ok_all = bool(app) and ok and os.path.isdir(root)
    print("\n=== 结论: %s ===" % ("链路就绪，可执行导出" if ok_all
                                  else "存在阻断项，见上文 ❌/⚠️"))
    return 0 if ok_all else 2


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main() -> int:
    assert_macos()

    parser = argparse.ArgumentParser(
        description="macOS 剪映导出辅助（实验性，AppleScript UI 自动化）"
    )
    parser.add_argument("--list", action="store_true", help="列出可见草稿并报告剪映状态")
    parser.add_argument("--diagnose", action="store_true",
                        help="诊断导出链路（应用/版本/进程/自动化权限/草稿目录）")
    parser.add_argument("--name", help="草稿名称")
    parser.add_argument("--output", help="输出 MP4 路径")
    parser.add_argument("--keystroke", default="e", help="导出快捷键（默认 e，即 ⌘E）")
    parser.add_argument("--timeout", type=int, default=600, help="等待导出完成的最长秒数")
    parser.add_argument("--dry-run", action="store_true", help="只打印动作，不执行")
    args = parser.parse_args()

    if args.diagnose:
        return diagnose()

    if args.list:
        app = find_app()
        print("剪映应用: %s" % (app or "(未安装)"))
        if app:
            print("          版本 %s / bundle id %s"
                  % (read_app_version(app) or "?", read_bundle_id(app) or "?"))
        pids = running_pids()
        print("剪映运行中: %s%s" % ("是" if pids else "否",
                                   (" (PID %s)" % ",".join(map(str, pids))) if pids else ""))
        ok, err = automation_permission_ok()
        print("自动化权限: %s" % ("✅ 可用" if ok else "❌ 不可用 — %s" % err))
        root = drafts_root()
        drafts = list_drafts()
        print("草稿目录: %s" % root)
        if not drafts:
            print("(未发现草稿)")
        else:
            print("草稿数量: %d" % len(drafts))
            for i, d in enumerate(drafts, 1):
                print("  %d. %s" % (i, d))
        return 0

    if not args.name or not args.output:
        parser.error("需要同时提供 --name 与 --output（或使用 --list）")

    return export(
        name=args.name,
        output=args.output,
        keystroke=args.keystroke,
        timeout=args.timeout,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
