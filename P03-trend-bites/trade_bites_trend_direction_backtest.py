import requests, pandas as pd, numpy as np, json
from datetime import datetime, timezone
from pathlib import Path
BASE='https://data-api.binance.vision/api/v3/klines'
END=int(datetime(2026,12,24,12,29,tzinfo=timezone.utc).timestamp()*1000)
START=END-730*24*3600*1000
OUT=Path('/home/hatch/workspace/topics/pine-script'); GOAL=Path('/home/hatch/workspace/goals/goal/files')

def fetch(sym):
    import io,zipfile
    frames=[];s=requests.Session()
    months=[]
    y,m=2024,12
    while (y,m)<=(2026,11):
        months.append(f"{y}-{m:02d}");m+=1
        if m>12:m=1;y+=1
    urls=[f"https://data.binance.vision/data/spot/monthly/klines/{sym}/5m/{sym}-5m-{mo}.zip" for mo in months]
    urls+=[f"https://data.binance.vision/data/spot/daily/klines/{sym}/5m/{sym}-5m-2026-12-{d:02d}.zip" for d in range(1,24)]
    for u in urls:
        r=s.get(u,timeout=60)
        if r.status_code!=200:
            print("skip",u,r.status_code);continue
        z=zipfile.ZipFile(io.BytesIO(r.content));name=z.namelist()[0]
        raw=pd.read_csv(z.open(name),header=None)
        # archive may have header row
        if str(raw.iloc[0,0]).lower().startswith('open'):
            raw=raw.iloc[1:].reset_index(drop=True)
        frames.append(raw)
    df=pd.concat(frames,ignore_index=True)
    df=df.iloc[:,:12];df.columns=['time','open','high','low','close','vol','ct','qv','n','tbv','tqv','x']
    for c in ['time','open','high','low','close','vol']:df[c]=pd.to_numeric(df[c],errors='coerce')
    df=df.dropna(subset=['time'])
    # timestamps may be microseconds in newer archives
    df['time']=np.where(df.time>1e14,df.time/1000,df.time)
    df['time']=pd.to_datetime(df.time,unit='ms',utc=True)
    df=df[(df.time>=pd.Timestamp(START,unit='ms',tz='UTC'))&(df.time<pd.Timestamp(END,unit='ms',tz='UTC'))]
    return df.drop_duplicates('time').sort_values('time').reset_index(drop=True)

def atr(df):
    tr=pd.concat([df.high-df.low,(df.high-df.close.shift()).abs(),(df.low-df.close.shift()).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/14,adjust=False).mean()

def adx(df,n=14):
    up=df.high.diff(); dn=-df.low.diff()
    pdm=np.where((up>dn)&(up>0),up,0.0); mdm=np.where((dn>up)&(dn>0),dn,0.0)
    tr=pd.concat([df.high-df.low,(df.high-df.close.shift()).abs(),(df.low-df.close.shift()).abs()],axis=1).max(axis=1)
    a=1/n
    atr_=tr.ewm(alpha=a,adjust=False).mean()
    pdi=100*pd.Series(pdm,index=df.index).ewm(alpha=a,adjust=False).mean()/atr_
    mdi=100*pd.Series(mdm,index=df.index).ewm(alpha=a,adjust=False).mean()/atr_
    dx=100*(pdi-mdi).abs()/(pdi+mdi)
    return dx.ewm(alpha=a,adjust=False).mean()

def resample(df,mins):
    return df.set_index('time').resample(f'{mins}min',label='left',closed='left').agg({'open':'first','high':'max','low':'min','close':'last','vol':'sum'}).dropna().reset_index()

def prepare(sym,entry_mins):
    gold=sym=='PAXGUSDT'; htf_mins=30 if gold else 15; pr=1 if gold else 3
    base=fetch(sym)
    df=base if entry_mins==5 else resample(base,entry_mins)
    df=df.reset_index(drop=True); df['atr']=atr(df); df['ema200c']=df.close.ewm(span=200,adjust=False).mean()
    h=resample(base,htf_mins); h['atr']=atr(h)
    events=[]; hv,lv,ht=h.high.values,h.low.values,h.time.values
    for i in range(3,len(h)-pr):
        avail=ht[i+pr]+np.timedelta64(htf_mins,'m')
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
    idx=np.searchsorted(h.time.values,times-np.timedelta64(htf_mins,'m'),side='right')-1
    atrh=np.where(idx>=0,h.atr.values[np.maximum(idx,0)],np.nan)
    # 1h indicators, last completed 1h bar only
    h1=resample(base,60); h1['adx']=adx(h1); h1['ema50']=h1.close.ewm(span=50,adjust=False).mean(); h1['ema200']=h1.close.ewm(span=200,adjust=False).mean(); h1['atr']=atr(h1)
    idx1=np.searchsorted(h1.time.values,times-np.timedelta64(60,'m'),side='right')-1
    def take(col):
        v=h1[col].values; return np.where(idx1>=0,v[np.maximum(idx1,0)],np.nan)
    adx1,ema50,ema200,atr1=take('adx'),take('ema50'),take('ema200'),take('atr')
    # 24h range from 1h bars (completed)
    h1['rng24']=h1.high.rolling(24).max()-h1.low.rolling(24).min()
    rng24=take('rng24')
    h4=resample(base,240); h4['ema50']=h4.close.ewm(span=50,adjust=False).mean(); h4['ema200']=h4.close.ewm(span=200,adjust=False).mean()
    idx4=np.searchsorted(h4.time.values,times-np.timedelta64(240,'m'),side='right')-1
    def take4(col):
        v=h4[col].values; return np.where(idx4>=0,v[np.maximum(idx4,0)],np.nan)
    ema50_4h,ema200_4h=take4('ema50'),take4('ema200')
    london=df.time.dt.tz_convert('Europe/London');ny=df.time.dt.tz_convert('America/New_York')
    sess=np.ones(n,bool) if True else (((london.dt.weekday<5)&(london.dt.hour>=8)&(london.dt.hour<17))|((ny.dt.weekday<5)&(ny.dt.hour>=8)&(ny.dt.hour<17))).values
    o,hi,lo,c=df.open.values,df.high.values,df.low.values,df.close.values
    rng=hi-lo;up=hi-np.maximum(o,c);down=np.minimum(o,c)-lo
    rejS=np.zeros(n,bool);rejB=np.zeros(n,bool)
    rejS[1:]=(c[1:]<o[1:])&(((rng[1:]>0)&(up[1:]/np.where(rng[1:]==0,np.nan,rng[1:])>=0.4))|((c[:-1]>o[:-1])&(c[1:]<o[:-1])))
    rejB[1:]=(c[1:]>o[1:])&(((rng[1:]>0)&(down[1:]/np.where(rng[1:]==0,np.nan,rng[1:])>=0.4))|((c[:-1]<o[:-1])&(c[1:]>o[:-1])))
    return dict(df=df,gold=gold,ph1=ph1,ph2=ph2,pl1=pl1,pl2=pl2,newh=newh,newl=newl,atrh=atrh,sess=sess,rejS=rejS,rejB=rejB,ema200c=df.ema200c.values,adx1=adx1,ema50=ema50,ema200=ema200,atr1=atr1,rng24=rng24,ema50_4h=ema50_4h,ema200_4h=ema200_4h)

def run(P,variant,rr=4.0):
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
        sell_sig=res_valid and not res_used and not res_broken and hi[i]>=res_bot and hi[i]<=res_top and P['rejS'][i]
        buy_sig=variant!='base' and sup_valid and not sup_used and not sup_broken and lo[i]<=sup_top and lo[i]>=sup_bot and P['rejB'][i]
        # trend direction decides which side is even considered
        if variant=='trend1h':
            if P['ema50'][i]>P['ema200'][i]: sell_sig=False
            elif P['ema50'][i]<P['ema200'][i]: buy_sig=False
            else: sell_sig=buy_sig=False
        if variant=='trend4h':
            if P['ema50_4h'][i]>P['ema200_4h'][i]: sell_sig=False
            elif P['ema50_4h'][i]<P['ema200_4h'][i]: buy_sig=False
            else: sell_sig=buy_sig=False
        if variant=='trend1h_adx30':
            if P['ema50'][i]>P['ema200'][i]: sell_sig=False
            elif P['ema50'][i]<P['ema200'][i]: buy_sig=False
            else: sell_sig=buy_sig=False
            if not (P['adx1'][i]>=30): sell_sig=buy_sig=False
        d=0;sl=None
        if sell_sig:
            d=-1;sl=res_top+0.2*at[i]
        elif buy_sig:
            d=1;sl=sup_bot-0.2*at[i]
        if not d:continue
        # filters (signal skipped, zone NOT consumed - as a trader filtering would leave zone unused; note in report)
        if variant=='adx25' and not (P['adx1'][i]>=25):continue
        if variant=='adx30' and not (P['adx1'][i]>=30):continue
        if variant=='ema_trend':
            if d==-1 and not (c[i]<P['ema200c'][i]):continue
            if d==1 and not (c[i]>P['ema200c'][i]):continue
        if variant=='ema1h_trend':
            if d==-1 and not (P['ema50'][i]<P['ema200'][i]):continue
            if d==1 and not (P['ema50'][i]>P['ema200'][i]):continue
        if variant=='sideways_out':
            if not (P['adx1'][i]>=20 and P['rng24'][i]>=3*P['atr1'][i]):continue
        planned=abs(c[i]-sl)
        if planned<=0:continue
        cost=0.40 if gold else c[i]*0.0005
        entry=c[i]+cost if d==1 else c[i]-cost
        tp=c[i]+d*rr*planned  # TP from signal close as original report
        outcome=None;exit_i=None
        for j in range(i+1,len(df)):
            hit_sl=lo[j]<=sl if d==1 else hi[j]>=sl
            hit_tp=hi[j]>=tp if d==1 else lo[j]<=tp
            if hit_sl:outcome=-(planned+cost)/planned;exit_i=j;break
            if hit_tp:outcome=(rr*planned-cost)/planned;exit_i=j;break
        if outcome is None:continue
        trades.append({'entry_time':str(df.time.iloc[i]),'direction':'BUY' if d==1 else 'SELL','r':outcome,'adx1':float(P['adx1'][i])})
        busy=exit_i
        if d==-1:res_used=True
        else:sup_used=True
    return trades

def stats(tr):
    if not tr:return {'n':0,'win':0.0,'R':0.0,'pf':0.0,'dd':0.0}
    r=np.array([x['r'] for x in tr]);eq=np.cumsum(r);dd=eq-np.maximum.accumulate(eq);loss=r[r<0].sum()
    return {'n':int(len(r)),'win':round(float((r>0).mean()*100),1),'R':round(float(r.sum()),2),'pf':round(float(r[r>0].sum()/abs(loss)),2) if loss else None,'dd':round(float(dd.min()),2)}

results={}
for sym in ['BTCUSDT','PAXGUSDT']:
    for tf in [5,15]:
        P=prepare(sym,tf);df=P['df']
        start=df.time.iloc[0]; mid=start+pd.Timedelta(days=365); last3=pd.Timestamp(END,unit='ms',tz='UTC')-pd.Timedelta(days=90)
        key=f'{sym}_{tf}m';results[key]={'candles':len(df),'start':str(start),'end':str(df.time.iloc[-1]),'variants':{}}
        for var in ['base','both','trend1h','trend4h','trend1h_adx30']:
            tr=run(P,var,rr=3.0 if sym=='PAXGUSDT' else 4.0)
            def sel(f):return stats([x for x in tr if f(pd.Timestamp(x['entry_time']))])
            results[key]['variants'][var]={'all':stats(tr),'y1':sel(lambda t:t<mid),'y2':sel(lambda t:t>=mid),'last3m':sel(lambda t:t>=last3),
                'buy':stats([x for x in tr if x['direction']=='BUY']),'sell':stats([x for x in tr if x['direction']=='SELL'])}
            v=results[key]['variants'][var]
            print(key,var,'all',v['all'],'y1',v['y1'],'y2',v['y2'],'buy',v['buy'],'sell',v['sell'],'last3m',v['last3m'],flush=True)
(OUT/'trade-bites-trend-direction-summary.json').write_text(json.dumps(results,indent=2))
print('DONE')
