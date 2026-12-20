#!/usr/bin/env python3
"""Download and aggregate the official Taipei Metro monthly OD CSV archive.

No realtime API is used. The data.taipei resource is a downloadable CSV index
whose rows point to the official monthly CSV files hosted by TRTC.
"""
from __future__ import annotations
import argparse, bisect, csv, gzip, heapq, io, json, math, os, re, sys, time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, Tuple
import requests
from supabase_cloud import SupabaseCloud

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
STATE = ROOT / '.od-state'
CACHE = ROOT / '.cache' / 'od'
INDEX_URL = 'https://data.taipei/api/frontstage/tpeod/dataset/resource.download?rid=eb481f58-1238-4cff-8caa-fa7bb20cb4f4'
DATASET_URL = 'https://data.taipei/dataset/detail?id=63f31c7e-7fc3-418b-bd82-b95158755b4d'
SCHEMA_VERSION = 1
# Log-spaced upper bounds retain useful resolution for low and medium station loads.
BIN_UPPER = [0,1,2,3,5,8,12,18,27,40,60,90,135,200,300,450,675,1000,1500,2250,3375,5062,7593,11390,17085,25627,38440,57660,86490,129735,194602,291903,437854]
BIN_COUNT = len(BIN_UPPER) + 1


def norm(value: str) -> str:
    return re.sub(r'\s+', '', re.sub(r'站$', '', str(value or '').strip().replace('臺', '台'))).lower()


def load_network():
    network = json.loads((DATA / 'metro-network.json').read_text(encoding='utf-8'))
    aliases = {}
    for s in network['stations']:
        for name in [s['id'], s.get('name', ''), *(s.get('aliases') or [])]:
            aliases[norm(name)] = s['id']
    graph = defaultdict(list)
    for line in network['lines']:
        for a, b in zip(line['stations'], line['stations'][1:]):
            graph[a].append((b, line['id']))
            graph[b].append((a, line['id']))
    return network, aliases, graph


class Router:
    def __init__(self, graph):
        self.graph = graph
        self.cache = {}

    def minutes(self, start, end):
        key = (start, end)
        if key in self.cache:
            return self.cache[key]
        if start == end:
            self.cache[key] = None
            return None
        q = [(0, start, '', 0)]
        seen = {}
        answer = None
        while q:
            cost, at, last_line, transfers = heapq.heappop(q)
            state = (at, last_line)
            if state in seen:
                continue
            seen[state] = cost
            if at == end:
                # 3 min per station interval + 6 min per transfer + 5 min access buffer.
                answer = cost + 5
                break
            for nxt, line in self.graph.get(at, []):
                transfer = 1 if last_line and last_line != line else 0
                heapq.heappush(q, (cost + 3 + transfer * 6, nxt, line, transfers + transfer))
        self.cache[key] = answer
        self.cache[(end, start)] = answer
        return answer


def get_index(session: requests.Session):
    r = session.get(INDEX_URL, timeout=(20, 120))
    r.raise_for_status()
    text = r.content.decode('utf-8-sig', errors='replace')
    rows = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        year = int(row.get('西元年') or 0)
        month = int(row.get('月') or 0)
        url = (row.get('URL') or '').strip()
        if year and 1 <= month <= 12 and url:
            rows.append({'key': f'{year:04d}{month:02d}', 'year': year, 'month': month, 'url': url})
    return sorted(rows, key=lambda x: x['key'])


def download_file(session: requests.Session, url: str, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 1000:
        return
    # The index currently uses HTTP blob links; HTTPS is preferred where supported.
    secure_url = url.replace('http://tcgmetro.blob.core.windows.net/', 'https://tcgmetro.blob.core.windows.net/')
    tmp = path.with_suffix(path.suffix + '.part')
    last_error = None
    for attempt in range(3):
        try:
            with session.get(secure_url, stream=True, timeout=(30, 180)) as r:
                r.raise_for_status()
                first = b''
                with tmp.open('wb') as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        if not chunk:
                            continue
                        if not first:
                            first = chunk[:500]
                        f.write(chunk)
                if '日期'.encode('utf-8') not in first and b'\xef\xbb\xbf' not in first:
                    raise ValueError(f'下載內容不像 OD CSV：{secure_url}')
            tmp.replace(path)
            return
        except Exception as e:
            last_error = e
            try: tmp.unlink(missing_ok=True)
            except Exception: pass
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f'下載失敗 {url}: {last_error}')


def parse_date(value: str):
    value = str(value or '').strip().replace('-', '/').replace('.', '/')
    for fmt in ('%Y/%m/%d', '%Y/%m/%d %H:%M:%S', '%Y%m%d'):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None


def field_index(headers, candidates):
    lookup = {norm(h): i for i, h in enumerate(headers)}
    for c in candidates:
        if norm(c) in lookup:
            return lookup[norm(c)]
    return None


def read_month(path: Path, month_key: str, aliases, router: Router):
    entry = defaultdict(float)
    arrival = defaultdict(float)
    dates = set()
    active_entry, active_arrival = set(), set()
    active_entry_by_date, active_arrival_by_date = defaultdict(set), defaultdict(set)
    unknown = defaultdict(int)
    stats = {'rows': 0, 'valid_rows': 0, 'mapped_od_rows': 0, 'matched_od_rows': 0, 'unrouted_rows': 0, 'unknown_station_rows': 0, 'people': 0.0}
    with path.open('r', encoding='utf-8-sig', newline='', errors='replace') as f:
        first = f.readline()
        delimiter = '\t' if first.count('\t') > first.count(',') else ','
        headers = next(csv.reader([first], delimiter=delimiter))
        headers = [h.strip().replace('\ufeff', '') for h in headers]
        idx_date = field_index(headers, ['日期', 'Date'])
        idx_hour = field_index(headers, ['時段', '小時', 'Hour'])
        idx_in = field_index(headers, ['進站', '進站站名', 'Origin'])
        idx_out = field_index(headers, ['出站', '出站站名', 'Destination'])
        idx_count = field_index(headers, ['人次', '搭乘人次', 'Count', 'Trips'])
        if None in (idx_date, idx_hour, idx_in, idx_out, idx_count):
            raise ValueError(f'{path.name} 欄位不符：{headers}')
        reader = csv.reader(f, delimiter=delimiter)
        for row in reader:
            if not row or len(row) <= max(idx_date, idx_hour, idx_in, idx_out, idx_count):
                continue
            stats['rows'] += 1
            d = parse_date(row[idx_date])
            if not d or d.strftime('%Y%m') != month_key:
                continue
            try:
                hour = int(float(str(row[idx_hour]).strip()))
                people = float(str(row[idx_count]).replace(',', '').strip())
            except (ValueError, TypeError):
                continue
            if not (0 <= hour <= 23) or not math.isfinite(people) or people < 0:
                continue
            origin_raw, dest_raw = row[idx_in].strip(), row[idx_out].strip()
            origin, dest = aliases.get(norm(origin_raw)), aliases.get(norm(dest_raw))
            if not origin:
                unknown[origin_raw] += 1
                stats['unknown_station_rows'] += 1
            if not dest:
                unknown[dest_raw] += 1
                stats['unknown_station_rows'] += 1
            dates.add(d.isoformat())
            if origin:
                active_entry.add(origin)
                active_entry_by_date[d.isoformat()].add(origin)
            duration = None
            if origin and dest and origin != dest:
                duration = router.minutes(origin, dest)
                if duration is not None:
                    active_arrival.add(dest)
                    active_arrival_by_date[d.isoformat()].add(dest)
            if people == 0:
                continue
            stats['valid_rows'] += 1
            stats['people'] += people
            if origin:
                entry[(d.isoformat(), origin, hour)] += people
            if origin and dest and origin != dest:
                stats['mapped_od_rows'] += 1
                if duration is None:
                    stats['unrouted_rows'] += 1
                    continue
                stats['matched_od_rows'] += 1
                # Official hour is the entry hour. Assume entry minute is uniform in that hour,
                # then distribute the OD count over the likely arrival hour(s).
                whole, rem = divmod(duration, 60)
                base_hour = hour + whole
                first_share = (60 - rem) / 60 if rem else 1.0
                second_share = rem / 60
                # Taipei Metro OD is daily; for last-hour journeys crossing midnight,
                # cap the estimated arrival to 23:00 rather than attributing it to a
                # different source month/day that would be double-counted on incremental updates.
                if base_hour >= 24:
                    base_hour = 23
                    first_share, second_share = 1.0, 0.0
                arrival_hour = base_hour
                arrival[(d.isoformat(), dest, arrival_hour)] += people * first_share
                if second_share:
                    next_hour = base_hour + 1
                    arrival[(d.isoformat(), dest, min(next_hour, 23))] += people * second_share
    if not dates:
        raise ValueError(f'{path.name} 沒有讀到有效日期資料')
    return entry, arrival, sorted(dates), active_entry, active_arrival, active_entry_by_date, active_arrival_by_date, stats, unknown


def hist_key(station, metric, month, weekday, hour):
    return (station, metric, month, weekday, hour)


def bin_index(value):
    return bisect.bisect_left(BIN_UPPER, max(0, value))


def add_hist(hist, key, value):
    row = hist.get(key)
    if row is None:
        row = [0, 0.0] + [0] * BIN_COUNT
        hist[key] = row
    row[0] += 1
    row[1] += float(value)
    row[2 + bin_index(value)] += 1


def hist_quantile(row, q):
    if not row or row[0] <= 0:
        return 0.0
    target = max(0, math.ceil(q * row[0]) - 1)
    cumulative = 0
    bins = row[2:]
    for i, count in enumerate(bins):
        cumulative += count
        if cumulative > target:
            if i == 0: return 0.0
            if i == 1: return 1.0
            if i < len(BIN_UPPER): return (BIN_UPPER[i-1] + BIN_UPPER[i]) / 2
            return BIN_UPPER[-1] * 1.25
    return 0.0


def hist_median(row):
    return hist_quantile(row, .5)


def backtest_one(backtest, hour, actual, predicted):
    band = 'early' if 5 <= hour < 11 else 'midday' if 11 <= hour < 17 else 'evening' if 17 <= hour < 23 else 'overnight'
    for key in ('overall', band):
        m = backtest.setdefault(key, {'observations': 0, 'absolute_error_sum': 0.0, 'actual_sum': 0.0, 'squared_error_sum': 0.0})
        err = abs(actual - predicted)
        m['observations'] += 1
        m['absolute_error_sum'] += err
        m['actual_sum'] += actual
        m['squared_error_sum'] += (actual - predicted) ** 2


def process_month(path, month_key, hist, backtest, aliases, router):
    entry, arrival, dates, active_entry, active_arrival, active_entry_by_date, active_arrival_by_date, stats, unknown = read_month(path, month_key, aliases, router)
    month = int(month_key[4:6])
    # Chronological walk-forward validation: predict each day from prior days only.
    for date_str in dates:
        d = date.fromisoformat(date_str)
        weekday = (d.weekday() + 1) % 7  # JavaScript weekday: Sunday=0.
        for station in active_entry_by_date.get(date_str, active_entry):
            for hour in range(24):
                actual = entry.get((date_str, station, hour), 0.0)
                exact = hist.get(hist_key(station, 'entry', month, weekday, hour))
                if exact and exact[0] >= 3:
                    backtest_one(backtest, hour, actual, hist_median(exact))
                add_hist(hist, hist_key(station, 'entry', month, weekday, hour), actual)
                add_hist(hist, hist_key(station, 'entry', 0, weekday, hour), actual)
        for station in active_arrival_by_date.get(date_str, active_arrival):
            for hour in range(24):
                actual = arrival.get((date_str, station, hour), 0.0)
                add_hist(hist, hist_key(station, 'arrival', month, weekday, hour), actual)
                add_hist(hist, hist_key(station, 'arrival', 0, weekday, hour), actual)
    stats['dates'] = len(dates)
    stats['active_entry_stations'] = len(active_entry)
    stats['active_arrival_stations'] = len(active_arrival)
    stats['unknown_station_names'] = dict(sorted(unknown.items(), key=lambda x: -x[1])[:30])
    return stats


def load_hist_state(path: Path):
    if not path.exists(): return {}
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        data = json.load(f)
    if data.get('schema_version') != SCHEMA_VERSION:
        raise ValueError('OD histogram state schema version mismatch; use --rebuild')
    hist = {}
    for row in data.get('profiles', []):
        station, metric, month, weekday, hour, n, total, *bins = row
        hist[hist_key(station, metric, int(month), int(weekday), int(hour))] = [int(n), float(total), *[int(x) for x in bins]]
    return hist


def save_gzip_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.part')
    with tmp.open('wb') as raw:
        with gzip.GzipFile(fileobj=raw, mode='wb', compresslevel=8, mtime=0) as gz:
            payload = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            gz.write(payload)
    tmp.replace(path)


def save_state(hist, state_path):
    rows = []
    for (station, metric, month, weekday, hour), v in sorted(hist.items()):
        rows.append([station, metric, month, weekday, hour, v[0], round(v[1], 3), *v[2:]])
    save_gzip_json(state_path, {'schema_version': SCHEMA_VERSION, 'bin_upper_bounds': BIN_UPPER, 'profiles': rows})


def profiles_from_hist(hist):
    rows = []
    for (station, metric, month, weekday, hour), v in sorted(hist.items()):
        n = v[0]
        if n <= 0: continue
        rows.append([station, metric, month, weekday, hour, n,
                     round(hist_quantile(v, .25), 1), round(hist_quantile(v, .5), 1),
                     round(hist_quantile(v, .75), 1), round(v[1] / n, 1)])
    return rows


def main():
    parser = argparse.ArgumentParser(description='Build Taipei Metro historical OD station-hour profiles')
    parser.add_argument('--bootstrap', action='store_true', help='process all available historical months not already processed')
    parser.add_argument('--update', action='store_true', help='process only months missing from manifest (default)')
    parser.add_argument('--rebuild', action='store_true', help='discard prior aggregates and rebuild the full archive')
    parser.add_argument('--month', action='append', help='process one YYYYMM month; repeatable, useful for validation')
    parser.add_argument('--max-months', type=int, default=0, help='limit number of months (debug only)')
    parser.add_argument('--keep-raw', action='store_true', help='keep downloaded monthly CSV files in .cache/od after processing')
    parser.add_argument('--cloud-required', action='store_true', help='fail unless Supabase cloud credentials are configured')
    parser.add_argument('--cloud-checkpoint-every', type=int, default=5, help='save resumable cloud state every N processed months')
    args = parser.parse_args()

    STATE.mkdir(parents=True, exist_ok=True); CACHE.mkdir(parents=True, exist_ok=True); DATA.mkdir(parents=True, exist_ok=True)
    hist_path = STATE / 'od-histograms.json.gz'
    manifest_path = STATE / 'od-manifest.json'
    cloud = SupabaseCloud.from_env(required=args.cloud_required)
    if cloud:
        cloud.verify_setup()
    if args.rebuild:
        hist_path.unlink(missing_ok=True); manifest_path.unlink(missing_ok=True)
        if cloud:
            cloud.clear_state()
            cloud.clear_profiles()
    elif cloud:
        cloud.restore_state(STATE)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {
        'schema_version': SCHEMA_VERSION, 'processed_months': [], 'backtest': {}, 'monthly_stats': {}, 'unknown_station_names': {}, 'coverage_start': None, 'coverage_end': None
    }
    hist = load_hist_state(hist_path)
    backtest = manifest.get('backtest') or {}
    network, aliases, graph = load_network(); router = Router(graph)
    session = requests.Session(); session.headers.update({'User-Agent': 'MetroPulseTaipei/2.0 (student project; official open data downloader)'})
    index = get_index(session)
    if args.month:
        wanted = set(args.month)
        selected = [x for x in index if x['key'] in wanted]
        missing = wanted - {x['key'] for x in selected}
        if missing: raise ValueError('官方索引找不到月份：' + ','.join(sorted(missing)))
        already = wanted.intersection(set(manifest.get('processed_months', [])))
        if already: raise ValueError('這些月份已處理，避免重複累加：' + ','.join(sorted(already)) + '；如需重算請使用 --rebuild')
    else:
        processed = set() if args.rebuild else set(manifest.get('processed_months', []))
        selected = [x for x in index if x['key'] not in processed]
    if args.max_months:
        selected = selected[:args.max_months]
    if not selected:
        print('OD 資料已是最新，沒有需要新增的月份。')
    for i, item in enumerate(selected, 1):
        key = item['key']; path = CACHE / f'{key}.csv'
        print(f'[{i}/{len(selected)}] 下載／處理 {key} ...', flush=True)
        download_file(session, item['url'], path)
        month_stats = process_month(path, key, hist, backtest, aliases, router)
        manifest.setdefault('monthly_stats', {})[key] = month_stats
        manifest['processed_months'] = sorted(set(manifest.get('processed_months', [])) | {key})
        # Preserve a local cache to allow resuming a long bootstrap without redownloading.
        manifest['coverage_start'] = min(manifest['processed_months']) if manifest['processed_months'] else None
        manifest['coverage_end'] = max(manifest['processed_months']) if manifest['processed_months'] else None
        manifest['updated_at'] = datetime.now().astimezone().isoformat(timespec='seconds')
        manifest['source_dataset'] = DATASET_URL
        manifest['source_index'] = INDEX_URL
        manifest['backtest'] = backtest
        # Save after each month so a long initial backfill can resume safely.
        save_state(hist, hist_path)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        # Checkpoint cloud state periodically so a failed hosted run can resume.
        if cloud and args.cloud_checkpoint_every > 0 and (i % args.cloud_checkpoint_every == 0 or i == len(selected)):
            cloud.save_state(STATE)
        # Raw monthly files are kept in ignored cache for resumability. They are not deployed.
        print(f"  日期 {month_stats['dates']} 天；有效 OD {month_stats['valid_rows']:,} 列；配對路徑 {month_stats['matched_od_rows']:,} 列；未知站名 {month_stats['unknown_station_rows']:,} 列", flush=True)
        if not args.keep_raw:
            path.unlink(missing_ok=True)

    # Publish compact browser profiles and backtest metrics.
    all_stats = [v for v in manifest.get('monthly_stats', {}).values()]
    total_rows = sum(x.get('rows', 0) for x in all_stats)
    total_valid = sum(x.get('valid_rows', 0) for x in all_stats)
    total_matched = sum(x.get('matched_od_rows', 0) for x in all_stats)
    total_mapped = sum(x.get('mapped_od_rows', 0) for x in all_stats)
    unknown_counts = defaultdict(int)
    for x in all_stats:
        for name, count in (x.get('unknown_station_names') or {}).items(): unknown_counts[name] += count
    manifest['unknown_station_names'] = dict(sorted(unknown_counts.items(), key=lambda x: -x[1])[:50])
    manifest['backtest'] = backtest
    save_state(hist, hist_path)
    profiles = profiles_from_hist(hist)
    meta = {
        'source': DATASET_URL,
        'source_index': INDEX_URL,
        'coverage_start': manifest.get('coverage_start'),
        'coverage_end': manifest.get('coverage_end'),
        'processed_months': len(manifest.get('processed_months', [])),
        'profile_rows': len(profiles),
        'raw_rows': total_rows,
        'valid_od_rows': total_valid,
        'route_matched_od_rows': total_matched,
        'mapped_od_rows': total_mapped,
        'route_match_rate': round(total_matched / total_mapped, 4) if total_mapped else None,
        'unknown_station_names': manifest['unknown_station_names'],
        'updated_at': manifest.get('updated_at'),
        'arrival_method': 'OD entry-hour trips shifted by estimated shortest-path duration; uniform within-hour departure assumption',
        'route_time_model': '3 minutes per station interval + 6 minutes per line transfer + 5 minutes access buffer',
        'profile_quantile_method': 'Quantiles are approximated from logarithmic daily-volume histogram bins to keep the incremental state compact.',
        'note': 'Arrival volumes are model estimates, not observed exit timestamps. Entry volumes are official OD aggregates.'
    }
    save_gzip_json(DATA / 'od-profiles.json.gz', {'schema_version': SCHEMA_VERSION, 'meta': meta, 'profiles': profiles})
    # Also emit a small plain JSON status file for UI/diagnostics.
    status = {'available': bool(profiles), **meta}
    (DATA / 'od-status.json').write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
    bt = {'source': DATASET_URL, 'coverage_start': meta['coverage_start'], 'coverage_end': meta['coverage_end'], 'entry': {}, 'arrival': {'validated': False, 'reason': 'Arrival profile is derived by shifting OD trips with estimated route duration; no observed arrival-time field exists in source.'}}
    overall = backtest.get('overall', {})
    if overall.get('observations'):
        n = overall['observations']; actual_sum = overall['actual_sum']; abs_sum = overall['absolute_error_sum']
        bt['entry'] = {'validated': True, 'method': 'Expanding-window walk-forward; same calendar month + weekday + hour median; minimum 3 prior samples; target day excluded.', 'observations': n, 'mae': round(abs_sum / n, 2), 'wape': round(abs_sum / actual_sum, 4) if actual_sum else None, 'rmse': round(math.sqrt(overall['squared_error_sum'] / n), 2), 'actual_sum': round(actual_sum, 1)}
    else:
        bt['entry'] = {'validated': False, 'reason': '尚無足夠的先前歷史樣本完成回測。'}
    bt['hour_bands'] = {}
    for k in ('early','midday','evening','overnight'):
        x=backtest.get(k,{})
        if x.get('observations'):
            bt['hour_bands'][k]={'observations':x['observations'],'mae':round(x['absolute_error_sum']/x['observations'],2),'wape':round(x['absolute_error_sum']/x['actual_sum'],4) if x['actual_sum'] else None}
    (DATA / 'od-backtest.json').write_text(json.dumps(bt, ensure_ascii=False, indent=2), encoding='utf-8')
    if cloud:
        print('開始發布官方 OD 彙整資料至 Supabase...', flush=True)
        changed_months = {int(item['key'][4:]) for item in selected}
        needs_initial_publish = not cloud.has_status()
        if args.rebuild or needs_initial_publish:
            profiles_to_publish = profiles
        elif selected:
            profiles_to_publish = [row for row in profiles if int(row[2]) == 0 or int(row[2]) in changed_months]
        else:
            profiles_to_publish = []
        if profiles_to_publish:
            cloud.publish_profiles(profiles_to_publish)
        cloud.publish_status(status, bt)
        cloud.save_state(STATE)
    print(f"完成：{meta['coverage_start']}–{meta['coverage_end']}，{meta['processed_months']} 個月份，{len(profiles):,} 個 profile。")
    if cloud:
        print('官方原始 CSV 僅在雲端 runner 暫存處理；網站訪客只會查詢 Supabase 彙整統計。')
    else:
        print('本機執行模式：原始 CSV 會在本機暫存處理；正式網站建議使用 Supabase 雲端 workflow。')

if __name__ == '__main__':
    try: main()
    except KeyboardInterrupt: print('\n使用者中止；已完成月份的狀態已保存，可重新執行繼續。', file=sys.stderr); sys.exit(130)
    except Exception as exc: print(f'OD 更新失敗：{exc}', file=sys.stderr); sys.exit(1)
