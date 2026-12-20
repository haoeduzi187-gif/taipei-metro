#!/usr/bin/env python3
"""Refresh public monthly files from the specified Taipei Metro page only."""
import argparse, calendar, datetime as dt, json, re, sys, unicodedata
from pathlib import Path
from urllib.parse import urljoin, urlparse
from io import BytesIO
from zipfile import ZipFile
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
SOURCE = 'https://www.metro.taipei/cp.aspx?n=FF31501BEBDD0136'
MONTHS = list(calendar.month_abbr)[1:]
SESSION = requests.Session()
SESSION.headers['User-Agent'] = 'MetroPulseStudentDashboard/1.0 (monthly public statistics)'
ALIASES = {'台北車站':'Taipei Main Station','西門':'Ximen','市政府':'Taipei City Hall','中山':'Zhongshan','忠孝復興':'Zhongxiao Fuxing','南京復興':'Nanjing Fuxing','板橋':'Banqiao','松江南京':'Songjiang Nanjing','新埔':'Xinpu','忠孝敦化':'Zhongxiao Dunhua','劍潭':'Jiantan','淡水':'Tamsui','東門':'Dongmen','台北101/世貿':'Taipei 101/World Trade Center','頂溪':'Dingxi','古亭':'Guting','公館':'Gongguan','府中':'Fuzhong','永安市場':'Yongan Market','南港':'Nangang','行天宮':'Xingtian Temple','台大醫院':'NTU Hospital','台北橋':'Taipei Bridge','中山國中':'Zhongshan Junior High School'}

def norm(x):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC',str(x or ''))).replace('臺','台')

def name(x):
    s = norm(x)
    s = re.sub(r'^(?:(?:BR|BL|R|G|O|Y)\d{1,3}[A-Z]?[/、-]?)+', '', s, flags=re.I)
    if s != '台北車站': s = re.sub(r'站$', '', s)
    return ALIASES.get(s, s)

def num(x):
    s=norm(x).replace(',','')
    if not re.fullmatch(r'\d+(?:\.\d+)?',s): return None
    return float(s)

def get(url):
    if urlparse(url).hostname not in {'www.metro.taipei','web.metro.taipei'}: raise ValueError('Unexpected source host')
    r=SESSION.get(url,timeout=45); r.raise_for_status()
    if urlparse(r.url).hostname not in {'www.metro.taipei','web.metro.taipei'}: raise ValueError('Unexpected redirect')
    return r

def discover(html):
    soup=BeautifulSoup(html,'html.parser'); out={}
    for a in soup.find_all('a',href=True):
        url=urljoin(SOURCE,a['href']); path=urlparse(url).path
        if urlparse(url).hostname!='web.metro.taipei': continue
        m=re.search(r'/RidershipPerStation/(\d{4})(\d{2})_cht\.(?:ods|xlsx)$',path,re.I)
        if m: out.setdefault(f'{m[1]}-{m[2]}',{})['stations']=url; continue
        m=re.search(r'/RidershipCounts/c/(\d{2,3})(\d{2})\.htm$',path,re.I)
        if m: out.setdefault(f'{int(m[1])+1911}-{m[2]}',{})['ridership']=url
    if not out: raise ValueError('No monthly links found; source structure may have changed')
    return out

def parse_total(html, period):
    year,month=map(int,period.split('-')); days=calendar.monthrange(year,month)[1]
    daily={}; total=None
    for tr in BeautifulSoup(html,'html.parser').find_all('tr'):
        cells=[norm(c.get_text(' ',strip=True)) for c in tr.find_all(['td','th'])]
        if not cells: continue
        if '當月總計' in cells[0]:
            values=[num(c) for c in cells[1:] if num(c) is not None]
            if values: total=int(values[-1])
        m=re.fullmatch(r'(\d{2,4})/(\d{1,2})/(\d{1,2})',cells[0])
        if m and int(m[1]) in (year,year-1911) and int(m[2])==month:
            v=num(cells[-1]);
            if v is not None: daily[int(m[3])]=int(v)
    if total is None or total<=0 or set(daily)!=set(range(1,days+1)) or sum(daily.values())!=total:
        raise ValueError(f'{period}: incomplete or inconsistent daily totals')
    return total

NS={'t':'urn:oasis:names:tc:opendocument:xmlns:table:1.0','o':'urn:oasis:names:tc:opendocument:xmlns:office:1.0','p':'urn:oasis:names:tc:opendocument:xmlns:text:1.0'}
def ods_rows(blob):
    with ZipFile(BytesIO(blob)) as z: root=ET.fromstring(z.read('content.xml'))
    for sheet in root.findall('.//o:spreadsheet/t:table',NS):
        rows=[]
        for row in sheet.findall('.//t:table-row',NS):
            vals=[]
            for c in row:
                if c.tag not in ['{'+NS['t']+'}table-cell','{'+NS['t']+'}covered-table-cell']: continue
                v=c.get('{'+NS['o']+'}value'); text=' '.join(''.join(p.itertext()) for p in c.findall('.//p:p',NS))
                value=v if v is not None else text
                rep=min(int(c.get('{'+NS['t']+'}number-columns-repeated','1')),512)
                vals.extend([value]*rep)
                if len(vals)>=512: break
            while vals and not vals[-1]: vals.pop()
            if vals: rows.append(vals)
        if rows: yield sheet.get('{'+NS['t']+'}name',''), rows

def sheets(blob,url):
    if url.lower().endswith('.ods'): yield from ods_rows(blob)
    elif url.lower().endswith('.xlsx'):
        import openpyxl
        wb=openpyxl.load_workbook(BytesIO(blob),read_only=True,data_only=True)
        for ws in wb: yield ws.title, list(ws.values)
    else: raise ValueError('Unknown spreadsheet type')

def parse_stations(blob,url,period):
    """Accept explicit station/entry/exit or combined columns; reject ambiguous sheets."""
    y,m=map(int,period.split('-')); days=calendar.monthrange(y,m)[1]
    candidates=[]
    for sheet_title,raw in sheets(blob,url):
        rows=[[norm(c) for c in r] for r in raw];
        for i in range(min(25,len(rows))):
            for depth in (1,2,3):
                block=rows[i:i+depth]; width=max(map(len,block),default=0)
                headers=[''.join(r[j] if j<len(r) else '' for r in block) for j in range(width)]
                if depth>1:
                    expanded=[]
                    for r in block[:-1]:
                        last=''; rr=[]
                        for j in range(width):
                            cell=r[j] if j<len(r) else ''
                            if cell: last=cell
                            rr.append(last if re.search(r'進站|出站|進量|出量|進出|日平均|日均|平均每日|合計|總計',last) else cell)
                        expanded.append(rr)
                    headers=[''.join(r[j] for r in expanded)+(block[-1][j] if j<len(block[-1]) else '') for j in range(width)]
                station_cols=[j for j,h in enumerate(headers) if re.search(r'車站|站名|station',h,re.I) and not re.search(r'進站|出站|entr|exit',h,re.I)]
                if not station_cols: continue
                station_col=station_cols[0]
                def daily(h): return bool(re.search(r'日平均|日均|每日平均|平均每日|平均每天|dailyaverage|averagedaily',h,re.I))
                def total(h): return bool(re.search(r'合計|總計|總量|進出|entriesandexits|total',h,re.I))
                def entry(h): return bool(re.search(r'進站|進量|entry|entries|entrance',h,re.I))
                def exit_(h): return bool(re.search(r'出站|出量|exit',h,re.I))
                modes=[]
                for is_daily in (True,False):
                    combined=[j for j,h in enumerate(headers) if j!=station_col and daily(h)==is_daily and (re.search(r'進出|進及出|進站及出站|entriesandexits',h,re.I) or (total(h) and not entry(h) and not exit_(h)))]
                    ent=[j for j,h in enumerate(headers) if daily(h)==is_daily and entry(h) and not exit_(h)]
                    ext=[j for j,h in enumerate(headers) if daily(h)==is_daily and exit_(h) and not entry(h)]
                    if len(ent)==len(ext)==1: modes.append((is_daily,[ent[0],ext[0]]))
                    if len(combined)==1: modes.append((is_daily,combined))
                for is_daily,cols in modes:
                    result={}
                    for row in rows[i+depth:]:
                        if len(row)<=max([station_col]+cols): continue
                        label=row[station_col]; s=name(label)
                        if not s or not re.search(r'[\u4e00-\u9fffA-Za-z]',s) or re.search(r'合計|總計|小計|備註|說明|全系統|車站|站名|total|subtotal',label,re.I) and label!='台北車站': continue
                        values=[num(row[j]) for j in cols]
                        if any(v is None for v in values): continue
                        v=sum(values)
                        if v<0: continue
                        result[s]=result.get(s,0)+v
                    if len(result)>=50 and 100000 <= max(result.values())/(1 if is_daily else days) <= 700000:
                        candidates.append((len(result),is_daily,result))
    if not candidates: raise ValueError('Station spreadsheet layout not recognized; no data overwritten. Inspect its actual headers.')
    _,is_daily,result=max(candidates,key=lambda c:(c[0],c[1]))
    records=[]
    for s,v in sorted(result.items(),key=lambda p:p[1],reverse=True):
        records.append({'month':period,'station':s,'daily_average':round(v if is_daily else v/days,2),'monthly_total':None if is_daily else round(v),'source':url})
    return records

def read(file): return json.loads((DATA/file).read_text(encoding='utf-8'))
def write(file,obj):
    p=DATA/file; temp=p.with_suffix('.tmp'); temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); temp.replace(p)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--from-month',default='2026-01'); p.add_argument('--refresh',action='store_true',help='Re-download previously verified months'); p.add_argument('--station-file',type=Path,help='Import an official locally downloaded ODS/XLSX'); p.add_argument('--month',help='YYYY-MM for --station-file'); a=p.parse_args()
    monthly={r['month']:r for r in read('monthly.json')}; station={}
    for r in read('stations.json'): station.setdefault(r['month'],[]).append(r)
    meta=read('update-status.json'); errors=[]; changed=False
    if a.station_file:
        if not a.month or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',a.month): p.error('--station-file requires --month YYYY-MM')
        url='https://web.metro.taipei/RidershipPerStation/'+a.month.replace('-','')+'_cht'+a.station_file.suffix.lower()
        station[a.month]=parse_stations(a.station_file.read_bytes(),url,a.month); changed=True
    else:
        try: links=discover(get(SOURCE).content)
        except Exception as e: links={}; errors.append(f'Index: {e}')
        for period,urls in sorted(links.items()):
            if period<a.from_month or period>=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime('%Y-%m'): continue
            if 'ridership' in urls and (a.refresh or not monthly.get(period,{}).get('source')):
                try:
                    total=parse_total(get(urls['ridership']).content,period)
                    row=monthly.get(period,{'month':period,'revenue_thousand_twd':None}); row.update(passengers=total,source=urls['ridership']); monthly[period]=row; changed=True
                except Exception as e: errors.append(f'{period} ridership: {e}')
            if 'stations' in urls and (a.refresh or not station.get(period) or not all(r.get('source') for r in station[period])):
                try: station[period]=parse_stations(get(urls['stations']).content,urls['stations'],period); changed=True
                except Exception as e: errors.append(f'{period} stations: {e}')
    if changed:
        write('monthly.json',[monthly[k] for k in sorted(monthly)]); write('stations.json',[r for k in sorted(station) for r in station[k]])
        meta['last_successful_update']=dt.datetime.now(dt.timezone.utc).isoformat()
        meta['note']='Original archived values without a source URL have not yet been re-verified. New records include their official source URL.'
    meta.update(last_attempt=dt.datetime.now(dt.timezone.utc).isoformat(), errors=errors, latest_ridership=max(monthly,default=None), latest_station=max(station,default=None))
    write('update-status.json',meta)
    print(json.dumps(meta,ensure_ascii=False,indent=2)); return 1 if errors else 0

if __name__=='__main__': sys.exit(main())
