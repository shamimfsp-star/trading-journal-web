import requests, pandas as pd, numpy as np, json, io, zipfile, os
from datetime import datetime, timezone
from pathlib import Path

END=int(datetime(2026,12,24,12,29,tzinfo=timezone.utc).timestamp()*1000)
START=END-730*24*3600*1000

def fetch_binance(sym):
    cache=f'/tmp/{sym}_5m.pkl'
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    frames=[];s=requests.Session()
    months=[];y,m=2024,12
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
        if str(raw.iloc[0,0]).lower().startswith('open'):
            raw=raw.iloc[1:].reset_index(drop=True)
        frames.append(raw)
    df=pd.concat(frames,ignore_index=True)
    df=df.iloc[:,:12];df.columns=['time','open','high','low','close','vol','ct','qv','n','tbv','tqv','x']
    for c in ['time','open','high','low','close','vol']:df[c]=pd.to_numeric(df[c],errors='coerce')
    df=df.dropna(subset=['time'])
    df['time']=np.where(df.time>1e14,df.time/1000,df.time)
    df['time']=pd.to_datetime(df.time,unit='ms',utc=True)
    df=df[(df.time>=pd.Timestamp(START,unit='ms',tz='UTC'))&(df.time<pd.Timestamp(END,unit='ms',tz='UTC'))]
    df=df.drop_duplicates('time').sort_values('time').reset_index(drop=True)[['time','open','high','low','close','vol']]
    df.to_pickle(cache)
    return df

def fetch_yahoo(sym, interval, rng):
    cache=f"/tmp/yahoo_{sym.replace('=','_').replace('^','')}_{interval}_{rng}.pkl"
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    url=f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={interval}&range={rng}&includePrePost=false"
    r=requests.get(url,headers={'User-Agent':'Mozilla/5.0'},timeout=60)
    j=r.json()['chart']['result'][0]
    ts=j['timestamp']; q=j['indicators']['quote'][0]
    df=pd.DataFrame({'time':pd.to_datetime(ts,unit='s',utc=True),'open':q['open'],'high':q['high'],'low':q['low'],'close':q['close'],'vol':q.get('volume')})
    df=df.dropna(subset=['open','high','low','close']).sort_values('time').reset_index(drop=True)
    df.to_pickle(cache)
    return df

def atr_s(df):
    tr=pd.concat([df.high-df.low,(df.high-df.close.shift()).abs(),(df.low-df.close.shift()).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/14,adjust=False).mean()

def dmi(df,n=14):
    up=df.high.diff(); dn=-df.low.diff()
    pdm=np.where((up>dn)&(up>0),up,0.0); mdm=np.where((dn>up)&(dn>0),dn,0.0)
    tr=pd.concat([df.high-df.low,(df.high-df.close.shift()).abs(),(df.low-df.close.shift()).abs()],axis=1).max(axis=1)
    a=1/n; atr_=tr.ewm(alpha=a,adjust=False).mean()
    pdi=100*pd.Series(pdm,index=df.index).ewm(alpha=a,adjust=False).mean()/atr_
    mdi=100*pd.Series(mdm,index=df.index).ewm(alpha=a,adjust=False).mean()/atr_
    dx=100*(pdi-mdi).abs()/(pdi+mdi)
    return pdi,mdi,dx.ewm(alpha=a,adjust=False).mean()

def resample(df,mins):
    return df.set_index('time').resample(f'{mins}min',label='left',closed='left').agg({'open':'first','high':'max','low':'min','close':'last','vol':'sum'}).dropna().reset_index()

def gold_open_filter(base):
    t=base.time; wd=t.dt.weekday; hr=t.dt.hour+t.dt.minute/60
    keep=((wd>=0)&(wd<=3))|((wd==4)&(hr<21))|((wd==6)&(hr>=22))
    return base[keep].reset_index(drop=True)

def prepare(base, entry_mins=15, zone_mins=15, pivot_right=3):
    df=base if entry_mins==5 else resample(base,entry_mins)
    df=df.reset_index(drop=True); df['atr']=atr_s(df)
    h=resample(base,zone_mins); h['atr']=atr_s(h)
    events=[]; hv,lv,ht=h.high.values,h.low.values,h.time.values
    for i in range(3,len(h)-pivot_right):
        avail=ht[i+pivot_right]+np.timedelta64(zone_mins,'m')
        if hv[i]>hv[i-3:i].max() and hv[i]>hv[i+1:i+pivot_right+1].max():events.append((avail,'H',hv[i]))
        if lv[i]<lv[i-3:i].min() and lv[i]<lv[i+1:i+pivot_right+1].min():events.append((avail,'L',lv[i]))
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
    idx=np.searchsorted(h.time.values,times-np.timedelta64(zone_mins,'m'),side='right')-1
    atrh=np.where(idx>=0,h.atr.values[np.maximum(idx,0)],np.nan)
    # 1h trend indicators (completed bars)
    h1=resample(base,60); pdi,mdi,adx=dmi(h1); h1['adx']=adx; h1['pdi']=pdi; h1['mdi']=mdi
    h1['ema50']=h1.close.ewm(span=50,adjust=False).mean(); h1['ema200']=h1.close.ewm(span=200,adjust=False).mean(); h1['atr']=atr_s(h1)
    sign=np.sign(h1.ema50-h1.ema200).values
    age=np.zeros(len(h1),int)
    for i in range(1,len(h1)):
        age[i]=age[i-1]+1 if sign[i]==sign[i-1] and sign[i]!=0 else 0
    h1['trend_age']=age
    idx1=np.searchsorted(h1.time.values,times-np.timedelta64(60,'m'),side='right')-1
    def take(col):
        v=h1[col].values.astype(float); return np.where(idx1>=0,v[np.maximum(idx1,0)],np.nan)
    o,hi,lo,c=df.open.values,df.high.values,df.low.values,df.close.values
    rng=hi-lo;up=hi-np.maximum(o,c);down=np.minimum(o,c)-lo
    rejS=np.zeros(n,bool);rejB=np.zeros(n,bool)
    rejS[1:]=(c[1:]<o[1:])&(((rng[1:]>0)&(up[1:]/np.where(rng[1:]==0,np.nan,rng[1:])>=0.4))|((c[:-1]>o[:-1])&(c[1:]<o[:-1])))
    rejB[1:]=(c[1:]>o[1:])&(((rng[1:]>0)&(down[1:]/np.where(rng[1:]==0,np.nan,rng[1:])>=0.4))|((c[:-1]<o[:-1])&(c[1:]>o[:-1])))
    engulfS=np.zeros(n,bool);engulfB=np.zeros(n,bool)
    engulfS[1:]=(c[1:]<o[1:])&(c[:-1]>o[:-1])&(c[1:]<o[:-1])
    engulfB[1:]=(c[1:]>o[1:])&(c[:-1]<o[:-1])&(c[1:]>o[:-1])
    return dict(df=df,ph1=ph1,ph2=ph2,pl1=pl1,pl2=pl2,newh=newh,newl=newl,atrh=atrh,rejS=rejS,rejB=rejB,
                engulfS=engulfS,engulfB=engulfB,
                adx1=take('adx'),pdi=take('pdi'),mdi=take('mdi'),ema50=take('ema50'),ema200=take('ema200'),
                atr1=take('atr'),trend_age=take('trend_age'))

def run(P, rr, adx_min, sell_only=False, cost_fn=None, extra_filter=None):
    df=P['df'];o,hi,lo,c,at=df.open.values,df.high.values,df.low.values,df.close.values,df.atr.values
    ph1,ph2,pl1,pl2,atrh=P['ph1'],P['ph2'],P['pl1'],P['pl2'],P['atrh']
    res_used=res_broken=sup_used=sup_broken=False;busy=-1;trades=[]
    res_touches=0;sup_touches=0
    for i in range(50,len(df)):
        if P['newh'][i]:res_used=res_broken=False;res_touches=0
        if P['newl'][i]:sup_used=sup_broken=False;sup_touches=0
        if np.isnan(ph2[i]) or np.isnan(pl2[i]) or np.isnan(atrh[i]):continue
        res_top=max(ph1[i],ph2[i]);res_bot=min(ph1[i],ph2[i])-0.3*atrh[i];res_valid=abs(ph1[i]-ph2[i])<=atrh[i]
        sup_bot=min(pl1[i],pl2[i]);sup_top=max(pl1[i],pl2[i])+0.3*atrh[i];sup_valid=abs(pl1[i]-pl2[i])<=atrh[i]
        if res_valid and c[i]>res_top+0.5*atrh[i]:res_broken=True
        if sup_valid and c[i]<sup_bot-0.5*atrh[i]:sup_broken=True
        # count zone touches (prior candles)
        touch_res_now = res_valid and hi[i]>=res_bot and hi[i]<=res_top
        touch_sup_now = sup_valid and lo[i]<=sup_top and lo[i]>=sup_bot
        if i<=busy:
            if touch_res_now:res_touches+=1
            if touch_sup_now:sup_touches+=1
            continue
        up_trend=P['ema50'][i]>P['ema200'][i]; dn_trend=P['ema50'][i]<P['ema200'][i]
        sell_sig=res_valid and not res_used and not res_broken and touch_res_now and P['rejS'][i] and dn_trend
        buy_sig=(not sell_only) and sup_valid and not sup_used and not sup_broken and touch_sup_now and P['rejB'][i] and up_trend
        if not (P['adx1'][i]>=adx_min):sell_sig=buy_sig=False
        d=0;sl=None
        if sell_sig:d=-1;sl=res_top+0.2*at[i]
        elif buy_sig:d=1;sl=sup_bot-0.2*at[i]
        if not d:
            if touch_res_now:res_touches+=1
            if touch_sup_now:sup_touches+=1
            continue
        planned=abs(c[i]-sl)
        if planned<=0:continue
        feat=dict(
            adx=float(P['adx1'][i]),
            di_diff=float((P['mdi'][i]-P['pdi'][i]) if d==-1 else (P['pdi'][i]-P['mdi'][i])),
            ema_gap_pct=float(abs(P['ema50'][i]-P['ema200'][i])/c[i]*100),
            trend_age_h=float(P['trend_age'][i]),
            ext_atr1=float(abs(c[i]-P['ema50'][i])/P['atr1'][i]) if P['atr1'][i]>0 else np.nan,
            candle_atr=float((hi[i]-lo[i])/at[i]) if at[i]>0 else np.nan,
            body_ratio=float(abs(c[i]-o[i])/(hi[i]-lo[i])) if hi[i]>lo[i] else 0,
            engulf=bool(P['engulfS'][i] if d==-1 else P['engulfB'][i]),
            sl_atr=float(planned/at[i]) if at[i]>0 else np.nan,
            zone_width_atrh=float(((res_top-res_bot) if d==-1 else (sup_top-sup_bot))/atrh[i]),
            pivot_gap_atrh=float(abs(ph1[i]-ph2[i])/atrh[i] if d==-1 else abs(pl1[i]-pl2[i])/atrh[i]),
            touch_no=int((res_touches if d==-1 else sup_touches)+1),
        )
        if extra_filter and not extra_filter(feat,d,df.time.iloc[i]):
            if touch_res_now:res_touches+=1
            if touch_sup_now:sup_touches+=1
            continue
        cost=cost_fn(c[i]) if cost_fn else 0
        tp=c[i]+d*rr*planned
        outcome=None;exit_i=None;mfe=0.0
        for j in range(i+1,len(df)):
            fav=(hi[j]-c[i])/planned if d==1 else (c[i]-lo[j])/planned
            mfe=max(mfe,fav)
            hit_sl=lo[j]<=sl if d==1 else hi[j]>=sl
            hit_tp=hi[j]>=tp if d==1 else lo[j]<=tp
            if hit_sl:outcome=-(planned+cost)/planned;exit_i=j;break
            if hit_tp:outcome=(rr*planned-cost)/planned;exit_i=j;break
        if outcome is None:continue
        # post-SL behaviour (losses only)
        post_tp_first=None;post_mfe_24h=None;bars_to_tp_after_sl=None
        if outcome<0:
            limit=min(len(df),exit_i+1+96)  # 24h of 15m bars
            pm=0.0
            for j in range(exit_i+1,limit):
                fav=(hi[j]-c[i])/planned if d==1 else (c[i]-lo[j])/planned
                pm=max(pm,fav)
                if bars_to_tp_after_sl is None and fav>=rr:
                    bars_to_tp_after_sl=j-exit_i
            post_mfe_24h=pm
            # TP before another 1R beyond SL?
            beyond=sl-d*planned
            post_tp_first=False
            for j in range(exit_i+1,len(df)):
                hit_tp=hi[j]>=tp if d==1 else lo[j]<=tp
                hit_beyond=lo[j]<=beyond if d==1 else hi[j]>=beyond
                if hit_tp and not hit_beyond:post_tp_first=True;break
                if hit_beyond:break
        t=df.time.iloc[i]
        tr=dict(entry_time=str(t),direction='BUY' if d==1 else 'SELL',r=float(outcome),entry=float(c[i]),sl=float(sl),tp=float(tp),
                exit_time=str(df.time.iloc[exit_i]),bars_held=int(exit_i-i),mfe_r=float(mfe),
                post_tp_first=post_tp_first,post_mfe_24h=post_mfe_24h,bars_to_tp_after_sl=bars_to_tp_after_sl,**feat)
        trades.append(tr)
        busy=exit_i
        if d==-1:res_used=True
        else:sup_used=True
    return trades

def stats(tr):
    if not tr:return {'n':0,'win':0.0,'R':0.0,'pf':0.0,'dd':0.0}
    r=np.array([x['r'] for x in tr]);eq=np.cumsum(r);dd=eq-np.maximum.accumulate(eq);loss=r[r<0].sum()
    return {'n':int(len(r)),'win':round(float((r>0).mean()*100),1),'R':round(float(r.sum()),2),
            'pf':round(float(r[r>0].sum()/abs(loss)),2) if loss else None,'dd':round(float(dd.min()),2)}

def enrich(trades):
    for x in trades:
        t=pd.Timestamp(x['entry_time'])
        riy=t.tz_convert('Asia/Riyadh'); et=t.tz_convert('America/New_York')
        x['riyadh_hour']=riy.hour+x['riyadh_min']/60 if 'riyadh_min' in x else riy.hour+riy.minute/60
        h=x['riyadh_hour']
        x['session']=('05-11 Asia/morning' if 5<=h<11 else '11-16 London' if 11<=h<16 else '16-21 NY overlap' if 16<=h<21 else '21-05 night')
        x['weekday']=riy.day_name()
        et_min=et.hour*60+et.minute
        x['news_window']=bool(abs(et_min-(8*60+30))<=30 or abs(et_min-10*60)<=30 or abs(et_min-14*60)<=30)
        x['win']=x['r']>0
    return trades

def bucket(trades, key, bins, labels):
    out=[]
    for (lo_,hi_),lab in zip(bins,labels):
        sel=[x for x in trades if lo_<=x[key]<hi_]
        if sel:out.append((lab,stats(sel)))
    return out

def analyse(name,trades):
    trades=enrich(trades)
    wins=[x for x in trades if x['win']];losses=[x for x in trades if not x['win']]
    print(f"\n===== {name} =====")
    print('ALL',stats(trades),'BUY',stats([x for x in trades if x['direction']=='BUY']),'SELL',stats([x for x in trades if x['direction']=='SELL']))
    print(f"range {trades[0]['entry_time']} .. {trades[-1]['entry_time']}" if trades else 'no trades')
    feats=['adx','di_diff','ema_gap_pct','trend_age_h','ext_atr1','candle_atr','body_ratio','sl_atr','zone_width_atrh','pivot_gap_atrh','touch_no','bars_held','mfe_r']
    print(f"{'feature':16s} {'win_med':>9s} {'loss_med':>9s} {'win_mean':>9s} {'loss_mean':>9s}")
    for f in feats:
        w=np.array([x[f] for x in wins],float);l=np.array([x[f] for x in losses],float)
        print(f"{f:16s} {np.median(w):9.2f} {np.median(l):9.2f} {np.mean(w):9.2f} {np.mean(l):9.2f}")
    print('engulf share win',round(np.mean([x['engulf'] for x in wins]),3) if wins else None,'loss',round(np.mean([x['engulf'] for x in losses]),3) if losses else None)
    print('news_window share win',round(np.mean([x['news_window'] for x in wins]),3) if wins else None,'loss',round(np.mean([x['news_window'] for x in losses]),3) if losses else None,
          'news trades',stats([x for x in trades if x['news_window']]),'non-news',stats([x for x in trades if not x['news_window']]))
    for sess in ['05-11 Asia/morning','11-16 London','16-21 NY overlap','21-05 night']:
        sel=[x for x in trades if x['session']==sess]
        if sel:print('session',sess,stats(sel))
    for wd in ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']:
        sel=[x for x in trades if x['weekday']==wd]
        if sel:print('weekday',wd,stats(sel))
    print('ADX buckets',bucket(trades,'adx',[(0,30),(30,35),(35,40),(40,50),(50,999)],['<30','30-35','35-40','40-50','50+']))
    print('touch_no',bucket(trades,'touch_no',[(1,2),(2,3),(3,4),(4,999)],['1st','2nd','3rd','4th+']))
    print('candle_atr',bucket(trades,'candle_atr',[(0,0.8),(0.8,1.2),(1.2,1.8),(1.8,999)],['<0.8','0.8-1.2','1.2-1.8','1.8+']))
    print('sl_atr',bucket(trades,'sl_atr',[(0,0.5),(0.5,1),(1,1.5),(1.5,2.5),(2.5,999)],['<0.5','0.5-1','1-1.5','1.5-2.5','2.5+']))
    print('ext_atr1',bucket(trades,'ext_atr1',[(0,1),(1,2),(2,3),(3,999)],['<1','1-2','2-3','3+']))
    print('trend_age_h',bucket(trades,'trend_age_h',[(0,24),(24,72),(72,168),(168,9999)],['<1d','1-3d','3-7d','7d+']))
    print('ema_gap_pct',bucket(trades,'ema_gap_pct',[(0,0.2),(0.2,0.5),(0.5,1),(1,999)],['<0.2','0.2-0.5','0.5-1','1+']))
    print('di_diff',bucket(trades,'di_diff',[(-999,0),(0,10),(10,20),(20,999)],['<0','0-10','10-20','20+']))
    # loss post behaviour
    if losses:
        print('LOSS post-SL: TP reached within 24h after SL:',sum(1 for x in losses if x['bars_to_tp_after_sl'] is not None),'/',len(losses))
        print('LOSS post-SL: TP before another 1R beyond SL:',sum(1 for x in losses if x['post_tp_first']),'/',len(losses))
        print('LOSS MFE_R median',round(float(np.median([x['mfe_r'] for x in losses])),2),
              'share MFE>=1R',round(float(np.mean([x['mfe_r']>=1 for x in losses])),3),
              'share MFE<0.3R (straight to SL)',round(float(np.mean([x['mfe_r']<0.3 for x in losses])),3))
        print('LOSS bars_held median',float(np.median([x['bars_held'] for x in losses])),'WIN bars_held median',float(np.median([x['bars_held'] for x in wins])) if wins else None)
        print('LOSS post_mfe_24h median R',round(float(np.median([x['post_mfe_24h'] for x in losses])),2))
    # streaks
    seq=[x['win'] for x in trades]
    streaks=[];cur=0
    for w in seq:
        if not w:cur+=1
        else:
            if cur:streaks.append(cur)
            cur=0
    if cur:streaks.append(cur)
    print('loss streaks:',sorted(streaks,reverse=True)[:10],'max',max(streaks) if streaks else 0)
    after_loss=[trades[i] for i in range(1,len(trades)) if not trades[i-1]['win']]
    after_win=[trades[i] for i in range(1,len(trades)) if trades[i-1]['win']]
    print('trade after a loss:',stats(after_loss),'after a win:',stats(after_win))
    # same-day clustering
    from collections import Counter
    days=Counter(pd.Timestamp(x['entry_time']).tz_convert('Asia/Riyadh').date() for x in losses)
    print('loss days with 2+ losses:',sum(1 for v in days.values() if v>=2),'of',len(days),'loss days; max losses/day',max(days.values()) if days else 0)
    return trades

if __name__=='__main__':
    out={}
    # BTC 15m
    btc_base=fetch_binance('BTCUSDT')
    P=prepare(btc_base,15,15,3)
    tr=run(P,rr=4.0,adx_min=30,cost_fn=lambda c:c*0.0005)
    out['BTC']=analyse('BTC 15m BUY+SELL ADX>=30 RR4 zone15 pivot3/3 (2y)',tr)
    # Gold PAXG weekend-excluded, SELL-only
    paxg_base=gold_open_filter(fetch_binance('PAXGUSDT'))
    P=prepare(paxg_base,15,15,1)
    tr=run(P,rr=2.0,adx_min=35,sell_only=True,cost_fn=lambda c:0.40)
    out['GOLD']=analyse('GOLD PAXG weekend-excl 15m SELL-only ADX>=35 RR2 zone15 pivot3/1 (2y)',tr)
    # Nasdaq QQQ 15m 60d
    qqq=fetch_yahoo('QQQ','15m','60d')
    print('QQQ 15m candles',len(qqq),qqq.time.iloc[0],qqq.time.iloc[-1])
    P=prepare(qqq,15,15,3)
    tr=run(P,rr=3.0,adx_min=30,cost_fn=lambda c:c*0.0002)
    out['NASDAQ15']=analyse('NASDAQ QQQ 15m BUY+SELL ADX>=30 RR3 zone15 pivot3/3 (60d)',tr)
    # Nasdaq QQQ 1h 2y supplementary (entry 1h, zone 1h)
    qqq1=fetch_yahoo('QQQ','60m','2y')
    print('QQQ 1h candles',len(qqq1),qqq1.time.iloc[0],qqq1.time.iloc[-1])
    P=prepare(qqq1,60,60,3)
    tr=run(P,rr=3.0,adx_min=30,cost_fn=lambda c:c*0.0002)
    out['NASDAQ1H']=analyse('NASDAQ QQQ 1h BUY+SELL ADX>=30 RR3 zone1h pivot3/3 (2y, supplementary)',tr)
    # GC=F gold cross-check small
    try:
        gc=fetch_yahoo('GC=F','15m','60d')
        print('GC 15m candles',len(gc),gc.time.iloc[0],gc.time.iloc[-1])
        P=prepare(gc,15,15,1)
        tr=run(P,rr=2.0,adx_min=35,sell_only=True,cost_fn=lambda c:0.40)
        out['GC']=analyse('GOLD GC=F 15m SELL-only ADX>=35 RR2 (60d, small)',tr)
    except Exception as e:
        print('GC failed',e)
    Path('/tmp/p03_loss_trades.json').write_text(json.dumps(out,indent=1,default=str))
    print('SAVED /tmp/p03_loss_trades.json')
