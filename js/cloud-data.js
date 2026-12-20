/* METRO PULSE — read-only Supabase data client (no service-role key in browser). */
(function(root){
'use strict';
const cfg=()=>root.METRO_SUPABASE_CONFIG||{};
const cache=new Map();
let statusPromise=null;
function apiKey(){const c=cfg();return c.publishableKey||c.anonKey||'';}
function isConfigured(){const c=cfg(),key=apiKey();return typeof c.url==='string'&&/^https:\/\//.test(c.url)&&!c.url.includes('YOUR_PROJECT_REF')&&typeof key==='string'&&key.length>20&&!key.includes('YOUR_SUPABASE');}
function headers(){const key=apiKey(),h={apikey:key,'Content-Type':'application/json'};if(key.startsWith('eyJ'))h.Authorization='Bearer '+key;return h;}
async function request(path,options={}){if(!isConfigured())throw new Error('尚未設定 Supabase URL 與 publishable key');const c=cfg();const response=await fetch(c.url.replace(/\/$/,'')+path,{...options,headers:{...headers(),...(options.headers||{})}});if(!response.ok){const body=await response.text().catch(()=> '');throw new Error(`Supabase ${response.status}: ${body.slice(0,300)}`);}return response.json();}
async function loadStatus(){if(!statusPromise)statusPromise=request('/rest/v1/od_import_status?select=*&id=eq.1').then(rows=>Array.isArray(rows)?rows[0]||null:null).catch(e=>{statusPromise=null;throw e;});return statusPromise;}
async function loadProfiles(dates){const normalized=[...new Set((dates||[]).filter(Boolean))].sort();const key=normalized.join('|');if(cache.has(key))return cache.get(key);const promise=(async()=>{const rows=await request('/rest/v1/rpc/get_od_profiles_for_dates',{method:'POST',body:JSON.stringify({p_dates:normalized})});return Array.isArray(rows)?rows.map(r=>[r.station,r.metric,Number(r.month),Number(r.weekday),Number(r.hour),Number(r.n),Number(r.p25),Number(r.median),Number(r.p75),Number(r.mean)]):[];})();cache.set(key,promise);try{return await promise;}catch(e){cache.delete(key);throw e;}}
async function loadForDates(dates){const [profiles,status]=await Promise.all([loadProfiles(dates),loadStatus()]);const meta=status?{
 available:!!status.available,source:status.source_dataset,source_index:status.source_index,
 coverage_start:status.coverage_start,coverage_end:status.coverage_end,
 processed_months:Number(status.processed_months||0),profile_rows:Number(status.profile_rows||0),
 raw_rows:Number(status.raw_rows||0),valid_od_rows:Number(status.valid_od_rows||0),
 route_matched_od_rows:Number(status.route_matched_od_rows||0),mapped_od_rows:Number(status.mapped_od_rows||0),
 route_match_rate:status.route_match_rate===null?null:Number(status.route_match_rate),
 unknown_station_names:status.unknown_station_names||{},updated_at:status.updated_at,
 arrival_method:status.arrival_method,route_time_model:status.route_time_model,note:status.note
 }:{available:false,note:'Supabase 尚未建立 OD 匯入狀態。'};
 const backtest=status?{source:status.source_dataset,coverage_start:status.coverage_start,coverage_end:status.coverage_end,entry:status.entry_backtest||{},arrival:status.arrival_backtest||{},hour_bands:status.hour_bands||{}}:null;
 return{od:{schema_version:1,meta,profiles},backtest,status};}
root.MetroCloudData={isConfigured,loadStatus,loadProfiles,loadForDates};
})(window);
