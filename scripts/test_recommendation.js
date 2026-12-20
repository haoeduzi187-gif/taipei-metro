const assert=require('node:assert/strict');
const fs=require('fs'),path=require('path'),{createEngine,addDateMinutes}=require('../js/engine.js');
const load=n=>JSON.parse(fs.readFileSync(path.join(__dirname,'../data',n),'utf8'));
const network=load('metro-network.json'),travel=load('travel.json'),legacy=load('stations.json');
const profiles=[];
for(let i=0;i<network.stations.length;i++){
  const station=network.stations[i].id;
  for(const metric of ['entry','arrival']){
    const base=(metric==='entry'?500:220)+i*(metric==='entry'?11:5);
    for(const month of [0,1,11,12]) for(let hour=0;hour<24;hour++){
      profiles.push([station,metric,month,1,hour,12,Math.round(base*.8),base,Math.round(base*1.2),base]);
    }
  }
}
const od={meta:{coverage_start:'2017-01',coverage_end:'2026-11',processed_months:119,route_match_rate:.98},profiles};
const bt={entry:{validated:true,mae:145,wape:.12,rmse:210,observations:10000}};
const e=createEngine(network,travel,legacy,od,bt);
const p={area:'不限區域',activities:['散步','美食'],budget:800,duration:240,people:2,origin:'台北車站',travelDate:'2026-12-28',departureTime:'14:00',returnTime:'19:00'};
const results=e.recommend(p);assert(results.length>0);
for(const r of results){
  assert(r.trip.total<=p.budget);
  assert(r.trip.minutes<=p.duration);
  assert(r.route.nodes[0]===p.origin);
  assert(r.route.nodes.at(-1)===r.station);
  assert(r.components['出發站進站人流']!==null);
  assert(r.components['目的地抵達人流']!==null);
  assert(r.components['返程進站人流']!==null);
  assert(r.arrival.time && r.traffic.arrival.sampleDays>=3);
}
assert(e.hasOD===true);
assert(Object.values(e.weights).reduce((a,b)=>a+b,0)===100);
assert(e.queryTraffic('台北車站','entry','2026-12-28','14:00').available);
assert(e.trafficSnapshot('entry','2026-12-28','14:00').count===network.stations.length);
assert(e.route('板橋','淡水').transfers===1);
assert(e.route('台北車站','台北車站').minutes===0);
assert(network.stations.every(s=>e.route('台北車站',s.id)));
assert(addDateMinutes('2026-12-28','14:00',65).time==='15:05');
const overnight=e.recommend({...p,departureTime:'23:00',returnTime:'01:00'});assert(overnight.length>0&&overnight.every(x=>x.returnDate==='2026-12-29'));
const arrivalAnchored=e.recommend({...p,timeMode:'arrival',arrivalTime:'15:00',returnTime:'19:00'});assert(arrivalAnchored.length>0);for(const r of arrivalAnchored){assert.equal(r.arrival.date,'2026-12-28');assert.equal(r.arrival.time,'15:00');const expected=addDateMinutes('2026-12-28','15:00',-r.route.minutes);assert.deepEqual(r.departure,expected);assert(r.returnDate==='2026-12-28'||r.returnDate==='2026-12-29');}
const noOD=createEngine(network,travel,legacy,{profiles:[]},null);
const fallback=noOD.recommend(p);assert(fallback.length>0);assert(fallback.every(x=>x.components['目的地抵達人流']===null&&x.availableWeight===70));
assert(noOD.hasOD===false);
console.log('Recommendation tests passed: 7 weighted dimensions, departure/arrival/return OD profiles, time estimate, fallback without OD, route graph. Stations:',network.stations.length);
