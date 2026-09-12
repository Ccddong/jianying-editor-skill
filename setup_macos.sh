#!/usr/bin/env bash
# =============================================================
# jianying-editor Skill —— macOS 一键安装与自检
#
# 作用：
#   1. 创建/复用隔离 venv（默认放在 Skill 目录下的 .venv）
#   2. 安装跨平台依赖（uiautomation 已被平台标记自动跳过）
#   3. 语法校验 + 导入自检 + 可选依赖检查
#
# 用法：
#   bash setup_macos.sh
#   JY_VENV=/path/to/venv  bash setup_macos.sh     # 自定义环境位置
#   JY_BOOT_PYTHON=/path/to/python3 bash setup_macos.sh
# =============================================================
set -euo pipefail

SKILL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${JY_VENV:-$SKILL_ROOT/.venv}"

echo "== jianying-editor · macOS 安装 =="
echo "Skill 根目录: $SKILL_ROOT"
echo

# ---------- 1. 选择引导解释器 ----------
BOOT=""
for candidate in \
  "${JY_BOOT_PYTHON:-}" \
  "$(command -v python3 || true)" \
  "/opt/homebrew/bin/python3" \
  "/usr/local/bin/python3"; do
  if [ -n "$candidate" ] && [ -x "$candidate" ]; then
    BOOT="$candidate"
    break
  fi
done
if [ -z "$BOOT" ]; then
  echo "[失败] 未找到可用的 python3，请先安装 Python 3.9+（推荐: brew install python）"
  exit 1
fi
echo "引导解释器: $BOOT ($("$BOOT" -V 2>&1))"

# ---------- 2. 创建/复用 venv ----------
if [ ! -x "$VENV/bin/python" ]; then
  echo "[1/5] 创建隔离环境: $VENV"
  "$BOOT" -m venv "$VENV"
else
  echo "[1/5] 复用已存在环境: $VENV"
fi
PY="$VENV/bin/python"

# ---------- 3. 安装依赖 ----------
echo "[2/5] 安装依赖（uiautomation 为 Windows-only，已按平台标记跳过）"
"$PY" -m pip install --upgrade pip -q
"$PY" -m pip install -q -r "$SKILL_ROOT/requirements.txt"

# ---------- 4. 语法校验 ----------
echo "[3/5] 语法校验"
"$PY" -m compileall -q "$SKILL_ROOT/scripts" "$SKILL_ROOT/examples" "$SKILL_ROOT/tools"
echo "      语法全部通过"

# ---------- 5. 导入自检 ----------
echo "[4/5] 导入自检"
(
  cd "$SKILL_ROOT/scripts"
  "$PY" - <<'PYEOF'
import sys
sys.path.insert(0, ".")
from jy_wrapper import JyProject
print("      jy_wrapper 导入成功 · is_macos =", JyProject.is_macos())
PYEOF
)

echo "[5/5] 可选依赖检查"
if command -v ffmpeg >/dev/null 2>&1; then
  echo "      ffmpeg: $(ffmpeg -version 2>/dev/null | head -1)"
else
  echo "      ffmpeg: 未找到（录屏与时长解析需要，建议 brew install ffmpeg）"
fi
if command -v ffprobe >/dev/null 2>&1; then
  echo "      ffprobe: 已就位"
else
  echo "      ffprobe: 未找到（时长解析回退可能失败）"
fi

cat <<EOF

== 安装完成 ==
解释器: $PY

推荐直接用统一入口运行（自动定位解释器，无需手写路径）:
  bash "$SKILL_ROOT/run.sh" --doctor                              # 环境诊断
  bash "$SKILL_ROOT/run.sh" scripts/api_validator.py --json        # 环境自检
  bash "$SKILL_ROOT/run.sh" scripts/draft_inspector.py list --limit 20
  bash "$SKILL_ROOT/run.sh" scripts/asset_search.py "复古" -c filters
  bash "$SKILL_ROOT/run.sh" tools/export/macos_exporter.py --list

直接调用解释器亦可（需自行导出 JY_SKILL_ROOT）:
  export JY_SKILL_ROOT="$SKILL_ROOT"
  $PY $SKILL_ROOT/scripts/api_validator.py --json
EOF
