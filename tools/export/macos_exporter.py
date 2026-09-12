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

APP_CANDIDATES = [
    "/Applications/JianyingPro.app",
    "/Applications/剪映专业版.app",
    os.path.expanduser("~/Applications/JianyingPro.app"),
    os.path.expanduser("~/Applications/剪映专业版.app"),
]

PROCESS_NAMES = ["JianyingPro", "剪映专业版", "CapCut"]


# --------------------------------------------------------------------------
# 环境探测
# --------------------------------------------------------------------------

def assert_macos() -> None:
    if sys.platform != "darwin":
        print("[中止] 本模块仅在 macOS 上可用（当前平台: %s）" % sys.platform)
        raise SystemExit(2)


def find_app() -> str | None:
    for path in APP_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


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
        d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))
    )


def is_running() -> bool:
    for name in PROCESS_NAMES:
        try:
            res = subprocess.run(
                ["pgrep", "-x", name], capture_output=True, text=True, timeout=5
            )
            if res.returncode == 0 and res.stdout.strip():
                return True
        except Exception:
            continue
    return False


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


def check_permission(app_name: str) -> tuple[bool, str]:
    """通过 System Events 读取进程列表，验证自动化权限是否已授予。"""
    script = 'tell application "System Events" to get name of every process'
    code, out, err = osascript(script, timeout=15)
    if code != 0:
        return False, err or "无法访问 System Events（缺少自动化/辅助功能权限）"
    if app_name not in out:
        return False, "剪映进程当前未运行（请先打开剪映并加载草稿）"
    return True, ""


# --------------------------------------------------------------------------
# 导出主流程
# --------------------------------------------------------------------------

def build_steps(app_name: str, keystroke: str) -> list[tuple[str, str]]:
    return [
        ("激活剪映窗口", 'tell application "%s" to activate' % app_name),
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

    app_name = app_display_name(app_path)
    print("剪映应用: %s" % app_path)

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

    steps = build_steps(app_name, keystroke)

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

    ok, reason = check_permission(app_name)
    if not ok:
        print("[中止] %s" % reason)
        print("       若为权限问题：系统设置 → 隐私与安全性 → 辅助功能 / 自动化")
        print("       勾选你的终端或 Python 解释器后重试。")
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
# CLI
# --------------------------------------------------------------------------

def main() -> int:
    assert_macos()

    parser = argparse.ArgumentParser(
        description="macOS 剪映导出辅助（实验性，AppleScript UI 自动化）"
    )
    parser.add_argument("--list", action="store_true", help="列出可见草稿")
    parser.add_argument("--name", help="草稿名称")
    parser.add_argument("--output", help="输出 MP4 路径")
    parser.add_argument("--keystroke", default="e", help="导出快捷键（默认 e，即 ⌘E）")
    parser.add_argument("--timeout", type=int, default=600, help="等待导出完成的最长秒数")
    parser.add_argument("--dry-run", action="store_true", help="只打印动作，不执行")
    args = parser.parse_args()

    if args.list:
        root = drafts_root()
        drafts = list_drafts()
        print("草稿目录: %s" % root)
        if not drafts:
            print("(未发现草稿)")
        else:
            print("草稿数量: %d" % len(drafts))
            for i, d in enumerate(drafts, 1):
                print("  %d. %s" % (i, d))
        app = find_app()
        print("剪映应用: %s" % (app or "(未安装)"))
        print("剪映运行中: %s" % ("是" if is_running() else "否"))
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
