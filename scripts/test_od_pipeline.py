import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_od import load_network, Router, read_month, process_month, hist_key

root=Path(__file__).resolve().parents[1]
network,aliases,graph=load_network(); router=Router(graph)
fixture=root/'tests'/'fixtures'/'od-sample.csv'
entry,arrival,dates,active_entry,active_arrival,entry_by_date,arrival_by_date,stats,unknown=read_month(fixture,'202611',aliases,router)
assert len(dates)==5
assert entry[('2026-11-02','台北車站',14)]==100
assert '台北車站' in active_entry and '西門' in active_arrival
assert arrival[('2026-11-02','西門',14)]>0
assert arrival[('2026-11-02','西門',15)]>0
assert abs(arrival[('2026-11-02','西門',14)]+arrival[('2026-11-02','西門',15)]-100)<1e-6
hist={}; backtest={}
stats2=process_month(fixture,'202611',hist,backtest,aliases,router)
assert hist[hist_key('台北車站','entry',11,1,14)][0]==5
assert hist[hist_key('台北車站','entry',0,1,14)][0]==5
assert backtest.get('overall',{}).get('observations',0)>0
print('OD parser, route-shift arrival estimate, monthly/hourly aggregation and walk-forward backtest tests passed.')
from update_od import add_hist, hist_quantile, save_state, load_hist_state, profiles_from_hist
with tempfile.TemporaryDirectory() as td:
    state=Path(td)/'hist.json.gz'
    h={}; key=hist_key('台北車站','entry',11,1,14)
    for value in [0,10,20,30,40]: add_hist(h,key,value)
    assert h[key][0]==5 and hist_quantile(h[key],.5)>0
    save_state(h,state); loaded=load_hist_state(state)
    assert loaded[key][0]==5 and profiles_from_hist(loaded)[0][0]=='台北車站'
print('OD histogram persistence and compact profile export tests passed.')
