#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
macOS 草稿真机自检示例（verify_macos_draft.py）

用途：在装好剪映的 macOS 上跑一次，确认本 Skill 生成的草稿能被剪映识别。
覆盖：视频素材 + 音频轨道 + 动画文本 → 保存 → 校验落盘文件与关键字段。

这是「产物可用性」的最小验证闭环。剪映识别与否的权威证据不在屏幕上，而在：
  ~/Movies/JianyingPro/User Data/Projects/com.lveditor.draft/root_meta_info.json
该文件中 all_draft_store 出现你的草稿名即表示剪映已登记（详见 INSTALL-macOS.md）。

用法：
    bash run.sh examples/verify_macos_draft.py
    bash run.sh examples/verify_macos_draft.py --name "MyDraft"
    bash run.sh examples/verify_macos_draft.py --keep      # 保留草稿供人工打开

退出码：0 落盘且字段完整 / 1 落盘但字段缺失 / 2 前置条件不满足
"""

import argparse
import json
import os
import sys

# --- Skill 根目录探测（与其它示例保持一致，支持从任意 cwd 调用）-------------
_here = os.path.dirname(os.path.abspath(__file__))
_env_root = os.getenv("JY_SKILL_ROOT", "").strip()
SKILL_ROOT = next(
    (
        p
        for p in (
            _env_root,
            os.path.dirname(_here),  # examples/ 的上一级
            os.path.abspath(".agent/skills/jianying-editor"),
            os.path.abspath(".trae/skills/jianying-editor"),
            os.path.abspath(".claude/skills/jianying-editor"),
            os.path.abspath("skills/jianying-editor"),
        )
        if p and os.path.exists(os.path.join(p, "scripts", "jy_wrapper.py"))
    ),
    None,
)
if not SKILL_ROOT:
    print("[中止] 未找到 jianying-editor skill 根目录。")
    print("       请设置环境变量 JY_SKILL_ROOT 指向 skill 目录，或用 run.sh 调用。")
    raise SystemExit(2)

sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

from jy_wrapper import JyProject  # noqa: E402

ASSETS = os.path.join(SKILL_ROOT, "assets")

# macOS 草稿根目录（剪映 11.x 实测路径）
DRAFTS_ROOT = os.path.expanduser(
    "~/Movies/JianyingPro/User Data/Projects/com.lveditor.draft"
)


def check_meta_fields(draft_dir: str) -> tuple[bool, dict]:
    """校验 draft_meta_info.json 的关键字段是否已填充。

    上游实现只把该文件当静态模板整份复制，从不填 draft_name / draft_fold_path /
    draft_root_path / tm_duration —— 剪映的草稿列表依赖这些字段，因此这里必须校验。
    """
    meta_path = os.path.join(draft_dir, "draft_meta_info.json")
    if not os.path.exists(meta_path):
        return False, {"_missing_file": meta_path}

    with open(meta_path, encoding="utf-8") as fh:
        meta = json.load(fh)

    keys = (
        "draft_name",
        "draft_fold_path",
        "draft_root_path",
        "tm_duration",
    )
    report = {k: meta.get(k) for k in keys}
    ok = all(report[k] not in ("", 0, None, []) for k in keys)
    report["_duration_sec"] = round((meta.get("tm_duration") or 0) / 1_000_000, 3)
    return ok, report


def main() -> int:
    parser = argparse.ArgumentParser(description="macOS 草稿真机自检")
    parser.add_argument("--name", default="MacDraftSelfCheck", help="草稿名称")
    parser.add_argument(
        "--keep", action="store_true", help="保留草稿（默认保留，此参数仅为显式声明）"
    )
    parser.add_argument(
        "--clean", action="store_true", help="完成后删除测试草稿"
    )
    args = parser.parse_args()

    name = args.name
    video = os.path.join(ASSETS, "video.mp4")
    audio = os.path.join(ASSETS, "audio.mp3")

    for path in (video, audio):
        if not os.path.exists(path):
            print("[中止] 缺少示例素材: %s" % path)
            return 2

    print("Skill 根目录: %s" % SKILL_ROOT)
    print("草稿名称    : %s" % name)
    print()

    # ---- 构建草稿 ----------------------------------------------------------
    print("[1/4] 创建项目")
    project = JyProject(name, overwrite=True)

    print("[2/4] 导入视频素材")
    project.add_media_safe(video, "0s")

    print("[3/4] 添加音频轨道")
    project.add_audio_safe(audio, "0s")

    print("[4/4] 添加动画标题")
    project.add_text_simple(
        "macOS 真机自检", start_time="0.5s", duration="3s", anim_in="复古打字机"
    )

    result = project.save()
    print("\nsave() → %r" % (result,))

    # ---- 校验落盘 ----------------------------------------------------------
    draft_dir = os.path.join(DRAFTS_ROOT, name)
    if not os.path.isdir(draft_dir):
        print("\n[失败] 草稿目录不存在: %s" % draft_dir)
        return 2

    print("\n草稿目录: %s" % draft_dir)
    total = 0
    for dirpath, _dirnames, filenames in os.walk(draft_dir):
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            size = os.path.getsize(fp)
            total += size
            rel = os.path.relpath(fp, draft_dir)
            if size > 1024 or fn.endswith((".json", ".ini")):
                print("  %-40s %8.1f KB" % (rel, size / 1024))
    print("  合计: %.1f KB" % (total / 1024))

    # macOS 需要双写：剪映索引指向 draft_info.json，本库默认写 draft_content.json
    has_info = os.path.exists(os.path.join(draft_dir, "draft_info.json"))
    has_content = os.path.exists(os.path.join(draft_dir, "draft_content.json"))
    print("\n[文件命名]")
    print("  draft_info.json    (macOS 剪映读取): %s" % ("✅" if has_info else "❌"))
    print("  draft_content.json (Windows 命名)  : %s" % ("✅" if has_content else "❌"))

    # ---- 校验 meta 字段 ----------------------------------------------------
    meta_ok, meta_report = check_meta_fields(draft_dir)
    print("\n[draft_meta_info.json 字段]")
    for key, value in meta_report.items():
        if key.startswith("_"):
            continue
        flag = "✅" if value not in ("", 0, None, []) else "⚠️"
        print("  %s %-20s = %r" % (flag, key, value))
    if "_duration_sec" in meta_report:
        print("     %-20s = %s s" % ("(时长)", meta_report["_duration_sec"]))

    # ---- 结论 --------------------------------------------------------------
    print()

    if has_info and meta_ok:
        print("✅ 自检通过：草稿已落盘，命名与元信息符合剪映 macOS 要求。")
        if not args.clean:
            print()
            print("下一步（人工）：")
            print("  1. 打开剪映，草稿列表应出现「%s」" % name)
            print("  2. 权威证据（无需屏幕权限）：")
            print("     grep -c '%s' \"%s/root_meta_info.json\"" % (name, DRAFTS_ROOT))
            print("  3. 确认画面正常后运行一次导出（默认需手动 ⌘E，见 INSTALL-macOS.md）")
        rc = 0
    else:
        print("⚠️ 自检未完全通过：部分文件或字段缺失，剪映可能无法列出该草稿。")
        print("   请核对 scripts/jy_wrapper.py 的 _patch_draft_meta_fields() 是否生效。")
        rc = 1

    if args.clean:
        import shutil

        shutil.rmtree(draft_dir, ignore_errors=True)
        print("\n[已清理] 测试草稿已删除: %s" % draft_dir)

    return rc


if __name__ == "__main__":
    raise SystemExit(main())
