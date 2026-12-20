const fs=require('fs');
const vm=require('vm');
const assert=require('assert');
const calls=[];
const window={METRO_SUPABASE_CONFIG:{url:'https://demo.supabase.co',anonKey:'sb_publishable_test_key_123456789012345'}};
async function fetch(url,options={}){
  calls.push({url,options});
  if(url.includes('/rpc/get_od_profiles_for_dates')) return {ok:true,json:async()=>[{station:'台北車站',metric:'entry',month:12,weekday:1,hour:14,n:12,p25:90,median:110,p75:140,mean:112}]};
  if(url.includes('/od_import_status')) return {ok:true,json:async()=>[{id:1,available:true,coverage_start:'201701',coverage_end:'202611',processed_months:119,valid_od_rows:1000000,route_match_rate:0.96,unknown_station_names:{}}]};
  throw new Error('Unexpected URL: '+url);
}
const context={window,fetch,Map,Promise,Error,Array,Number,String};
vm.createContext(context);
vm.runInContext(fs.readFileSync('js/cloud-data.js','utf8'),context);
(async()=>{
  assert(window.MetroCloudData.isConfigured());
  const data=await window.MetroCloudData.loadForDates(['2026-12-28','2026-12-29']);
  assert.strictEqual(data.od.profiles.length,1);
  assert.strictEqual(data.od.profiles[0][0],'台北車站');
  assert.strictEqual(data.od.meta.processed_months,119);
  assert.strictEqual(data.od.meta.available,true);
  assert.strictEqual(calls.length,2);
  const rpc=calls.find(x=>x.url.includes('/rpc/'));
  assert.strictEqual(rpc.options.method,'POST');
  assert.strictEqual(rpc.options.headers.apikey,'sb_publishable_test_key_123456789012345');
  assert.strictEqual(Object.prototype.hasOwnProperty.call(rpc.options.headers,'Authorization'),false);
  assert.deepStrictEqual(JSON.parse(rpc.options.body).p_dates,['2026-12-28','2026-12-29']);
  console.log('Supabase cloud client tests passed.');
})().catch(e=>{console.error(e);process.exit(1)});
