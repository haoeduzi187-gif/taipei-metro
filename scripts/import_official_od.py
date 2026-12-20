#!/usr/bin/env python3
"""User-friendly importer for the official Taipei Metro monthly OD CSV archive.

This script does not use a live/realtime API. It downloads the official CSV
index from data.taipei, then downloads each monthly CSV linked by that index.
"""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
STATE = ROOT / '.od-state'
MANIFEST = STATE / 'od-manifest.json'
SOURCE = 'https://data.taipei/dataset/detail?id=63f31c7e-7fc3-418b-bd82-b95158755b4d'


def run(command: list[str], label: str) -> None:
    print(f'\n=== {label} ===', flush=True)
    print('執行：' + ' '.join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> int:
    if sys.version_info < (3, 10):
        print('需要 Python 3.10 或更新版本。', file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description='直接匯入臺北捷運官方歷史 OD CSV')
    parser.add_argument('--check-only', action='store_true', help='只檢查官方 CSV 索引，不下載月檔')
    parser.add_argument('--keep-raw', action='store_true', help='保留官方原始月 CSV 到 .cache/od/')
    parser.add_argument('--rebuild', action='store_true', help='清除舊彙整並重新匯入所有官方月份')
    parser.add_argument('--max-months', type=int, default=0, help='限制匯入月份數，僅供測試')
    parser.add_argument('--no-preview', action='store_true', help='匯入後不重新產生 preview.html')
    parser.add_argument('--skip-tests', action='store_true', help='略過匯入前的本機測試')
    args = parser.parse_args()

    try:
        import requests
        from update_od import get_index
    except Exception as exc:
        print(f'缺少必要套件或匯入程式：{exc}', file=sys.stderr)
        print('請先執行：python -m pip install -r requirements.txt', file=sys.stderr)
        return 2

    print('METRO PULSE TAIPEI｜官方 OD 資料匯入', flush=True)
    print('唯一資料來源：' + SOURCE)
    print('方式：下載官方 CSV 索引，再逐月下載索引內的官方 CSV；不串接即時 API。', flush=True)

    session = requests.Session()
    session.headers.update({'User-Agent': 'MetroPulseTaipei/2.0 (student project; official open data importer)'})
    try:
        items = get_index(session)
    except Exception as exc:
        print('\n無法連線取得官方 CSV 索引。請確認電腦網路、DNS 或防火牆後重試。', file=sys.stderr)
        print(f'詳細錯誤：{exc}', file=sys.stderr)
        return 3

    keys = [x['key'] for x in items]
    missing = []
    if keys:
        y, m = int(keys[0][:4]), int(keys[0][4:])
        end_y, end_m = int(keys[-1][:4]), int(keys[-1][4:])
        expected = set()
        while (y, m) <= (end_y, end_m):
            expected.add(f'{y:04d}{m:02d}')
            m += 1
            if m == 13:
                y, m = y + 1, 1
        missing = sorted(expected - set(keys))
    print(f'\n官方索引月份數：{len(items)}')
    print(f'資料起始月份：{keys[0] if keys else "無"}')
    print(f'最新公布月份：{keys[-1] if keys else "無"}')
    print(f'索引缺漏月份：{", ".join(missing) if missing else "無"}')
    if not keys or keys[0] > '201701':
        print('警告：索引起始月份晚於預期 201701，請先確認官方資料集。', file=sys.stderr)
    if args.check_only:
        return 0

    if not args.skip_tests:
        run([sys.executable, 'scripts/test_od_pipeline.py'], '匯入前資料處理測試')

    if args.rebuild:
        command = [sys.executable, 'scripts/update_od.py', '--rebuild', '--bootstrap']
    elif MANIFEST.exists():
        command = [sys.executable, 'scripts/update_od.py', '--update']
    else:
        command = [sys.executable, 'scripts/update_od.py', '--bootstrap']
    if args.keep_raw:
        command.append('--keep-raw')
    if args.max_months:
        command += ['--max-months', str(args.max_months)]

    try:
        run(command, '下載及匯入官方 OD 月資料')
    except subprocess.CalledProcessError as exc:
        print('\n官方資料匯入未完成。已處理月份的進度會保留；修復網路或錯誤後，重新執行本程式即可續跑。', file=sys.stderr)
        return exc.returncode or 1

    status_path = DATA / 'od-status.json'
    status = json.loads(status_path.read_text(encoding='utf-8')) if status_path.exists() else {}
    if not status.get('available'):
        print('匯入結束，但尚未產生可用的 OD profile。請檢查 data/od-status.json。', file=sys.stderr)
        return 4

    if not args.no_preview:
        run([sys.executable, 'scripts/build_preview.py'], '重新產生單檔預覽')

    print('\n=== 官方資料匯入摘要 ===')
    print(f"資料涵蓋：{status.get('coverage_start')} 至 {status.get('coverage_end')}")
    print(f"已處理月份：{status.get('processed_months')}")
    print(f"有效 OD 列數：{status.get('valid_od_rows'):,}")
    print(f"路徑匹配率：{(status.get('route_match_rate') or 0) * 100:.1f}%")
    print(f"profile 數量：{status.get('profile_rows'):,}")
    print(f"最後更新：{status.get('updated_at')}")
    print('\n完成。網站現在使用由北捷官方 OD CSV 整理而來的歷史統計資料。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
