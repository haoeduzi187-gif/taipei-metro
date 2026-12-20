/* METRO PULSE recommendation engine.
 * OD profiles are built from official monthly CSV files; no API is called by the browser.
 */
(function(root){
'use strict';
const norm=s=>String(s??'').normalize('NFKC').replace(/臺/g,'台').replace(/\s/g,'').replace(/站$/,'').toLowerCase();
const clamp=n=>Math.max(0,Math.min(100,n));
const WEIGHTS={activity:30,budget:15,transport:15,fit:10,departure:8,arrival:14,return:8};
const dateParts=s=>{const m=String(s||'').match(/^(\d{4})-(\d{2})-(\d{2})$/);return m?{y:+m[1],m:+m[2],d:+m[3]}:null;};
const weekdayOf=s=>{const p=dateParts(s);return p?new Date(Date.UTC(p.y,p.m-1,p.d)).getUTCDay():null;};
function addDateMinutes(date,time,offset){const p=dateParts(date),t=String(time||'00:00').split(':').map(Number);if(!p)return {date,time};const d=new Date(Date.UTC(p.y,p.m-1,p.d,(t[0]||0),(t[1]||0)+offset));return {date:d.toISOString().slice(0,10),time:String(d.getUTCHours()).padStart(2,'0')+':'+String(d.getUTCMinutes()).padStart(2,'0')};}
function timeMinutes(t){const a=String(t||'00:00').split(':').map(Number);return (a[0]||0)*60+(a[1]||0);}
function createEngine(network,travel,legacyRecords,odData,backtest){
 const stations=new Map(network.stations.map(n=>[n.id,n]));
 const adj=new Map(network.stations.map(n=>[n.id,[]]));
 for(const line of network.lines)for(let i=1;i<line.stations.length;i++){const a=line.stations[i-1],b=line.stations[i];if(adj.has(a)&&adj.has(b)){adj.get(a).push({to:b,line:line.id});adj.get(b).push({to:a,line:line.id});}}
 const lookup=new Map();for(const n of network.stations){lookup.set(norm(n.id),n.id);lookup.set(norm(n.name),n.id);for(const alias of (n.aliases||[]))lookup.set(norm(alias),n.id);}
 const months=[...new Set((legacyRecords||[]).map(r=>r.month))].sort().reverse();
 const legacyByMonth=new Map();for(const r of legacyRecords||[]){if(!legacyByMonth.has(r.month))legacyByMonth.set(r.month,new Map());const id=lookup.get(norm(r.station));if(id)legacyByMonth.get(r.month).set(id,Number(r.daily_average));}
 const profileMap=new Map();
 for(const row of (odData?.profiles||[])){
   if(!Array.isArray(row)||row.length<10)continue;
   const [station,metric,month,weekday,hour,n,p25,median,p75,mean]=row;
   if(!stations.has(station))continue;
   profileMap.set([station,metric,month,weekday,hour].join('|'),{n:Number(n)||0,p25:Number(p25)||0,median:Number(median)||0,p75:Number(p75)||0,mean:Number(mean)||0});
 }
 const odMeta=odData?.meta||{};
 function route(start,end){
   if(!stations.has(start)||!stations.has(end))return null;
   if(start===end)return{nodes:[start],edges:[],minutes:0,rideMinutes:0,transfers:0};
   const q=[{at:start,line:'',cost:0,nodes:[start],edges:[],transfers:0}],seen=new Map();
   while(q.length){q.sort((a,b)=>a.cost-b.cost);const cur=q.shift(),key=cur.at+'|'+cur.line;if(seen.has(key))continue;seen.set(key,cur.cost);if(cur.at===end)return{nodes:cur.nodes,edges:cur.edges,rideMinutes:cur.cost,minutes:cur.cost+5,transfers:cur.transfers};for(const e of (adj.get(cur.at)||[])){const trans=cur.line&&cur.line!==e.line?1:0;if(!seen.has(e.to+'|'+e.line))q.push({at:e.to,line:e.line,cost:cur.cost+3+trans*6,nodes:[...cur.nodes,e.to],edges:[...cur.edges,e.line],transfers:cur.transfers+trans});}}
   return null;
 }
 function getProfile(station,metric,month,weekday,hour){return profileMap.get([station,metric,month,weekday,hour].join('|'))||null;}
 function weightedProfile(parts){const valid=parts.filter(x=>x.profile&&x.profile.n>0);if(!valid.length)return null;const total=valid.reduce((s,x)=>s+x.weight,0);const get=k=>valid.reduce((s,x)=>s+x.profile[k]*x.weight,0)/total;return{n:valid.reduce((s,x)=>s+x.profile.n,0),p25:get('p25'),median:get('median'),p75:get('p75'),mean:get('mean'),method:valid.map(x=>x.label).join(' + ')};}
 function queryTraffic(station,metric,date,time){
   const p=dateParts(date),weekday=weekdayOf(date),hour=Math.floor(timeMinutes(time)/60);if(!p||weekday===null)return{available:false,level:'unknown',label:'資料不足',score:null};
   const prev=p.m===1?12:p.m-1,next=p.m===12?1:p.m+1;
   let profile=weightedProfile([
     {profile:getProfile(station,metric,p.m,weekday,hour),weight:.70,label:'同月份、同星期、同時段'},
     {profile:getProfile(station,metric,prev,weekday,hour),weight:.15,label:'前一月份、同星期、同時段'},
     {profile:getProfile(station,metric,next,weekday,hour),weight:.15,label:'後一月份、同星期、同時段'}
   ]);
   if(!profile||profile.n<3){const fallback=getProfile(station,metric,0,weekday,hour);if(fallback&&fallback.n>=3)profile={...fallback,method:'全年相同星期、相同時段（樣本不足時回退）'};}
   if(!profile||profile.n<3)return{available:false,level:'unknown',label:'歷史樣本不足',score:null,sampleDays:profile?.n||0};
   const baseline=getProfile(station,metric,0,weekday,hour);
   const ratio=baseline&&baseline.median>0?profile.median/baseline.median:null;
   return{available:true,station,metric,estimate:profile.median,p25:profile.p25,p75:profile.p75,mean:profile.mean,sampleDays:profile.n,method:profile.method,baseline:baseline?.median??null,ratio,level:'unknown',label:'待計算相對人流',score:null};
 }
 function trafficSnapshot(metric,date,time){
   const byStation=new Map(),valid=[];
   for(const id of stations.keys()){const t=queryTraffic(id,metric,date,time);if(t.available){byStation.set(id,t);valid.push(t.estimate);}}
   valid.sort((a,b)=>a-b);
   for(const [id,t] of byStation){const below=valid.filter(v=>v<t.estimate).length;const rank=valid.length>1?below/(valid.length-1):.5;const rankScore=100*(1-rank);const anomaly=t.ratio===null?50:(t.ratio<=1?100:clamp(100-(t.ratio-1)*100));const score=.65*rankScore+.35*anomaly;t.score=score;t.rankPercentile=rank*100;t.level=score>=67?'low':score>=34?'mid':'high';t.label=t.level==='low'?'相對較低':t.level==='mid'?'相對中等':'相對較高';t.baselineLabel=t.ratio===null?'無可比較基準':t.ratio<.85?'低於本站常態':t.ratio>1.15?'高於本站常態':'接近本站常態';}
   return{metric,date,time,hour:Math.floor(timeMinutes(time)/60),count:valid.length,byStation};
 }
 function plan(dest,p,r){const reserve=r.nodes.length===1?0:130,available=p.budget-reserve;if(available<0)return null;let best=null;const activities=dest.activities||[];for(let mask=1;mask<(1<<activities.length);mask++){const items=activities.filter((_,i)=>mask&(1<<i)),cost=items.reduce((s,a)=>s+a.cost,0),minutes=items.reduce((s,a)=>s+a.minutes+a.walk_minutes,0);if(cost>available||minutes>p.duration)continue;const matched=(p.activities||[]).filter(t=>items.some(a=>a.tag===t)||(t==='約會'&&dest.tags.includes(t)&&items.some(a=>['咖啡廳','散步','美食','拍照','購物'].includes(a.tag)))||(t==='拍照'&&dest.tags.includes(t)&&items.some(a=>['自然景觀','散步','文化','藝文'].includes(a.tag)))).length;const v=matched*100+Math.min(minutes/p.duration,1)*25+items.length;if(!best||v>best.v)best={items,cost,minutes,matched,v,reserve,total:cost+reserve};}return best;}
 function rankScore(traffic){return traffic&&traffic.available?traffic.score:null;}
 function dateTimeAbs(date,time){const p=dateParts(date);return p?Date.UTC(p.y,p.m-1,p.d)/60000+timeMinutes(time):NaN;}
 function fromAbsMinutes(value){const d=new Date(value*60000);return{date:d.toISOString().slice(0,10),time:String(d.getUTCHours()).padStart(2,'0')+':'+String(d.getUTCMinutes()).padStart(2,'0')};}
 function recommend(p){
   const date=p.travelDate||p.date,timeMode=p.timeMode==='arrival'?'arrival':'departure';
   const departureTime=p.departureTime||'14:00',arrivalTime=p.arrivalTime||'15:00',returnTime=p.returnTime||'19:00';
   const results=[],snapshotCache=new Map();
   const snapshot=(metric,d,t)=>{const key=[metric,d,t].join('|');if(!snapshotCache.has(key))snapshotCache.set(key,trafficSnapshot(metric,d,t));return snapshotCache.get(key);};
   for(const d of travel.destinations){
     if(p.area!=='不限區域'&&d.area!==p.area)continue;
     const r=route(p.origin,d.station);if(!r)continue;
     const trip=plan(d,p,r);if(!trip)continue;
     const pref=(p.activities||[]).length?100*trip.matched/p.activities.length:100;if((p.activities||[]).length&&trip.matched===0)continue;
     const departure=timeMode==='arrival'?addDateMinutes(date,arrivalTime,-r.minutes):{date,time:departureTime};
     const arrival=timeMode==='arrival'?{date,time:arrivalTime}:addDateMinutes(date,departureTime,r.minutes);
     const departureTraffic=snapshot('entry',departure.date,departure.time).byStation.get(p.origin)||queryTraffic(p.origin,'entry',departure.date,departure.time);
     const arrivalTraffic=snapshot('arrival',arrival.date,arrival.time).byStation.get(d.station)||queryTraffic(d.station,'arrival',arrival.date,arrival.time);
     const arrivalAbs=dateTimeAbs(arrival.date,arrival.time);
     let returnAbs=dateTimeAbs(arrival.date,returnTime);if(returnAbs<=arrivalAbs)returnAbs+=1440;
     const returnPoint=fromAbsMinutes(returnAbs),returnDate=returnPoint.date;
     const returnTraffic=snapshot('entry',returnDate,returnTime).byStation.get(d.station)||queryTraffic(d.station,'entry',returnDate,returnTime);
     const budget=clamp(100-(trip.total/p.budget)*40);
     const transport=clamp(100-r.minutes*.9-r.transfers*7);
     const stayNeed=trip.minutes;
     const timeConflict=returnAbs<arrivalAbs+stayNeed;
     const fit=clamp(100-(timeConflict?Math.min(60,35+(arrivalAbs+stayNeed-returnAbs)*.35):Math.max(0,(Math.abs((stayNeed/p.duration)-.75)-.25)*15)));
     const components={
       '活動偏好符合度':pref,
       '預算適配度':budget,
       '交通便利性':transport,
       '時間及團體適配':fit,
       '出發站進站人流':rankScore(departureTraffic),
       '目的地抵達人流':rankScore(arrivalTraffic),
       '返程進站人流':rankScore(returnTraffic)
     };
     const weights={'活動偏好符合度':WEIGHTS.activity,'預算適配度':WEIGHTS.budget,'交通便利性':WEIGHTS.transport,'時間及團體適配':WEIGHTS.fit,'出發站進站人流':WEIGHTS.departure,'目的地抵達人流':WEIGHTS.arrival,'返程進站人流':WEIGHTS.return};
     let weighted=0,availableWeight=0;for(const [k,v] of Object.entries(components)){if(v!==null&&Number.isFinite(v)){weighted+=v*weights[k];availableWeight+=weights[k];}}
     const score=availableWeight?weighted/availableWeight:0,coverage=availableWeight/100;
     const trafficSamples=[departureTraffic,arrivalTraffic,returnTraffic].filter(x=>x?.available).map(x=>x.sampleDays);
     const confidence=coverage>=.95&&trafficSamples.every(n=>n>=8)?'高':coverage>=.8&&trafficSamples.every(n=>n>=3)?'中':'低';
     results.push({...d,route:r,trip,score:Math.round(score),components,weights,availableWeight,coverage,confidence,departure,arrival,returnDate,returnTime,timeMode,timeConflict,traffic:{departure:departureTraffic,arrival:arrivalTraffic,return:returnTraffic},crowd:arrivalTraffic?.available?arrivalTraffic:{level:'unknown',label:'資料不足',score:null}});
   }
   return results.sort((a,b)=>b.score-a.score||a.route.minutes-b.route.minutes||a.station.localeCompare(b.station,'zh-Hant'));
 }
 function legacyCrowd(month){const values=legacyByMonth.get(month)||new Map(),sorted=[...values.values()].filter(Number.isFinite).sort((a,b)=>a-b);return{count:values.size,totalRows:values.size,byStation(id){const v=values.get(id);if(v===undefined)return{value:null,score:null,level:'unknown',label:'資料不足'};const rank=sorted.length>1?sorted.filter(x=>x<v).length/(sorted.length-1):.5;return{value:v,score:100*(1-rank),level:rank<1/3?'low':rank<2/3?'mid':'high',label:rank<1/3?'相對較低':rank<2/3?'相對中等':'相對較高'};}};}
 return{stations,months,route,plan,recommend,queryTraffic,trafficSnapshot,legacyCrowd,hasOD:profileMap.size>0,odMeta,backtest:backtest||null,weights:WEIGHTS,addDateMinutes,timeMinutes};
}
const api={createEngine,norm,addDateMinutes,timeMinutes};if(typeof module!=='undefined')module.exports=api;else root.MetroEngine=api;
})(typeof window!=='undefined'?window:globalThis);
