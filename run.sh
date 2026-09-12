#!/usr/bin/env bash
# ============================================================
# jianying-editor · 统一运行入口（macOS / Linux）
# ------------------------------------------------------------
# 作用：
#   1. 自动设置 JY_SKILL_ROOT（Skill 内部脚本依赖此变量）
#   2. 自动探测含依赖的解释器（venv 优先，无需手写路径）
#   3. 把 ffmpeg / ffprobe 常见安装位置注入 PATH
#   4. 自动切换到目标脚本所在目录执行
#
# 用法（在任意目录均可）：
#   bash run.sh scripts/draft_inspector.py list --limit 5
#   bash run.sh scripts/api_validator.py --json
#   bash run.sh tools/export/macos_exporter.py --list
#   bash run.sh --doctor        # 环境诊断
#   bash run.sh                 # 交互式 Python（已加载 Skill 依赖）
#
# 解释器探测顺序（可用 JY_PYTHON 显式覆盖）：
#   1) $JY_PYTHON
#   2) <SKILL_ROOT>/.venv/bin/python          ← setup_macos.sh 的默认产物
#   3) WorkBuddy 托管环境 $HOME/.workbuddy/binaries/python/envs/<skill-name>
#   4) PATH 中的 python3（缺依赖时会给出明确提示）
# ============================================================
set -euo pipefail

SKILL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export JY_SKILL_ROOT="$SKILL_ROOT"
SKILL_NAME="$(basename "$SKILL_ROOT")"

usage() {
  sed -n '3,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

# ---------- 解释器探测 ----------
PY=""
for candidate in \
  "${JY_PYTHON:-}" \
  "$SKILL_ROOT/.venv/bin/python" \
  "$HOME/.workbuddy/binaries/python/envs/$SKILL_NAME/bin/python"; do
  if [ -n "$candidate" ] && [ -x "$candidate" ]; then
    PY="$candidate"
    break
  fi
done

IS_FALLBACK=0
if [ -z "$PY" ]; then
  PY="$(command -v python3 || true)"
  IS_FALLBACK=1
  if [ -z "$PY" ]; then
    echo "[中止] 未找到任何 python3，请先安装 Python 3.9+" >&2
    exit 1
  fi
  echo "[警告] 未找到隔离环境，回退到系统解释器: $PY" >&2
  echo "       首次使用请先运行: bash \"$SKILL_ROOT/setup_macos.sh\"" >&2
fi

# ---------- 依赖可用性探测 ----------
# 注意：pyJianYingDraft 是随仓库 vendored 的库（位于 scripts/vendor/），
# 不在 site-packages 中，必须显式注入路径才能 import —— 否则会误报“缺失”。
deps_ok() {
  "$PY" -c "import sys; sys.path[:0]=['$SKILL_ROOT/scripts/vendor','$SKILL_ROOT/scripts']; import pyJianYingDraft, numpy, psutil" >/dev/null 2>&1
}

# ---------- 回退时预检依赖，避免抛出难读的 ImportError ----------
if [ "$IS_FALLBACK" = "1" ] && ! deps_ok; then
  echo "[警告] 该解释器缺少本 Skill 依赖（numpy / psutil 等第三方包）。" >&2
  echo "       请运行: bash \"$SKILL_ROOT/setup_macos.sh\"  或设置 JY_PYTHON 指向正确环境。" >&2
fi

# ---------- ffmpeg / ffprobe 常见安装位置 ----------
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

# ---------- 环境诊断 ----------
if [ "${1:-}" = "--doctor" ]; then
  echo "== jianying-editor 环境诊断 =="
  echo "Skill 根目录 : $SKILL_ROOT"
  echo "解释器       : $PY"
  echo "Python 版本  : $("$PY" -V 2>&1)"
  echo -n "依赖状态     : "
  if deps_ok; then echo "✅ pyJianYingDraft(vendored) + numpy + psutil 可用"; else echo "❌ 缺失（请运行 setup_macos.sh）"; fi
  echo -n "ffmpeg       : "
  command -v ffmpeg >/dev/null 2>&1 && ffmpeg -version 2>/dev/null | head -1 || echo "❌ 未安装（录屏/时长解析需要）"
  echo -n "剪映应用     : "
  JY_APP=""
  for c in "/Applications/VideoFusion-macOS.app" "/Applications/JianyingPro.app" \
           "/Applications/剪映专业版.app" "$HOME/Applications/VideoFusion-macOS.app"; do
    [ -d "$c" ] && { JY_APP="$c"; break; }
  done
  if [ -z "$JY_APP" ]; then
    # 兜底：按 bundle id 用 Spotlight 查找（可覆盖外置卷等自定义位置）
    JY_APP="$(mdfind "kMDItemCFBundleIdentifier == 'com.lemon.lvpro'" 2>/dev/null | head -1)"
  fi
  if [ -n "$JY_APP" ]; then
    JY_VER="$(defaults read "$JY_APP/Contents/Info.plist" CFBundleShortVersionString 2>/dev/null || echo '?')"
    echo "✅ $JY_APP (v$JY_VER)"
  else
    echo "❌ 未安装"
  fi
  echo "草稿目录     : $HOME/Movies/JianyingPro/User Data/Projects/com.lveditor.draft"
  echo "平台         : $(uname -s) $(uname -m)"
  exit 0
fi

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  usage
  exit 0
fi

if [ "$#" -eq 0 ]; then
  echo "jianying-editor 交互环境 | SKILL_ROOT=$SKILL_ROOT"
  exec "$PY"
fi

TARGET="$1"
shift

case "$TARGET" in
  /*) SCRIPT="$TARGET" ;;
  *)  SCRIPT="$SKILL_ROOT/$TARGET" ;;
esac

if [ ! -f "$SCRIPT" ]; then
  echo "[中止] 脚本不存在: $SCRIPT" >&2
  echo "       用法示例: bash run.sh scripts/draft_inspector.py list --limit 5" >&2
  exit 2
fi

cd "$(dirname "$SCRIPT")"
exec "$PY" "$(basename "$SCRIPT")" "$@"
