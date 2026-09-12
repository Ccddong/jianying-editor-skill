import argparse
import os
import subprocess
import sys

from utils.cli_protocol import emit_result, make_result
from utils.errors import InfraError
from utils.logging_utils import setup_logger

logger = setup_logger("api_validator")


def _bootstrap_import():
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
    try:
        from jy_wrapper import JyProject

        return JyProject
    except ImportError as e:
        raise InfraError(f"Failed to load jy_wrapper: {e}") from e


def check_ffprobe() -> bool:
    try:
        res = subprocess.run(
            ["ffprobe", "-version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        if res.returncode == 0:
            logger.info("FFprobe is installed and available in PATH.")
            return True
    except FileNotFoundError:
        pass
    except Exception as e:
        logger.warning("FFprobe check failed: %s", e)
    logger.warning("FFprobe not found in PATH. Duration fallback may fail for some files.")
    return False


# --------------------------------------------------------------------------
# 剪映安装检测（macOS）
# --------------------------------------------------------------------------

JY_BUNDLE_IDS = ["com.lemon.lvpro", "com.lemon.lv", "com.lemon.capcut"]
JY_APP_CANDIDATES = [
    "/Applications/VideoFusion-macOS.app",
    "/Applications/JianyingPro.app",
    "/Applications/剪映专业版.app",
]
JY_PROCESS_NAMES = ["VideoFusion-macOS", "JianyingPro", "剪映专业版", "CapCut"]


def _find_jy_app() -> str:
    """定位剪映 .app：bundle id 扫描（标准位置优先）→ 静态候选路径。"""
    hits = []
    for bid in JY_BUNDLE_IDS:
        try:
            res = subprocess.run(
                ["mdfind", "kMDItemCFBundleIdentifier == '%s'" % bid],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=10,
            )
            hits += [
                ln.strip()
                for ln in (res.stdout or "").splitlines()
                if ln.strip().endswith(".app") and os.path.isdir(ln.strip())
            ]
        except Exception:
            continue
    if hits:
        # 同一台机器可能并存多份剪映，标准位置优先，避免选中旧副本
        return sorted(
            set(hits), key=lambda p: (0 if p.startswith("/Applications/") else 1, p)
        )[0]
    for p in JY_APP_CANDIDATES:
        if os.path.isdir(p):
            return p
    return ""


def _app_version(app_path: str) -> str:
    try:
        res = subprocess.run(
            ["defaults", "read", os.path.join(app_path, "Contents", "Info.plist"),
             "CFBundleShortVersionString"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5,
        )
        return res.stdout.strip()
    except Exception:
        return ""


def check_jianying() -> dict:
    """检测剪映安装与导出前置条件（仅 macOS 有意义）。"""
    if sys.platform != "darwin":
        return {"platform": sys.platform, "checked": False}

    app = _find_jy_app()
    running = False
    for name in JY_PROCESS_NAMES:
        try:
            if subprocess.run(["pgrep", "-x", name],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=5).returncode == 0:
                running = True
                break
        except Exception:
            continue

    # 自动化权限（导出依赖 System Events 注入快捷键）
    automation_ok = False
    try:
        res = subprocess.run(
            ["osascript", "-e",
             'tell application "System Events" to get name of every process'],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15,
        )
        automation_ok = res.returncode == 0 and bool(res.stdout.strip())
    except Exception:
        automation_ok = False

    drafts_ok = False
    try:
        from core.macos_ops import get_jianying_drafts_root_macos

        root = get_jianying_drafts_root_macos()
        drafts_ok = bool(root) and os.path.isdir(root) and os.access(root, os.W_OK)
    except Exception:
        drafts_ok = False

    info = {
        "platform": sys.platform,
        "checked": True,
        "app_path": app,
        "app_version": _app_version(app) if app else "",
        "installed": bool(app),
        "running": running,
        "drafts_root_writable": drafts_ok,
        "automation_permission": automation_ok,
    }

    if not app:
        logger.warning("剪映未安装 —— 草稿可生成，但无法在剪映中打开或导出。")
    else:
        logger.info("剪映: %s (v%s) 运行中=%s", app, info["app_version"] or "?", running)
    if running and not automation_ok:
        logger.warning(
            "缺少「自动化」权限 —— 自动导出不可用（需在 系统设置→隐私与安全性→自动化 "
            "中允许控制「系统事件」）。草稿生成与编辑不受影响。"
        )
    return info


def run_diagnostic(project_name: str, video_path: str, strict: bool = False) -> tuple[int, dict]:
    try:
        JyProject = _bootstrap_import()
    except InfraError as e:
        return 1, make_result(
            False, "import_failed", str(e), {"project": project_name, "video": video_path}
        )

    logger.info("Starting JianYing skill diagnostic...")
    ffprobe_ok = check_ffprobe()
    jianying_info = check_jianying()
    if strict and not ffprobe_ok:
        return 2, make_result(
            False,
            "ffprobe_missing",
            "ffprobe not found",
            {"project": project_name, "video": video_path},
        )

    video_exists = os.path.exists(video_path)
    if not video_exists:
        logger.warning("Test asset missing at: %s", video_path)
        if strict:
            return 2, make_result(
                False,
                "video_missing",
                "test video does not exist",
                {"project": project_name, "video": video_path},
            )

    try:
        project = JyProject(project_name, overwrite=True)
        seg1 = project.add_media_safe(video_path)
        project.add_text_simple("诊断测试: 检查溢出警告")

        if (
            seg1
            and hasattr(seg1, "material_instance")
            and hasattr(seg1.material_instance, "duration")
        ):
            dur_us = seg1.material_instance.duration
            logger.info("Base video duration: %.2fs", dur_us / 1_000_000)
            project.add_media_safe(
                video_path, source_start=0, duration=f"{(dur_us / 1_000_000) + 10}s"
            )

        logger.info("Testing Timeline Audit warning path...")
        for _ in range(6):
            project.add_media_safe(video_path, source_start="0s", duration="1s")

        save_result = project.save()
        logger.info("Diagnostic completed. Check above logs for warnings.")
        return 0, make_result(
            True,
            "ok",
            "",
            {
                "project": project_name,
                "video": video_path,
                "ffprobe_ok": ffprobe_ok,
                "video_exists": video_exists,
                "jianying": jianying_info,
                "save_result": save_result,
            },
        )
    except Exception as e:
        logger.exception("Diagnostic failed: %s", e)
        return 1, make_result(
            False,
            "exception",
            str(e),
            {
                "project": project_name,
                "video": video_path,
                "ffprobe_ok": ffprobe_ok,
                "video_exists": video_exists,
                "jianying": jianying_info,
            },
        )


def main() -> int:
    current_dir = os.path.dirname(os.path.abspath(__file__))
    skill_root = os.path.dirname(current_dir)
    default_video = os.path.join(skill_root, "assets", "video.mp4")

    parser = argparse.ArgumentParser(description="JianYing Skill API diagnostic")
    parser.add_argument("--project", default="Diagnostic_Test", help="Diagnostic draft name")
    parser.add_argument("--video", default=default_video, help="Path to test video")
    parser.add_argument(
        "--strict", action="store_true", help="Fail if ffprobe or test asset is missing"
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON summary")
    args = parser.parse_args()
    code, summary = run_diagnostic(args.project, args.video, strict=args.strict)
    emit_result(summary, args.json)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
