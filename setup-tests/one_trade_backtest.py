import requests, pandas as pd, numpy as np, io, zipfile, json
from pathlib import Path
CACHE=Path('/tmp/onetrade'); CACHE.mkdir(exist_ok=True)
END=pd.Timestamp('2026-12-24 21:00',tz='UTC'); START=pd.Timestamp('2024-12-24',tz='UTC')

def fetch(sym):
    f=CACHE/f'{sym}-1m.pkl'
    if f.exists(): return pd.read_pickle(f)
    months=[];y,m=2024,12
    while (y,m)<=(2026,11):
        months.append(f"{y}-{m:02d}");m+=1
        if m>12:m=1;y+=1
    urls=[f"https://data.binance.vision/data/spot/monthly/klines/{sym}/1m/{sym}-1m-{mo}.zip" for mo in months]
    urls+=[f"https://data.binance.vision/data/spot/daily/klines/{sym}/1m/{sym}-1m-2026-12-{d:02d}.zip" for d in range(1,25)]
    frames=[];s=requests.Session()
    for u in urls:
        r=s.get(u,timeout=120)
        if r.status_code!=200: print('skip',u,r.status_code);continue
        z=zipfile.ZipFile(io.BytesIO(r.content));raw=pd.read_csv(z.open(z.namelist()[0]),header=None)
        if str(raw.iloc[0,0]).lower().startswith('open'): raw=raw.iloc[1:].reset_index(drop=True)
        frames.append(raw.iloc[:,:6])
    df=pd.concat(frames,ignore_index=True);df.columns=['time','open','high','low','close','vol']
    for c in df.columns: df[c]=pd.to_numeric(df[c],errors='coerce')
    df=df.dropna();df['time']=np.where(df.time>1e14,df.time/1000,df.time)
    df['time']=pd.to_datetime(df.time,unit='ms',utc=True)
    df=df[(df.time>=START)&(df.time<END)].drop_duplicates('time').sort_values('time').reset_index(drop=True)
    df.to_pickle(f);print(sym,len(df),df.time.iloc[0],df.time.iloc[-1]);return df

def atr(df,n=14):
    tr=pd.concat([df.high-df.low,(df.high-df.close.shift()).abs(),(df.low-df.close.shift()).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/n,adjust=False).mean()
def resample(df,mins):
    return df.set_index('time').resample(f'{mins}min',label='left',closed='left').agg({'open':'first','high':'max','low':'min','close':'last','vol':'sum'}).dropna().reset_index()

def prepare(base,entry_mins):
    df=base if entry_mins==1 else resample(base,entry_mins)
    df=df.reset_index(drop=True);df['atr']=atr(df)
    h=resample(base,60);h['atr']=atr(h);h['ema50']=h.close.ewm(span=50,adjust=False).mean();h['ema200']=h.close.ewm(span=200,adjust=False).mean()
    # 1h pivot zones 3/3, available only after right bars close (no lookahead)
    events=[];hv,lv,ht=h.high.values,h.low.values,h.time.values
    for i in range(3,len(h)-3):
        avail=ht[i+3]+np.timedelta64(60,'m')
        if hv[i]>hv[i-3:i].max() and hv[i]>hv[i+1:i+4].max():events.append((avail,'H',hv[i]))
        if lv[i]<lv[i-3:i].min() and lv[i]<lv[i+1:i+4].min():events.append((avail,'L',lv[i]))
    events.sort(key=lambda x:x[0]);n=len(df);times=df.time.values
    ph1=np.full(n,np.nan);ph2=np.full(n,np.nan);pl1=np.full(n,np.nan);pl2=np.full(n,np.nan)
    newh=np.zeros(n,bool);newl=np.zeros(n,bool);ph=[];pl=[];ei=0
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
    idx=np.searchsorted(h.time.values,times-np.timedelta64(60,'m'),side='right')-1
    def take(col):
        v=h[col].values;return np.where(idx>=0,v[np.maximum(idx,0)],np.nan)
    o,hi,lo,c=df.open.values,df.high.values,df.low.values,df.close.values
    rng=hi-lo;up=hi-np.maximum(o,c);down=np.minimum(o,c)-lo
    rejS=np.zeros(n,bool);rejB=np.zeros(n,bool)
    with np.errstate(invalid='ignore',divide='ignore'):
        rejS[1:]=(c[1:]<o[1:])&(((rng[1:]>0)&(up[1:]/rng[1:]>=0.4))|((c[:-1]>o[:-1])&(c[1:]<o[:-1])))
        rejB[1:]=(c[1:]>o[1:])&(((rng[1:]>0)&(down[1:]/rng[1:]>=0.4))|((c[:-1]<o[:-1])&(c[1:]>o[:-1])))
    return dict(df=df,ph1=ph1,ph2=ph2,pl1=pl1,pl2=pl2,newh=newh,newl=newl,atrh=take('atr'),
                ema50=take('ema50'),ema200=take('ema200'),rejS=rejS,rejB=rejB)

def simulate_exit(df,i,side,entry,sl,dist,variant):
    """Walk bars from i (entry bar) ; adverse-first within a bar. Returns R gross, exit idx."""
    hi,lo=df.high.values,df.low.values
    def px(r): return entry+side*r*dist
    be=False;partial=False
    for j in range(i,len(df)):
        adverse = lo[j] if side==1 else hi[j]
        favour  = hi[j] if side==1 else lo[j]
        stop = entry if be else sl
        # adverse first
        if (side==1 and adverse<=stop) or (side==-1 and adverse>=stop):
            if variant=='b' and partial: return 1.0,j          # 0.5*2R + 0.5*0
            return (0.0 if be else -1.0),j
        if variant=='a':
            if (side==1 and favour>=px(2)) or (side==-1 and favour<=px(2)): return 2.0,j
        else:
            if not be and ((side==1 and favour>=px(1)) or (side==-1 and favour<=px(1))): be=True
            if not partial and ((side==1 and favour>=px(2)) or (side==-1 and favour<=px(2))): partial=True
            if partial and ((side==1 and favour>=px(4)) or (side==-1 and favour<=px(4))): return 3.0,j
        if j-i>60*24*3:  # 3-day cap at 1m bars scale handled by caller via bar count? use time below
            pass
    return None,len(df)-1

def run(P,sym,variant,trend,weekday_only=False):
    df=P['df'];gold=sym=='PAXGUSDT'
    o,hi,lo,c,at=df.open.values,df.high.values,df.low.values,df.close.values,df.atr.values
    times=df.time;hours=times.dt.hour.values;wd=times.dt.weekday.values;dates=times.dt.date.values
    res_used=res_broken=sup_used=sup_broken=False;busy=-1;trades=[];perday={}
    max_hold_bars=int(3*24*60/(1 if len(df)>400000 else 5))
    for i in range(300,len(df)-1):
        if P['newh'][i]:res_used=res_broken=False
        if P['newl'][i]:sup_used=sup_broken=False
        if np.isnan(P['ph2'][i]) or np.isnan(P['pl2'][i]) or np.isnan(P['atrh'][i]):continue
        atrh=P['atrh'][i]
        res_top=max(P['ph1'][i],P['ph2'][i]);res_bot=min(P['ph1'][i],P['ph2'][i])-0.3*atrh;res_valid=abs(P['ph1'][i]-P['ph2'][i])<=1.0*atrh
        sup_bot=min(P['pl1'][i],P['pl2'][i]);sup_top=max(P['pl1'][i],P['pl2'][i])+0.3*atrh;sup_valid=abs(P['pl1'][i]-P['pl2'][i])<=1.0*atrh
        if res_valid and c[i]>res_top+0.5*atrh:res_broken=True
        if sup_valid and c[i]<sup_bot-0.5*atrh:sup_broken=True
        if i<=busy:continue
        if not(2<=hours[i]<22):continue                      # 05:00-01:00 Riyadh
        if weekday_only and wd[i]>=5:continue
        if perday.get(dates[i],0)>=3:continue
        up=P['ema50'][i]>P['ema200'][i]
        sell=res_valid and not res_used and not res_broken and hi[i]>=res_bot and hi[i]<=res_top+0.5*atrh and c[i]<res_top and c[i]>=res_bot-1.0*atrh and P['rejS'][i] and (not trend or not up)
        buy =sup_valid and not sup_used and not sup_broken and lo[i]<=sup_top and lo[i]>=sup_bot-0.5*atrh and c[i]>sup_bot and c[i]<=sup_top+1.0*atrh and P['rejB'][i] and (not trend or up)
        if not(sell or buy):continue
        side=-1 if sell else 1
        entry=o[i+1]
        buf=0.3 if gold else 0.0005*entry
        sl=(hi[i]+buf) if side==-1 else (lo[i]-buf)
        dist=abs(entry-sl)
        if gold:
            if dist<1.0 or dist>5.0: 
                if sell:res_used=True
                else:sup_used=True
                continue
            cost_r=0.40/dist                                # $0.40/oz round-trip spread+slippage
        else:
            if dist<0.0008*entry or dist>0.006*entry:
                if sell:res_used=True
                else:sup_used=True
                continue
            cost_r=0.0010*entry/dist                        # 0.10% round-trip fees+spread
        # exit walk with hold cap
        sub=df.iloc[i+1:i+1+max_hold_bars]
        R,off=simulate_exit(sub.reset_index(drop=True),0,side,entry,sl,dist,variant)
        if R is None:  # time exit at last close
            last=sub.close.values[-1];R=side*(last-entry)/dist;off=len(sub)-1
            if variant=='b': R=min(R,3.0)
        trades.append(dict(time=times.iloc[i+1],side=side,R=R-cost_r,gross=R,cost=cost_r,dist=dist))
        perday[dates[i]]=perday.get(dates[i],0)+1
        busy=i+1+off
        if sell:res_used=True
        else:sup_used=True
    return trades

def stats(trades,weeks):
    if not trades:return dict(n=0)
    r=np.array([t['R'] for t in trades]);yrs={}
    for t in trades:yrs[t['time'].year]=yrs.get(t['time'].year,0)+t['R']
    cum=np.cumsum(r);dd=(cum-np.maximum.accumulate(cum)).min()
    streak=mx=0
    for x in r:
        streak=streak+1 if x<0 else 0;mx=max(mx,streak)
    gp=r[r>0].sum();gl=-r[r<0].sum()
    return dict(grossR=round(sum(t['gross'] for t in trades),2),avg_cost_r=round(float(np.mean([t['cost'] for t in trades])),3),n=len(r),win=round(100*(r>0).mean(),1),netR=round(r.sum(),2),
        pf=round(gp/gl,3) if gl>0 else None,maxDD=round(dd,2),loss_streak=mx,
        per_week=round(len(r)/weeks,2),by_year={k:round(v,2) for k,v in sorted(yrs.items())},
        buy_n=int(sum(1 for t in trades if t['side']==1)),sell_n=int(sum(1 for t in trades if t['side']==-1)),
        buy_R=round(sum(t['R'] for t in trades if t['side']==1),2),sell_R=round(sum(t['R'] for t in trades if t['side']==-1),2))

if __name__=='__main__':
    weeks=(END-START).days/7;out={}
    for sym in ['PAXGUSDT','BTCUSDT']:
        base=fetch(sym);print(sym,'bars',len(base))
        for tf in [1,5]:
            P=prepare(base,tf)
            for variant in ['a','b']:
                for trend in [False,True]:
                    for wdonly in ([False,True] if sym=='PAXGUSDT' else [False]):
                        key=f"{sym} {tf}m var-{variant} trend={'on' if trend else 'off'}" + (' weekday-only' if wdonly else '')
                        tr=run(P,sym,variant,trend,wdonly);out[key]=stats(tr,weeks);print(key,out[key],flush=True)
    Path('/tmp/onetrade/results.json').write_text(json.dumps(out,indent=1))
    print(json.dumps(out,indent=1))
