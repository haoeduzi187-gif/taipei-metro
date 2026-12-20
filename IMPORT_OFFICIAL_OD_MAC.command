#!/bin/bash
set -e
cd "$(dirname "$0")"
echo "================================================"
echo "METRO PULSE TAIPEI - 官方 OD 歷史資料匯入"
echo "================================================"
if ! command -v python3 >/dev/null 2>&1; then
  echo "找不到 python3。請先安裝 Python 3.10 或更新版本。"
  read -r -p "按 Enter 結束..."
  exit 1
fi
if [ ! -x ".venv/bin/python" ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/import_official_od.py "$@"
echo "\n官方 OD 資料匯入流程完成。"
read -r -p "按 Enter 結束..."
