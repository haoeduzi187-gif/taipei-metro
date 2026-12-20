#!/usr/bin/env python3
"""Supabase publisher for official Taipei Metro OD aggregates.

Only compact station/month/weekday/hour profiles are uploaded. Raw official CSV
files are downloaded and processed on the GitHub Actions runner, never by site
visitors. The private Storage bucket holds resumable histogram/manifest state.
"""
from __future__ import annotations
import json
import os
import time
from pathlib import Path
from urllib.parse import quote
import requests

BUCKET = 'metro-od-admin-state'
STATE_FILES = {
    'od-histograms.json.gz': 'application/gzip',
    'od-manifest.json': 'application/json',
}

class SupabaseCloud:
    def __init__(self, url: str, secret_key: str):
        self.url = url.rstrip('/')
        self.key = secret_key
        self.session = requests.Session()
        base_headers = {
            'apikey': self.key,
            'User-Agent': 'MetroPulseTaipei/2.0 official-OD-cloud-sync'
        }
        # New sb_secret_* keys are API keys, not JWTs: send them only as apikey.
        # Legacy service_role JWTs (eyJ...) also work in Authorization.
        if self.key.startswith('eyJ'):
            base_headers['Authorization'] = f'Bearer {self.key}'
        self.session.headers.update(base_headers)

    @classmethod
    def from_env(cls, required: bool = False):
        url = os.getenv('SUPABASE_URL', '').strip()
        key = (os.getenv('SUPABASE_SECRET_KEY', '') or os.getenv('SUPABASE_SERVICE_ROLE_KEY', '')).strip()
        if not url and not key:
            if required:
                raise RuntimeError('缺少 SUPABASE_URL 或 SUPABASE_SECRET_KEY；請設定 GitHub Actions Secrets。')
            return None
        if not url or not key:
            raise RuntimeError('SUPABASE_URL 與 SUPABASE_SECRET_KEY（或舊版 SUPABASE_SERVICE_ROLE_KEY）必須同時設定。')
        if not url.startswith('https://'):
            raise RuntimeError('SUPABASE_URL 必須使用 https:// 專案網址。')
        return cls(url, key)

    def verify_setup(self):
        table = self.session.get(f'{self.url}/rest/v1/od_import_status?select=id&limit=1', timeout=(20, 60))
        table.raise_for_status()
        bucket = self.session.get(f'{self.url}/storage/v1/bucket/{BUCKET}', timeout=(20, 60))
        bucket.raise_for_status()
        print('Supabase schema 與私有 checkpoint bucket 檢查通過。', flush=True)

    def has_status(self) -> bool:
        response = self.session.get(f'{self.url}/rest/v1/od_import_status?select=id&limit=1', timeout=(20, 60))
        response.raise_for_status()
        rows = response.json()
        return bool(rows)

    def _storage_url(self, name: str) -> str:
        return f'{self.url}/storage/v1/object/{BUCKET}/{quote(name)}'

    def restore_state(self, state_dir: Path):
        state_dir.mkdir(parents=True, exist_ok=True)
        restored = []
        for name in STATE_FILES:
            path = state_dir / name
            if path.exists() and path.stat().st_size > 100:
                continue
            response = self.session.get(self._storage_url(name), timeout=(20, 120))
            if response.status_code == 404:
                continue
            if response.status_code == 400:
                error_text = response.text.lower()
                if "not found" in error_text or "nosuchkey" in error_text:
                    continue
            response.raise_for_status()
            path.write_bytes(response.content)
            restored.append(name)
        if restored:
            print('已從 Supabase 雲端還原匯入進度：' + '、'.join(restored), flush=True)
        else:
            print('Supabase 尚無歷史匯入狀態，將從官方索引建立首次資料庫。', flush=True)

    def save_state(self, state_dir: Path):
        for name, content_type in STATE_FILES.items():
            path = state_dir / name
            if not path.exists():
                continue
            headers = {'Content-Type': content_type, 'x-upsert': 'true'}
            response = self.session.post(self._storage_url(name), data=path.read_bytes(), headers=headers, timeout=(30, 180))
            response.raise_for_status()
        print('已將可續跑的歷史統計狀態保存至 Supabase Storage。', flush=True)

    def clear_state(self):
        for name in STATE_FILES:
            response = self.session.delete(self._storage_url(name), timeout=(20, 60))
            if response.status_code not in (200, 204, 404):
                response.raise_for_status()

    def clear_profiles(self):
        url = f'{self.url}/rest/v1/od_station_hour_profiles?station_id=not.is.null'
        response = self.session.delete(url, headers={'Prefer': 'return=minimal'}, timeout=(30, 180))
        response.raise_for_status()
        print('已清除雲端舊版彙整 profile，準備完整重建。', flush=True)

    def publish_profiles(self, profiles, batch_size: int = 750):
        url = f'{self.url}/rest/v1/od_station_hour_profiles?on_conflict=station_id,metric,month,weekday,hour'
        headers = {
            'Content-Type': 'application/json',
            'Prefer': 'resolution=merge-duplicates,return=minimal'
        }
        total = len(profiles)
        for start in range(0, total, batch_size):
            batch = []
            for row in profiles[start:start + batch_size]:
                station, metric, month, weekday, hour, n, p25, median, p75, mean = row
                batch.append({
                    'station_id': str(station), 'metric': str(metric),
                    'month': int(month), 'weekday': int(weekday), 'hour': int(hour),
                    'sample_days': int(n), 'p25': float(p25), 'median': float(median),
                    'p75': float(p75), 'mean': float(mean)
                })
            last_error = None
            for attempt in range(5):
                try:
                    response = self.session.post(url, json=batch, headers=headers, timeout=(30, 180))
                    response.raise_for_status()
                    last_error = None
                    break
                except Exception as exc:
                    last_error = exc
                    if attempt < 4:
                        time.sleep(min(2 ** attempt, 20))
            if last_error:
                raise RuntimeError(f'Supabase profile 上傳失敗，批次 {start // batch_size + 1}: {last_error}')
            done = min(start + batch_size, total)
            if done == total or done % (batch_size * 20) == 0:
                print(f'  雲端 profile 上傳：{done:,}/{total:,}', flush=True)

    def publish_status(self, status: dict, backtest: dict):
        entry = backtest.get('entry') or {}
        arrival = backtest.get('arrival') or {}
        row = {
            'id': 1,
            'available': bool(status.get('available')),
            'source_dataset': status.get('source', ''),
            'source_index': status.get('source_index', ''),
            'coverage_start': status.get('coverage_start'),
            'coverage_end': status.get('coverage_end'),
            'processed_months': int(status.get('processed_months') or 0),
            'profile_rows': int(status.get('profile_rows') or 0),
            'raw_rows': int(status.get('raw_rows') or 0),
            'valid_od_rows': int(status.get('valid_od_rows') or 0),
            'route_matched_od_rows': int(status.get('route_matched_od_rows') or 0),
            'mapped_od_rows': int(status.get('mapped_od_rows') or 0),
            'route_match_rate': status.get('route_match_rate'),
            'unknown_station_names': status.get('unknown_station_names') or {},
            'entry_backtest': entry,
            'arrival_backtest': arrival,
            'hour_bands': backtest.get('hour_bands') or {},
            'arrival_method': status.get('arrival_method'),
            'route_time_model': status.get('route_time_model'),
            'note': status.get('note'),
            'updated_at': status.get('updated_at')
        }
        url = f'{self.url}/rest/v1/od_import_status?on_conflict=id'
        response = self.session.post(url, json=[row], headers={
            'Content-Type': 'application/json',
            'Prefer': 'resolution=merge-duplicates,return=minimal'
        }, timeout=(20, 120))
        response.raise_for_status()
        print('已更新 Supabase 雲端資料狀態。', flush=True)
