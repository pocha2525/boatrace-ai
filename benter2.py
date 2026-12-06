"""ベンター方式の2連単版（記録だけ・通知なし）。2026-12-04 ユーザー指示「2連単も記録」。

- AI の2連単確率：3連単の確率を1・2着ごとに足し合わせる
- 混ぜ方 a, b：まだ2連単の記録が無いので、3連単版がその日に決めた値をそのまま使う
- 選び方・賭け金：3連単版と同じ（期待値1以上・1/4ケリー・資金10万円・上限5点）。倍率は掛けない
- 記録：logs/benter2_YYYYMMDD.csv、成績：logs/benter2_daily.csv
- 2連単の払戻は results_*.csv の ex_payouts（公式の結果ページから）
"""
import csv
import glob
import json
import os

import benter

COLS = benter.COLS


def exacta_probs(tri_probs):
    out = {}
    for c, p in (tri_probs or {}).items():
        try:
            a, b, _ = c.split('-')
            out[f'{a}-{b}'] = out.get(f'{a}-{b}', 0.0) + float(p)
        except (ValueError, TypeError):
            continue
    return out


def _path(logs, hd):
    return os.path.join(logs, f'benter2_{hd}.csv')


def run(logs, hd, jcd, rno, name, dl, decided, tri_probs, om2):
    if not benter.enabled():
        return
    try:
        path = _path(logs, hd)
        if os.path.exists(path):
            with open(path, encoding='utf-8', newline='') as f:
                if any(int(r['jcd']) == int(jcd) and int(r['rno']) == int(rno) for r in csv.DictReader(f)):
                    return
        probs = exacta_probs(tri_probs)
        if not probs or not om2 or len(om2) < 30:
            return
        a, b = benter.params(logs, hd)
        st = dict(benter.settings(), mult=1)
        picks = benter.choose(probs, om2, a, b, st)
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
        print('ベンター2連単の記録でエラー', type(e).__name__, e)


def _results(logs, hd):
    """{(jcd, rno): {組番: 払戻}}。ex_payouts が無い行（列を足す前の記録）は入れない"""
    p = os.path.join(logs, f'results_{hd}.csv')
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            try:
                pays = json.loads(r.get('ex_payouts') or '')
            except ValueError:
                continue
            if isinstance(pays, dict) and pays:
                out[(int(float(r['jcd'])), int(float(r['rno'])))] = {k: float(v) for k, v in pays.items()}
    return out


def update_daily(logs):
    try:
        rows = []
        for p in sorted(glob.glob(os.path.join(logs, 'benter2_2*.csv'))):
            hd = os.path.basename(p)[8:16]
            res = _results(logs, hd)
            stop = benter.cancelled(logs, hd)
            d = dict(日付=f'{hd[:4]}/{hd[4:6]}/{hd[6:]}', 判定レース=0, 買ったレース=0, 点数=0,
                     結果待ち=0, 投資=0, 払戻=0, 的中レース=0, 返還=0)
            by = {}
            with open(p, encoding='utf-8', newline='') as f:
                for r in csv.DictReader(f):
                    by.setdefault((int(r['jcd']), int(r['rno'])), []).append(r)
            for k, bs in by.items():
                d['判定レース'] += 1
                bs = [x for x in bs if x.get('pick') and int(float(x.get('amount') or 0)) > 0]
                if not bs:
                    continue
                if k in stop:
                    d['返還'] += 1   # レース中止：全額返還
                    continue
                d['買ったレース'] += 1
                d['点数'] += len(bs)
                if k not in res:
                    d['結果待ち'] += 1
                    continue
                inv = sum(int(float(x['amount'])) for x in bs)
                ret = sum(int(float(x['amount'])) / 100 * res[k].get(x['pick'], 0) for x in bs)
                d['投資'] += inv
                d['払戻'] += ret
                d['的中レース'] += int(ret > 0)
            d['払戻'] = round(d['払戻'])
            d['回収率%'] = round(d['払戻'] / d['投資'] * 100, 1) if d['投資'] else ''
            rows.append(d)
        if not rows:
            return
        ci = cr = 0
        for d in rows:
            ci += d['投資']
            cr += d['払戻']
            d['累計収支'] = round(cr - ci)
            d['累計回収率%'] = round(cr / ci * 100, 1) if ci else ''
        cols = ['日付', '判定レース', '買ったレース', '点数', '結果待ち', '投資', '払戻', '回収率%',
                '的中レース', '累計収支', '累計回収率%', '返還']
        with open(os.path.join(logs, 'benter2_daily.csv'), 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for d in rows:
                w.writerow({c: d.get(c, '') for c in cols})
    except Exception as e:
        print('ベンター2連単の集計でエラー', type(e).__name__, e)
