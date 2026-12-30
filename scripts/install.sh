#!/usr/bin/env bash
# 灵素 Lingshu 一键安装脚本（Linux / macOS）
# 功能：在仓库目录下创建独立虚拟环境 .venv，安装依赖与灵素，并运行环境自检。
# 不会修改系统 Python；不想用时删除 .venv 即可。
set -euo pipefail

cd "$(dirname "$0")/.."
REPO_DIR="$(pwd)"
PYTHON_BIN="${PYTHON:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "[错误] 找不到 Python（$PYTHON_BIN）。请先安装 Python 3.9+，或用环境变量 PYTHON 指定解释器。" >&2
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)'; then
  echo "[错误] 需要 Python 3.9 及以上，当前：$("$PYTHON_BIN" --version 2>&1)" >&2
  exit 1
fi

if [ ! -d "$REPO_DIR/.venv" ]; then
  echo "[1/4] 创建虚拟环境 .venv ..."
  "$PYTHON_BIN" -m venv "$REPO_DIR/.venv"
else
  echo "[1/4] 复用已有虚拟环境 .venv"
fi

# shellcheck disable=SC1091
source "$REPO_DIR/.venv/bin/activate"

echo "[2/4] 升级 pip ..."
python -m pip install --upgrade pip >/dev/null

echo "[3/4] 安装灵素及依赖（首次较慢，请耐心等待）..."
if [ -n "${LINGSHU_WHEEL:-}" ] && [ -f "${LINGSHU_WHEEL}" ]; then
  python -m pip install "${LINGSHU_WHEEL}"
else
  python -m pip install -e "$REPO_DIR"
fi

echo "[4/4] 环境自检 ..."
set +e
lingshu doctor
DOCTOR_RC=$?
set -e
if [ "$DOCTOR_RC" -ne 0 ]; then
  echo ""
  echo "[提示] 部分在线接口不可达（doctor 返回 $DOCTOR_RC），不影响本地处方分析（lingshu rx run）。"
  echo "       网络恢复后可重新运行：source \"$REPO_DIR/.venv/bin/activate\" && lingshu doctor"
fi

echo ""
echo "✅ 安装完成。以后每次使用前先激活虚拟环境："
echo "   source \"$REPO_DIR/.venv/bin/activate\""
echo ""
echo "开始体验："
echo "   lingshu --version"
echo "   lingshu np demo --disease \"diabetic nephropathy\" --out ./out"
echo "   lingshu rx demo --out ./rx_out"
echo "   lingshu ui"
echo ""
echo "完整使用说明见：$REPO_DIR/使用说明.md"