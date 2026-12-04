"""ベンター方式・オッズ下落補正版（記録だけ・通知なし）。2026-12-04 ユーザー指示「おりこむ」。

わかったこと（11/29〜12/4 の記録、前日までの設定で翌日を試す方法）：
  判定は締切の約10分前。その時点で「得」に見えた目は、確定オッズが判定時の 0.66〜0.73 倍まで
  下がっていた。だから判定時オッズの期待値1以上は、実際には1を下回っていた（1/4ケリーで回収率83%）。
やり方：
  1. 前日までの記録で、的中した目の「確定オッズ ÷ 判定時オッズ」の中央値をオッズ帯ごとに出す
     （1日1回、logs/benter3_drift.json）。帯ごとに20件未満なら全帯の中央値を使う。
  2. 混ぜた確率は3連単ベンターと同じ（a, b も同じ値）。
  3. 期待値とケリーは「判定時オッズ × 帯の係数」で計算する。それ以外（1以上・最大5点・1/4ケリー・
     資金10万円・上限5%・100円単位）は3連単ベンターと同じ。倍率は掛けない。
記録：logs/benter3_YYYYMMDD.csv、成績：logs/benter3_daily.csv（ケリー金額と、1点100円の均等買いの両方）
"""
import csv
import glob
import json
import os
import statistics

import benter

COLS = benter.COLS[:9] + ['odds', 'odds_adj', 'factor'] + benter.COLS[10:]
BANDS = [(0, 10), (10, 20), (20, 50), (50, 100), (100, 10 ** 9)]
MIN_SAMPLES = 20


def band(o):
    for lo, hi in BANDS:
        if lo <= o < hi:
            return f'{lo}-{hi}'
    return f'{BANDS[-1][0]}-{BANDS[-1][1]}'


def estimate(logs, before):
    """前日までの、的中した目の 確定オッズ÷判定時オッズ（帯ごとの中央値）"""
    by, allv = {}, []
    for hd in benter.days(logs):
        if hd >= before:
            continue
        m, r = benter._markets(logs, hd), benter._results(logs, hd)
        for k, x in m.items():
            if k not in r:
                continue
            t, pay = r[k]
            o = x['odds'].get(t)
            if not benter._num(o) or float(o) <= 0 or pay <= 0:
                continue
            v = pay / 100 / float(o)
            by.setdefault(band(float(o)), []).append(v)
            allv.append(v)
    if not allv:
        return {}, 0
    base = statistics.median(allv)
    out = {}
    for lo, hi in BANDS:
        b = f'{lo}-{hi}'
        v = by.get(b, [])
        out[b] = round(statistics.median(v) if len(v) >= MIN_SAMPLES else base, 4)
    return out, len(allv)


def factors(logs, hd):
    path = os.path.join(logs, 'benter3_drift.json')
    try:
        with open(path, encoding='utf-8') as f:
            cur = json.load(f)
        if cur.get('for') == hd:
            return cur['factors']
    except (OSError, ValueError, KeyError):
        pass
    fac, n = estimate(logs, hd)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'for': hd, 'factors': fac, 'hits': n}, f, ensure_ascii=False)
    return fac


def choose(p_ai, odds, a, b, fac, st=None):
    st = dict(st or benter.settings(), mult=1)
    pb = benter.blend(p_ai, odds, a, b)
    pm = benter.market_probs(odds)
    cands = []
    for c, p in pb.items():
        o = float(odds[c])
        f = float(fac.get(band(o), 1.0)) if fac else 1.0
        oa = o * f
        ev = p * oa
        if ev < st['min_ev'] or oa <= 1:
            continue
        k = (p * oa - 1) / (oa - 1)
        if k <= 0:
            continue
        cands.append(dict(pick=c, odds=o, odds_adj=oa, factor=f, p_ai=float(p_ai.get(c, 0) or 0),
                          p_mkt=pm.get(c, 0), p_blend=p, ev=ev, kelly=k))
    cands.sort(key=lambda x: -x['ev'])
    cands = cands[:st['max_picks']]
    cap = st['bankroll'] * st['race_cap']
    raw = [st['bankroll'] * st['kelly'] * x['kelly'] for x in cands]
    tot = sum(raw)
    scale = min(1.0, cap / tot) if tot > 0 else 0
    out = []
    for x, r in zip(cands, raw):
        amt = int(r * scale // 100 * 100)
        out.append(dict(x, amount=amt))   # 100円未満も点として残す（均等買いの成績用）。金額0は買わない扱い
    return out


def _path(logs, hd, prefix='benter3'):
    return os.path.join(logs, f'{prefix}_{hd}.csv')

# 締切10分前の判定のまま、期待値の基準だけ上げた版（記録だけ・補正なし）。2026-12-05 ユーザー指示「記録を取る」
# 記録 logs/benter_ev12_YYYYMMDD.csv / benter_ev15_...、成績 logs/benter_ev12_daily.csv / benter_ev15_daily.csv
EV_LEVELS = {'benter_ev12': 1.2, 'benter_ev15': 1.5}


def enabled():
    return benter.enabled() and os.environ.get('BENTER3_ENABLED', '') == '1'


def run_levels(logs, hd, jcd, rno, name, dl, decided, probs, om):
    if not enabled():
        return
    for prefix, ev in EV_LEVELS.items():
        run(logs, hd, jcd, rno, name, dl, decided, probs, om, prefix=prefix, min_ev=ev)


def run(logs, hd, jcd, rno, name, dl, decided, probs, om, prefix='benter3', min_ev=None):
    if not enabled():
        return
    try:
        path = _path(logs, hd, prefix)
        if os.path.exists(path):
            with open(path, encoding='utf-8', newline='') as f:
                if any(int(r['jcd']) == int(jcd) and int(r['rno']) == int(rno) for r in csv.DictReader(f)):
                    return
        if not probs or not om:
            return
        a, b = benter.params(logs, hd)
        if min_ev is None:
            picks = choose(probs, om, a, b, factors(logs, hd))
        else:
            picks = choose(probs, om, a, b, {}, dict(benter.settings(), min_ev=min_ev))
        base = dict(hd=hd, jcd=jcd, venue=name, rno=rno, deadline=f'{dl:%H:%M}',
                    decided_at=f'{decided:%H:%M:%S}', a=a, b=b)
        rows = [dict(base, **{k: (round(v, 5) if isinstance(v, float) else v) for k, v in x.items()})
                for x in picks] or [dict(base, pick='', amount=0)]
        new = not os.path.exists(path)
        with open(path, 'a', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            if new:
                w.writeheader()
            for r in rows:
                w.writerow({c: r.get(c, '') for c in COLS})
    except Exception as e:
        print('ベンター補正版の記録でエラー', type(e).__name__, e)


def update_daily(logs, prefix='benter3'):
    if prefix == 'benter3':
        for pf in EV_LEVELS:
            update_daily(logs, pf)
    try:
        rows = []
        for p in sorted(glob.glob(os.path.join(logs, f'{prefix}_2*.csv'))):
            hd = os.path.basename(p)[len(prefix) + 1:len(prefix) + 9]
            res = benter._results(logs, hd)
            d = dict(日付=f'{hd[:4]}/{hd[4:6]}/{hd[6:]}', 判定レース=0, 買ったレース=0, 点数=0, 結果待ち=0,
                     投資=0, 払戻=0, 的中レース=0, 均等点数=0, 均等投資=0, 均等払戻=0)
            by = {}
            with open(p, encoding='utf-8', newline='') as f:
                for r in csv.DictReader(f):
                    by.setdefault((int(r['jcd']), int(r['rno'])), []).append(r)
            for k, bs in by.items():
                d['判定レース'] += 1
                bs = [b for b in bs if b.get('pick')]
                if not bs:
                    continue
                if k not in res:
                    d['結果待ち'] += 1
                    continue
                tri, pay = res[k]
                d['均等点数'] += len(bs)
                d['均等投資'] += 100 * len(bs)
                d['均等払戻'] += sum(pay for b in bs if b['pick'] == tri)
                kb = [b for b in bs if int(float(b.get('amount') or 0)) > 0]
                if not kb:
                    continue
                d['買ったレース'] += 1
                d['点数'] += len(kb)
                inv = sum(int(float(b['amount'])) for b in kb)
                ret = sum(int(float(b['amount'])) / 100 * pay for b in kb if b['pick'] == tri)
                d['投資'] += inv
                d['払戻'] += ret
                d['的中レース'] += int(ret > 0)
            d['払戻'] = round(d['払戻'])
            d['回収率%'] = round(d['払戻'] / d['投資'] * 100, 1) if d['投資'] else ''
            d['均等回収率%'] = round(d['均等払戻'] / d['均等投資'] * 100, 1) if d['均等投資'] else ''
            rows.append(d)
        if not rows:
            return
        ci = cr = ei = er = 0
        for d in rows:
            ci += d['投資']; cr += d['払戻']; ei += d['均等投資']; er += d['均等払戻']
            d['累計収支'] = round(cr - ci)
            d['累計回収率%'] = round(cr / ci * 100, 1) if ci else ''
            d['均等累計回収率%'] = round(er / ei * 100, 1) if ei else ''
        cols = ['日付', '判定レース', '買ったレース', '点数', '結果待ち', '投資', '払戻', '回収率%', '的中レース',
                '累計収支', '累計回収率%', '均等点数', '均等投資', '均等払戻', '均等回収率%', '均等累計回収率%']
        with open(os.path.join(logs, f'{prefix}_daily.csv'), 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for d in rows:
                w.writerow({c: d.get(c, '') for c in cols})
    except Exception as e:
        print('ベンター補正版の集計でエラー', type(e).__name__, e)
