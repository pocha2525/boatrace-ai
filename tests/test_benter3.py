import csv
import datetime as dt
import json
import os

import benter3


def _tri():
    t = {f'{a}-{b}-{c}': 0.001 for a in '123456' for b in '123456' for c in '123456' if len({a, b, c}) == 3}
    t['1-2-3'] = 0.5
    return t


def test_factor_lowers_ev():
    probs = _tri()
    odds = {c: 100.0 for c in probs}
    odds['1-2-3'] = 2.5
    plain = benter3.choose(probs, odds, 1.0, 0.0, {})
    cut = benter3.choose(probs, odds, 1.0, 0.0, {'0-10': 0.3})
    assert any(x['pick'] == '1-2-3' for x in plain)
    assert not any(x['pick'] == '1-2-3' for x in cut)   # 2.5×0.3=0.75倍では買わない


def test_estimate_and_run_and_daily(tmp_path, monkeypatch):
    monkeypatch.setenv('BENTER_ENABLED', '1')
    monkeypatch.setenv('BENTER3_ENABLED', '1')
    monkeypatch.setenv('BENTER_MULT', '3')
    logs = str(tmp_path)
    probs = _tri()
    odds = {c: 200.0 for c in probs}
    odds['1-2-3'] = 5.0
    with open(os.path.join(logs, 'market_20261204.jsonl'), 'w', encoding='utf-8') as f:
        for r in range(1, 31):
            f.write(json.dumps(dict(jcd=1, rno=r, asof_verified=True, complete_market=True,
                                    probabilities=probs, odds=odds)) + '\n')
    with open(os.path.join(logs, 'results_20261204.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['jcd', 'rno', 'tri', 'tri_pay'])
        w.writeheader()
        for r in range(1, 31):
            w.writerow(dict(jcd=1, rno=r, tri='1-2-3', tri_pay=400))   # 判定時5.0倍→確定4.0倍
    fac, n = benter3.estimate(logs, '20261205')
    assert n == 30 and abs(fac['0-10'] - 0.8) < 1e-9 and abs(fac['100-1000000000'] - 0.8) < 1e-9
    hd = '20261205'
    dl = dt.datetime(2026, 12, 5, 15, 0)
    benter3.run(logs, hd, 1, 5, '桐生', dl, dl, probs, odds)
    benter3.run(logs, hd, 1, 5, '桐生', dl, dl, probs, odds)
    rows = list(csv.DictReader(open(os.path.join(logs, f'benter3_{hd}.csv'), encoding='utf-8')))
    assert rows and {r['rno'] for r in rows} == {'5'}
    x = [r for r in rows if r['pick'] == '1-2-3'][0]
    assert abs(float(x['odds_adj']) - 4.0) < 1e-6 and int(x['amount']) <= 5000   # 3倍は掛けない
    with open(os.path.join(logs, f'results_{hd}.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['jcd', 'rno', 'tri', 'tri_pay'])
        w.writeheader()
        w.writerow(dict(jcd=1, rno=5, tri='1-2-3', tri_pay=400))
    benter3.update_daily(logs)
    d = list(csv.DictReader(open(os.path.join(logs, 'benter3_daily.csv'), encoding='utf-8')))
    assert d[0]['日付'] == '2026/12/05' and d[0]['的中レース'] == '1' and float(d[0]['均等回収率%']) > 0


def test_ev_levels(tmp_path, monkeypatch):
    monkeypatch.setenv('BENTER_ENABLED', '1')
    monkeypatch.setenv('BENTER3_ENABLED', '1')
    logs = str(tmp_path)
    probs = _tri()
    odds = {c: 100.0 for c in probs}
    for i, c in enumerate(sorted(probs)):
        odds[c] = 30.0 + i * 3       # いろいろな期待値の目ができるように
    odds['1-2-3'] = 2.6
    dl = dt.datetime(2026, 12, 5, 15, 0)
    benter3.run_levels(logs, '20261205', 1, 5, '桐生', dl, dl, probs, odds)
    r12 = list(csv.DictReader(open(os.path.join(logs, 'benter_ev12_20261205.csv'), encoding='utf-8')))
    r15 = list(csv.DictReader(open(os.path.join(logs, 'benter_ev15_20261205.csv'), encoding='utf-8')))
    p12 = {r['pick'] for r in r12 if r['pick']}
    p15 = {r['pick'] for r in r15 if r['pick']}
    assert all(float(r['ev']) >= 1.2 for r in r12 if r['pick'])
    assert all(float(r['ev']) >= 1.5 for r in r15 if r['pick'])
    assert p12 and all(float(r['amount']) >= 0 for r in r12 if r['pick'])
    with open(os.path.join(logs, 'results_20261205.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['jcd', 'rno', 'tri', 'tri_pay'])
        w.writeheader()
        w.writerow(dict(jcd=1, rno=5, tri=sorted(p12)[0], tri_pay=5000))
    benter3.update_daily(logs)
    d = list(csv.DictReader(open(os.path.join(logs, 'benter_ev12_daily.csv'), encoding='utf-8')))
    assert float(d[0]['均等払戻']) == 5000
    assert os.path.exists(os.path.join(logs, 'benter_ev15_daily.csv'))
