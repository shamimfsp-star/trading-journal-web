#!/usr/bin/env python3
"""
Liquidity Sweep + BOS + Retest + FVG/OrderBlock combined model backtest.
Shamim's model (25 Dec 2026): sweep alone doesn't work; add (1) liquidity sweep,
(2) break of structure, (3) retest, (4) FVG or order-block retest at the retest, then entry.

Ablation stages (same data/rules, only the entry trigger changes):
  A = sweep only            : confirmation candle after sweep -> entry
  B = sweep + BOS           : entry at BOS candle close (next open)
  C = sweep + BOS + retest  : retest of broken swing level + confirmation -> entry
  D = full model            : retest must overlap an FVG or order block from the BOS leg
  E = IFVG, entry on break  : sweep -> inverse FVG + structure break -> entry
  F = IFVG, entry at retest : same, but entry at IFVG retest confirmation

Data: Binance spot 5m (data.binance.vision), PAXGUSDT (Gold proxy) + BTCUSDT,
24 Dec 2024 - 24 Dec 2026. 15m bars resampled from 5m. No lookahead:
levels/pivots only used after they are confirmed; entry at next bar open;
SL checked before TP inside a bar (adverse first).
Costs deducted in R: Gold $0.40/oz round trip, BTC 0.10% round trip.
"""
import requests, pandas as pd, numpy as np, io, zipfile, json
from pathlib import Path

CACHE = Path('/tmp/liqbos'); CACHE.mkdir(exist_ok=True)
END = pd.Timestamp('2026-12-24 21:00', tz='UTC')
START = pd.Timestamp('2024-12-24', tz='UTC')
SPLIT = pd.Timestamp('2025-12-24', tz='UTC')   # year1 / year2 midpoint


def fetch(sym):
    f = CACHE / f'{sym}-5m.pkl'
    if f.exists():
        return pd.read_pickle(f)
    months = []
    y, m = 2024, 12
    while (y, m) <= (2026, 11):
        months.append(f"{y}-{m:02d}"); m += 1
        if m > 12: m = 1; y += 1
    urls = [f"https://data.binance.vision/data/spot/monthly/klines/{sym}/5m/{sym}-5m-{mo}.zip" for mo in months]
    urls += [f"https://data.binance.vision/data/spot/daily/klines/{sym}/5m/{sym}-5m-2026-12-{d:02d}.zip" for d in range(1, 25)]
    frames = []; s = requests.Session()
    for u in urls:
        r = s.get(u, timeout=120)
        if r.status_code != 200:
            print('skip', u, r.status_code); continue
        z = zipfile.ZipFile(io.BytesIO(r.content))
        raw = pd.read_csv(z.open(z.namelist()[0]), header=None)
        if str(raw.iloc[0, 0]).lower().startswith('open'):
            raw = raw.iloc[1:].reset_index(drop=True)
        frames.append(raw.iloc[:, :6])
    df = pd.concat(frames, ignore_index=True)
    df.columns = ['time', 'open', 'high', 'low', 'close', 'vol']
    for c in df.columns:
        df[c] = pd.to_numeric(df[c], errors='coerce')
    df = df.dropna()
    df['time'] = np.where(df.time > 1e14, df.time / 1000, df.time)
    df['time'] = pd.to_datetime(df.time, unit='ms', utc=True)
    df = df[(df.time >= START) & (df.time < END)].drop_duplicates('time').sort_values('time').reset_index(drop=True)
    df.to_pickle(f)
    print(sym, len(df), df.time.iloc[0], df.time.iloc[-1])
    return df


def atr(df, n=14):
    tr = pd.concat([df.high - df.low, (df.high - df.close.shift()).abs(),
                    (df.low - df.close.shift()).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def resample(df, mins):
    if mins == 5:
        return df.copy()
    return (df.set_index('time').resample(f'{mins}min', label='left', closed='left')
              .agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'vol': 'sum'})
              .dropna().reset_index())


def prepare(base5, tf):
    """Entry-TF bars + ATR + confirmation flags + active sweep levels (PD and 1h swing)."""
    df = resample(base5, tf).reset_index(drop=True)
    df['atr'] = atr(df)
    n = len(df)
    o, hi, lo, c = df.open.values, df.high.values, df.low.values, df.close.values
    times = df.time.values

    # confirmation candles: engulfing or rejection wick >= 0.4 of range
    rng = hi - lo
    up_w = hi - np.maximum(o, c); dn_w = np.minimum(o, c) - lo
    confB = np.zeros(n, bool); confS = np.zeros(n, bool)
    with np.errstate(invalid='ignore', divide='ignore'):
        confB[1:] = (c[1:] > o[1:]) & (((rng[1:] > 0) & (dn_w[1:] / rng[1:] >= 0.4)) |
                                       ((c[:-1] < o[:-1]) & (c[1:] > o[:-1]) & (o[1:] < c[:-1])))
        confS[1:] = (c[1:] < o[1:]) & (((rng[1:] > 0) & (up_w[1:] / rng[1:] >= 0.4)) |
                                       ((c[:-1] > o[:-1]) & (c[1:] < o[:-1]) & (o[1:] > c[:-1])))

    # --- PD levels: previous UTC day high/low, active all day ---
    day = df.time.dt.floor('D')
    daily = base5.groupby(base5.time.dt.floor('D')).agg(dh=('high', 'max'), dl=('low', 'min'))
    pdh = day.map(daily.dh.shift(1)).values
    pdl = day.map(daily.dl.shift(1)).values
    day_id = pd.factorize(day)[0]

    # --- 1h pivot swing levels (3/3), available only after right bars close ---
    h = resample(base5, 60)
    hv, lv, ht = h.high.values, h.low.values, h.time.values
    events = []  # (avail_time, 'H'/'L', value, pivot_id)
    pid = 0
    for i in range(3, len(h) - 3):
        avail = ht[i + 3] + np.timedelta64(60, 'm')
        if hv[i] > hv[i - 3:i].max() and hv[i] > hv[i + 1:i + 4].max():
            events.append((avail, 'H', hv[i], pid)); pid += 1
        if lv[i] < lv[i - 3:i].min() and lv[i] < lv[i + 1:i + 4].min():
            events.append((avail, 'L', lv[i], pid)); pid += 1
    events.sort(key=lambda x: x[0])
    swh = np.full(n, np.nan); swl = np.full(n, np.nan)
    swh_id = np.full(n, -1); swl_id = np.full(n, -1)
    cur_h = cur_l = np.nan; cur_hid = cur_lid = -1; ei = 0
    for i, t in enumerate(times):
        while ei < len(events) and events[ei][0] <= t:
            _, typ, val, p = events[ei]
            if typ == 'H': cur_h, cur_hid = val, p
            else: cur_l, cur_lid = val, p
            ei += 1
        swh[i], swh_id[i] = cur_h, cur_hid
        swl[i], swl_id[i] = cur_l, cur_lid

    # --- last confirmed entry-TF pivot (2/2) high/low, for minor-swing BOS variant ---
    piv_hi = np.full(n, np.nan); piv_lo = np.full(n, np.nan)
    cur_ph = cur_pl = np.nan
    for i in range(n):
        k = i - 2  # pivot at k becomes confirmed at bar i
        if k >= 2:
            if hi[k] > hi[k-2:k].max() and hi[k] > hi[k+1:k+3].max():
                cur_ph = hi[k]
            if lo[k] < lo[k-2:k].min() and lo[k] < lo[k+1:k+3].min():
                cur_pl = lo[k]
        piv_hi[i], piv_lo[i] = cur_ph, cur_pl

    return dict(df=df, confB=confB, confS=confS, pdh=pdh, pdl=pdl, day_id=day_id,
                swh=swh, swl=swl, swh_id=swh_id, swl_id=swl_id, tf=tf,
                piv_hi=piv_hi, piv_lo=piv_lo)


def exit_walk(df, i, side, entry, sl, dist, rr, max_hold):
    """From entry bar i; adverse (SL) first inside a bar. Returns (gross R, exit idx)."""
    hi, lo = df.high.values, df.low.values
    tp = entry + side * rr * dist
    end = min(len(df), i + max_hold)
    for j in range(i, end):
        if side == 1:
            if lo[j] <= sl: return -1.0, j
            if hi[j] >= tp: return rr, j
        else:
            if hi[j] >= sl: return -1.0, j
            if lo[j] <= tp: return rr, j
    last = df.close.values[end - 1]
    return side * (last - entry) / dist, end - 1


def run(P, sym, stage, level_type, rr, session=True, weekday_only=False, bos_type='extreme4h'):
    """stage in 'A','B','C','D'. level_type in 'PD','SWING'."""
    df = P['df']; tf = P['tf']; gold = sym == 'PAXGUSDT'
    o, hi, lo, c, at = df.open.values, df.high.values, df.low.values, df.close.values, df.atr.values
    times = df.time
    hours = times.dt.hour.values
    wd = times.dt.weekday.values
    riyadh_date = (times + pd.Timedelta(hours=3)).dt.date.values

    bars_per_hour = 60 // tf
    lookback = 4 * bars_per_hour          # BOS swing = extreme of prior 4h
    bos_window = 6 * bars_per_hour        # BOS within 6h of sweep
    retest_window = 12 * bars_per_hour    # retest within 12h of BOS
    conf_window = max(2, bars_per_hour)   # confirmation within 1h of sweep/touch
    max_hold = 72 * bars_per_hour         # 3 days

    if level_type == 'PD':
        lvl_hi, lvl_lo = P['pdh'], P['pdl']
        lvl_hi_id = lvl_lo_id = P['day_id']
    else:
        lvl_hi, lvl_lo = P['swh'], P['swl']
        lvl_hi_id, lvl_lo_id = P['swh_id'], P['swl_id']

    used = set()          # (side, level_id) consumed
    pending = {1: None, -1: None}   # one pending setup per direction
    busy_until = -1
    perday = {}
    trades = []

    def try_entry(i, side, sl_price):
        """Confirmation closed at bar i; enter next open. Returns True if trade taken."""
        nonlocal busy_until
        if i + 1 >= len(df) or i <= busy_until:
            return False
        e = i + 1
        if session and not (2 <= hours[e] < 22):      # 05:00-01:00 Riyadh
            return False
        if weekday_only and wd[e] >= 5:
            return False
        if perday.get(riyadh_date[e], 0) >= 2:
            return False
        entry = o[e]
        dist = abs(entry - sl_price)
        if np.isnan(at[i]) or dist < 0.25 * at[i] or dist > 2.5 * at[i]:
            return False
        cost_r = (0.40 / dist) if gold else (0.0010 * entry / dist)
        R, xj = exit_walk(df, e, side, entry, sl_price, dist, rr, max_hold)
        trades.append(dict(time=times.iloc[e], side=side, R=R - cost_r, gross=R,
                           cost=cost_r, dist=dist, entry=entry))
        perday[riyadh_date[e]] = perday.get(riyadh_date[e], 0) + 1
        busy_until = xj
        return True

    for i in range(lookback + 50, len(df) - 1):
        if np.isnan(at[i]):
            continue
        # ---------- advance pending setups ----------
        for side in (1, -1):
            st = pending[side]
            if st is None:
                continue
            conf = P['confB'][i] if side == 1 else P['confS'][i]
            buf = 0.1 * at[i]
            dead = False; entered = False

            if st['phase'] == 'sweep':
                # update sweep extreme while price still rejects the level
                if side == 1:
                    if lo[i] < st['extreme'] and c[i] > st['level']:
                        st['extreme'] = lo[i]
                    if c[i] < st['extreme'] - buf:
                        dead = True
                else:
                    if hi[i] > st['extreme'] and c[i] < st['level']:
                        st['extreme'] = hi[i]
                    if c[i] > st['extreme'] + buf:
                        dead = True
                if not dead and stage in ('E', 'F'):
                    # IFVG model: close through opposing FVG (inversion) + structure/trendline break
                    zb, zt = st['ifvg']
                    if side == 1:
                        if c[i] > zt: st['inverted'] = True
                        if c[i] > st['bos_level']: st['broke'] = True
                    else:
                        if c[i] < zb: st['inverted'] = True
                        if c[i] < st['bos_level']: st['broke'] = True
                    if st['inverted'] and st['broke'] and i > st['sweep_i']:
                        if stage == 'E':   # entry on break
                            sl = st['extreme'] - buf if side == 1 else st['extreme'] + buf
                            entered = try_entry(i, side, sl)
                            dead = True
                        else:              # F: entry at IFVG retest
                            st.update(phase='retest', bos_i=i, zones=[st['ifvg']],
                                      touch_i=None, touch_extreme=None, touch_zone=None)
                    elif i - st['sweep_i'] > bos_window:
                        dead = True
                elif not dead and stage == 'A':
                    if conf and i - st['sweep_i'] <= conf_window:
                        sl = st['extreme'] - buf if side == 1 else st['extreme'] + buf
                        entered = try_entry(i, side, sl)
                        dead = True   # one attempt per sweep
                    elif i - st['sweep_i'] > conf_window:
                        dead = True
                elif not dead:
                    # BOS check
                    bos = (c[i] > st['bos_level']) if side == 1 else (c[i] < st['bos_level'])
                    if bos and i > st['sweep_i']:
                        if stage == 'B':
                            sl = st['extreme'] - buf if side == 1 else st['extreme'] + buf
                            entered = try_entry(i, side, sl)
                            dead = True
                        else:
                            # build FVG / order-block zones from the displacement leg
                            zones = []
                            s0 = st['sweep_i']
                            for k in range(s0 + 2, i + 1):
                                if side == 1 and lo[k] > hi[k - 2]:
                                    zones.append((hi[k - 2], lo[k]))          # bullish FVG
                                if side == -1 and hi[k] < lo[k - 2]:
                                    zones.append((hi[k], lo[k - 2]))          # bearish FVG
                            for k in range(i - 1, s0 - 1, -1):                # last opposite candle = OB
                                if (side == 1 and c[k] < o[k]) or (side == -1 and c[k] > o[k]):
                                    zones.append((lo[k], hi[k])); break
                            st.update(phase='retest', bos_i=i, zones=zones,
                                      touch_i=None, touch_extreme=None, touch_zone=None)
                    elif i - st['sweep_i'] > bos_window:
                        dead = True

            elif st['phase'] == 'retest':
                if (side == 1 and c[i] < st['extreme'] - buf) or (side == -1 and c[i] > st['extreme'] + buf):
                    dead = True
                elif i - st['bos_i'] > retest_window:
                    dead = True
                else:
                    if st['touch_i'] is None:
                        if stage == 'C':
                            zone = (st['bos_level'] - 0.25 * at[i], st['bos_level'] + 0.25 * at[i])
                            touched = lo[i] <= zone[1] and lo[i] >= st['bos_level'] - 1.0 * at[i] if side == 1 \
                                else hi[i] >= zone[0] and hi[i] <= st['bos_level'] + 1.0 * at[i]
                            if touched:
                                st.update(touch_i=i, touch_zone=zone,
                                          touch_extreme=lo[i] if side == 1 else hi[i])
                        else:  # D: must overlap an FVG/OB zone
                            for zb, zt in st['zones']:
                                if lo[i] <= zt and hi[i] >= zb and \
                                   (lo[i] >= zb - 0.5 * at[i] if side == 1 else hi[i] <= zt + 0.5 * at[i]):
                                    st.update(touch_i=i, touch_zone=(zb, zt),
                                              touch_extreme=lo[i] if side == 1 else hi[i])
                                    break
                    if st['touch_i'] is not None and not dead:
                        if side == 1:
                            st['touch_extreme'] = min(st['touch_extreme'], lo[i])
                        else:
                            st['touch_extreme'] = max(st['touch_extreme'], hi[i])
                        zb, zt = st['touch_zone']
                        close_ok = c[i] > (st['bos_level'] if stage == 'C' else zt) if side == 1 \
                            else c[i] < (st['bos_level'] if stage == 'C' else zb)
                        if conf and close_ok and i - st['touch_i'] <= conf_window:
                            sl = st['touch_extreme'] - buf if side == 1 else st['touch_extreme'] + buf
                            entered = try_entry(i, side, sl)
                            dead = True
                        elif i - st['touch_i'] > conf_window:
                            dead = True
                        elif (side == 1 and c[i] < zb - 0.5 * at[i]) or (side == -1 and c[i] > zt + 0.5 * at[i]):
                            dead = True
            if dead or entered:
                pending[side] = None

        # ---------- detect new sweeps ----------
        if i <= busy_until:
            continue
        for side, lvl, lid in ((1, lvl_lo[i], lvl_lo_id[i]), (-1, lvl_hi[i], lvl_hi_id[i])):
            if pending[side] is not None or np.isnan(lvl) or lid < 0:
                continue
            if (side, int(lid)) in used:
                continue
            swept = (lo[i] < lvl and c[i] > lvl) if side == 1 else (hi[i] > lvl and c[i] < lvl)
            if not swept:
                continue
            # swing invalidated if a prior close already broke it hard (checked via used/consumed only);
            # BOS level: prior-4h extreme (strict) or last confirmed minor pivot (ICT MSS style)
            if bos_type == 'pivot' or stage in ('E', 'F'):
                bos_level = P['piv_hi'][i] if side == 1 else P['piv_lo'][i]
                if np.isnan(bos_level):
                    continue
            else:
                bos_level = hi[i - lookback:i].max() if side == 1 else lo[i - lookback:i].min()
            if (side == 1 and bos_level <= lvl) or (side == -1 and bos_level >= lvl):
                continue
            ifvg = None
            if stage in ('E', 'F'):
                # most recent opposing FVG in prior 4h, not yet inverted
                for k in range(i - 1, max(i - lookback, 2) - 1, -1):
                    if side == 1 and hi[k] < lo[k - 2] and c[i] <= lo[k - 2]:
                        ifvg = (hi[k], lo[k - 2]); break
                    if side == -1 and lo[k] > hi[k - 2] and c[i] >= hi[k - 2]:
                        ifvg = (hi[k - 2], lo[k]); break
                if ifvg is None:
                    continue
            used.add((side, int(lid)))
            pending[side] = dict(phase='sweep', sweep_i=i, level=lvl,
                                 extreme=lo[i] if side == 1 else hi[i], bos_level=bos_level,
                                 ifvg=ifvg, inverted=False, broke=False)
            # stage A: sweep bar itself may be the confirmation candle
            if stage == 'A':
                conf = P['confB'][i] if side == 1 else P['confS'][i]
                if conf:
                    buf = 0.1 * at[i]
                    sl = pending[side]['extreme'] - buf if side == 1 else pending[side]['extreme'] + buf
                    try_entry(i, side, sl)
                    pending[side] = None
    return trades


def stats(trades, weeks):
    if not trades:
        return dict(n=0)
    r = np.array([t['R'] for t in trades])
    y1 = sum(t['R'] for t in trades if t['time'] < SPLIT)
    y2 = sum(t['R'] for t in trades if t['time'] >= SPLIT)
    cum = np.cumsum(r); dd = (cum - np.maximum.accumulate(cum)).min()
    streak = mx = 0
    for x in r:
        streak = streak + 1 if x < 0 else 0; mx = max(mx, streak)
    gp = r[r > 0].sum(); gl = -r[r < 0].sum()
    def side_stats(s):
        rs = np.array([t['R'] for t in trades if t['side'] == s])
        if len(rs) == 0: return (0, 0.0, None)
        g = rs[rs > 0].sum(); l = -rs[rs < 0].sum()
        return (len(rs), round(rs.sum(), 2), round(g / l, 2) if l > 0 else None)
    bn, bR, bpf = side_stats(1); sn, sR, spf = side_stats(-1)
    return dict(n=len(r), win=round(100 * (r > 0).mean(), 1), netR=round(r.sum(), 2),
                grossR=round(sum(t['gross'] for t in trades), 2),
                pf=round(gp / gl, 3) if gl > 0 else None, maxDD=round(float(dd), 2),
                loss_streak=mx, per_week=round(len(r) / weeks, 2),
                y1=round(y1, 2), y2=round(y2, 2),
                buy_n=bn, buy_R=bR, buy_pf=bpf, sell_n=sn, sell_R=sR, sell_pf=spf,
                avg_cost_r=round(float(np.mean([t['cost'] for t in trades])), 3),
                avg_dist=round(float(np.mean([t['dist'] for t in trades])), 2))


if __name__ == '__main__':
    weeks = (END - START).days / 7
    out = {}
    for sym in ['PAXGUSDT', 'BTCUSDT']:
        base = fetch(sym)
        for tf in [15, 5]:
            P = prepare(base, tf)
            for level_type in ['PD', 'SWING']:
                for stage in ['A', 'B', 'C', 'D']:
                    for rr in [2.0, 3.0]:
                        key = f"{sym} {tf}m {level_type} stage{stage} RR{rr} session"
                        tr = run(P, sym, stage, level_type, rr)
                        out[key] = stats(tr, weeks)
                        print(key, out[key], flush=True)
            # sensitivity: minor-pivot BOS (ICT MSS) for stages B/C/D
            for level_type in ['PD', 'SWING']:
                for stage in ['B', 'C', 'D']:
                    for rr in [2.0, 3.0]:
                        key = f"{sym} {tf}m {level_type} stage{stage} RR{rr} session pivotBOS"
                        out[key] = stats(run(P, sym, stage, level_type, rr, bos_type='pivot'), weeks)
                        print(key, out[key], flush=True)
            # Daylotrading IFVG variant: E = entry on break, F = entry at IFVG retest
            for level_type in ['PD', 'SWING']:
                for stage in ['E', 'F']:
                    for rr in [2.0, 3.0]:
                        key = f"{sym} {tf}m {level_type} stage{stage} RR{rr} session IFVG"
                        out[key] = stats(run(P, sym, stage, level_type, rr), weeks)
                        print(key, out[key], flush=True)
            # extra checks on the full model only
            for level_type in ['PD', 'SWING']:
                for rr in [2.0, 3.0]:
                    key = f"{sym} {tf}m {level_type} stageD RR{rr} all-hours"
                    out[key] = stats(run(P, sym, 'D', level_type, rr, session=False), weeks)
                    print(key, out[key], flush=True)
                    if sym == 'PAXGUSDT':
                        key = f"{sym} {tf}m {level_type} stageD RR{rr} weekday-only"
                        out[key] = stats(run(P, sym, 'D', level_type, rr, weekday_only=True), weeks)
                        print(key, out[key], flush=True)
    Path('/tmp/liqbos/results.json').write_text(json.dumps(out, indent=1, default=str))
    print('DONE', len(out), 'configs')
