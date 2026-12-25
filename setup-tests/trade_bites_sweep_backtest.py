import requests, pandas as pd, numpy as np, json, math
from datetime import datetime, timezone
from pathlib import Path

BASE='https://data-api.binance.vision/api/v3/klines'
END=int(datetime(2026,12,21,14,40,tzinfo=timezone.utc).timestamp()*1000)
START=END-730*24*3600*1000
OUT=Path('/home/hatch/workspace/topics/pine-script')
GOAL=Path('/home/hatch/workspace/goals/goal/files')

def fetch(sym):
    rows=[];cur=START;s=requests.Session()
    while cur<END:
        r=s.get(BASE,params={'symbol':sym,'interval':'5m','startTime':cur,'endTime':END,'limit':1000},timeout=30)
        r.raise_for_status();d=r.json()
        if not d:break
        rows+=d;cur=d[-1][0]+300000
        if len(d)<1000:break
    df=pd.DataFrame(rows,columns=['time','open','high','low','close','vol','ct','qv','n','tbv','tqv','x'])
    for c in ['open','high','low','close','vol']:df[c]=df[c].astype(float)
    df['time']=pd.to_datetime(df.time,unit='ms',utc=True)
    return df[df.time<pd.Timestamp(END,unit='ms',tz='UTC')].drop_duplicates('time').reset_index(drop=True)

def atr(df):
    tr=pd.concat([df.high-df.low,(df.high-df.close.shift()).abs(),(df.low-df.close.shift()).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/14,adjust=False).mean()

def prepare(sym):
    gold=sym=='PAXGUSDT'; mins=30 if gold else 15; pr=1 if gold else 3
    df=fetch(sym);df['atr']=atr(df)
    h=df.set_index('time').resample(f'{mins}min',label='left',closed='left').agg({'open':'first','high':'max','low':'min','close':'last'}).dropna().reset_index()
    h['atr']=atr(h)
    events=[] # available_time, type, value
    hv=h.high.values;lv=h.low.values;ht=h.time.values
    for i in range(3,len(h)-pr):
        avail=ht[i+pr]+np.timedelta64(mins,'m')
        if hv[i]>hv[i-3:i].max() and hv[i]>hv[i+1:i+pr+1].max():events.append((avail,'H',hv[i]))
        if lv[i]<lv[i-3:i].min() and lv[i]<lv[i+1:i+pr+1].min():events.append((avail,'L',lv[i]))
    events.sort(key=lambda x:x[0])
    n=len(df);ph1=np.full(n,np.nan);ph2=np.full(n,np.nan);pl1=np.full(n,np.nan);pl2=np.full(n,np.nan)
    newh=np.zeros(n,bool);newl=np.zeros(n,bool);ph=[];pl=[];ei=0;times=df.time.values
    for i,t in enumerate(times):
        while ei<len(events) and events[ei][0]<=t:
            _,typ,val=events[ei]
            if typ=='H':ph.append(val);newh[i]=True
            else:pl.append(val);newl[i]=True
            ei+=1
        if len(ph)>=1:ph1[i]=ph[-1]
        if len(ph)>=2:ph2[i]=ph[-2]
        if len(pl)>=1:pl1[i]=pl[-1]
        if len(pl)>=2:pl2[i]=pl[-2]
    # last completed HTF ATR
    idx=np.searchsorted(h.time.values,times-np.timedelta64(mins,'m'),side='right')-1
    atrh=np.where(idx>=0,h.atr.values[np.maximum(idx,0)],np.nan)
    london=df.time.dt.tz_convert('Europe/London');ny=df.time.dt.tz_convert('America/New_York')
    sess=(((london.dt.weekday<5)&(london.dt.hour>=8)&(london.dt.hour<17))|((ny.dt.weekday<5)&(ny.dt.hour>=8)&(ny.dt.hour<17))).values
    o,hi,lo,c=df.open.values,df.high.values,df.low.values,df.close.values
    rng=hi-lo;up=hi-np.maximum(o,c);down=np.minimum(o,c)-lo
    rejS=np.zeros(n,bool);rejB=np.zeros(n,bool)
    rejS[1:]=(c[1:]<o[1:])&(((rng[1:]>0)&(up[1:]/np.where(rng[1:]==0,np.nan,rng[1:])>=0.4))|((c[:-1]>o[:-1])&(c[1:]<o[:-1])))
    rejB[1:]=(c[1:]>o[1:])&(((rng[1:]>0)&(down[1:]/np.where(rng[1:]==0,np.nan,rng[1:])>=0.4))|((c[:-1]<o[:-1])&(c[1:]>o[:-1])))
    return {'df':df,'gold':gold,'ph1':ph1,'ph2':ph2,'pl1':pl1,'pl2':pl2,'newh':newh,'newl':newl,'atrh':atrh,'sess':sess,'rejS':rejS,'rejB':rejB}

def run(P,sweep_mult,rr):
    df=P['df'];gold=P['gold'];o,hi,lo,c,at=df.open.values,df.high.values,df.low.values,df.close.values,df.atr.values
    ph1,ph2,pl1,pl2,atrh=P['ph1'],P['ph2'],P['pl1'],P['pl2'],P['atrh']
    res_used=res_broken=sup_used=sup_broken=False;busy=-1;trades=[]
    for i in range(50,len(df)):
        if P['newh'][i]:res_used=res_broken=False
        if P['newl'][i]:sup_used=sup_broken=False
        if np.isnan(ph2[i]) or np.isnan(pl2[i]) or np.isnan(atrh[i]):continue
        res_top=max(ph1[i],ph2[i]);res_bot=min(ph1[i],ph2[i])-0.3*atrh[i];res_valid=abs(ph1[i]-ph2[i])<=atrh[i]
        sup_bot=min(pl1[i],pl2[i]);sup_top=max(pl1[i],pl2[i])+0.3*atrh[i];sup_valid=abs(pl1[i]-pl2[i])<=atrh[i]
        if res_valid and c[i]>res_top+0.5*atrh[i]:res_broken=True
        if sup_valid and c[i]<sup_bot-0.5*atrh[i]:sup_broken=True
        if i<=busy or not P['sess'][i]:continue
        d=0;sl=None
        # Sweep beyond outer zone edge, then close back inside/below (sell) or inside/above (buy), with power/rejection candle.
        if res_valid and not res_used and not res_broken and hi[i]>res_top+sweep_mult*atrh[i] and c[i]<=res_top and P['rejS'][i]:
            d=-1;sl=hi[i]+0.2*at[i]
        elif gold and sup_valid and not sup_used and not sup_broken and lo[i]<sup_bot-sweep_mult*atrh[i] and c[i]>=sup_bot and P['rejB'][i]:
            d=1;sl=lo[i]-0.2*at[i]
        if not d:continue
        planned=abs(c[i]-sl)
        if planned<=0:continue
        cost=0.40 if gold else c[i]*0.0005
        entry=c[i]+cost if d==1 else c[i]-cost
        tp=entry+d*rr*planned
        outcome=None;exit_i=None
        for j in range(i+1,len(df)):
            hit_sl=lo[j]<=sl if d==1 else hi[j]>=sl
            hit_tp=hi[j]>=tp if d==1 else lo[j]<=tp
            if hit_sl:outcome=-(planned+cost)/planned;exit_i=j;break
            if hit_tp:outcome=(rr*planned-cost)/planned;exit_i=j;break
        if outcome is None:continue
        trades.append({'entry_time':str(df.time.iloc[i]),'exit_time':str(df.time.iloc[exit_i]),'direction':'BUY' if d==1 else 'SELL','entry':entry,'sl':sl,'tp':tp,'r':outcome,'bars':exit_i-i})
        busy=exit_i
        if d==-1:res_used=True
        else:sup_used=True
    return trades

def stats(tr):
    if not tr:return {'n':0,'win':0.0,'total_R':0.0,'exp_R':0.0,'pf':0.0,'dd_R':0.0}
    r=np.array([x['r'] for x in tr]);eq=np.cumsum(r);dd=eq-np.maximum.accumulate(eq);loss=r[r<0].sum()
    return {'n':int(len(r)),'win':round(float((r>0).mean()*100),1),'total_R':round(float(r.sum()),2),'exp_R':round(float(r.mean()),3),'pf':round(float(r[r>0].sum()/abs(loss)),2) if loss else None,'dd_R':round(float(dd.min()),2)}

results={};allrows=[]
for sym in ['BTCUSDT','PAXGUSDT']:
    P=prepare(sym);df=P['df'];bounds=[df.time.iloc[0]+(df.time.iloc[-1]-df.time.iloc[0])*k/4 for k in range(5)]
    results[sym]={'candles':len(df),'start':str(df.time.iloc[0]),'end':str(df.time.iloc[-1]),'bounds':[str(x) for x in bounds],'variants':{}}
    for sweep in [0,0.1,0.25]:
        for rr in [2,3,4]:
            tr=run(P,sweep,rr);key=f'sweep_{sweep}_rr_{rr}'
            parts=[]
            for k in range(4):
                parts.append(stats([x for x in tr if bounds[k]<=pd.Timestamp(x['entry_time'])<bounds[k+1]]))
            results[sym]['variants'][key]={'all':stats(tr),'buy':stats([x for x in tr if x['direction']=='BUY']),'sell':stats([x for x in tr if x['direction']=='SELL']),'parts':parts}
            for x in tr:allrows.append({'symbol':sym,'sweep_mult':sweep,'rr':rr,**x})
            print(sym,key,results[sym]['variants'][key]['all'],'parts',[p['total_R'] for p in parts],flush=True)
(OUT/'trade-bites-sweep-backtest-summary.json').write_text(json.dumps(results,indent=2))
pd.DataFrame(allrows).to_csv(OUT/'trade-bites-sweep-backtest-trades.csv',index=False)
pd.DataFrame(allrows).to_csv(GOAL/'trade-bites-sweep-backtest-trades.csv',index=False)
print(json.dumps(results,indent=2))
