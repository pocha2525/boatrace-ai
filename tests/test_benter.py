import csv
import datetime as dt
import json
import os

import benter


def test_blend_market_only_equals_market():
    odds = {'1-2-3': 5.0, '2-1-3': 10.0}
    pb = benter.blend({'1-2-3': 0.5, '2-1-3': 0.5}, odds, 0.0, 1.0)
    pm = benter.market_probs(odds)
    assert abs(pb['1-2-3'] - pm['1-2-3']) < 1e-9
    assert abs(sum(pb.values()) - 1) < 1e-9


def test_choose_kelly_100yen_and_cap():
    odds = {'1-2-3': 4.0, '1-3-2': 50.0, '2-1-3': 3.0}
    p_ai = {'1-2-3': 0.6, '1-3-2': 0.01, '2-1-3': 0.39}
    st = dict(min_ev=1.0, kelly=0.25, bankroll=100000, race_cap=0.05, max_picks=5)
    out = benter.choose(p_ai, odds, 1.0, 0.0, st)
    assert out and out[0]['pick'] == '1-2-3'
    assert all(x['amount'] % 100 == 0 and x['ev'] >= 1.0 for x in out)
    assert sum(x['amount'] for x in out) <= 5000
    assert all(x['pick'] != '1-3-2' for x in out)


def test_run_records_once_and_daily(tmp_path, monkeypatch):
    monkeypatch.setenv('BENTER_ENABLED', '1')
    logs = str(tmp_path)
    hd = '20261202'
    dl = dt.datetime(2026, 12, 2, 15, 0)
    probs = {'1-2-3': 0.6, '2-1-3': 0.4}
    om = {'1-2-3': 4.0, '2-1-3': 3.0}
    benter.run(logs, hd, 1, 5, '桐生', dl, dl, probs, om)
    benter.run(logs, hd, 1, 5, '桐生', dl, dl, probs, om)   # 2回目は記録しない
    with open(os.path.join(logs, f'benter_{hd}.csv'), encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    assert rows and {r['rno'] for r in rows} == {'5'}
    n = len(rows)
    benter.run(logs, hd, 1, 6, '桐生', dl, dl, probs, {})   # オッズ無しは記録しない
    with open(os.path.join(logs, f'benter_{hd}.csv'), encoding='utf-8') as f:
        assert len(list(csv.DictReader(f))) == n
    # 記録が少ない日は a=1, b=0（AIだけ）
    with open(os.path.join(logs, 'benter_params.json'), encoding='utf-8') as f:
        p = json.load(f)
    assert p['for'] == hd and p['a'] == 1.0 and p['b'] == 0.0
    with open(os.path.join(logs, f'results_{hd}.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['jcd', 'rno', 'tri', 'tri_pay'])
        w.writeheader()
        w.writerow(dict(jcd=1, rno=5, tri='1-2-3', tri_pay=400))
    benter.update_daily(logs)
    with open(os.path.join(logs, 'benter_daily.csv'), encoding='utf-8-sig') as f:
        d = list(csv.DictReader(f))
    assert d[0]['的中レース'] == '1'


def test_disabled_does_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv('BENTER_ENABLED', raising=False)
    dl = dt.datetime(2026, 12, 2, 15, 0)
    benter.run(str(tmp_path), '20261202', 1, 5, 'x', dl, dl, {'1-2-3': 0.6}, {'1-2-3': 4.0})
    assert not os.listdir(tmp_path)


def test_mult_triples_amount_same_picks():
    odds = {'1-2-3': 4.0, '1-3-2': 50.0, '2-1-3': 3.0}
    p_ai = {'1-2-3': 0.6, '1-3-2': 0.01, '2-1-3': 0.39}
    st = dict(min_ev=1.0, kelly=0.25, bankroll=100000, race_cap=0.05, max_picks=5)
    one = benter.choose(p_ai, odds, 1.0, 0.0, dict(st, mult=1))
    three = benter.choose(p_ai, odds, 1.0, 0.0, dict(st, mult=3))
    assert [x['pick'] for x in one] == [x['pick'] for x in three]
    assert [x['amount'] * 3 for x in one] == [x['amount'] for x in three]


def test_notify_sends_once_and_retries(tmp_path, monkeypatch):
    monkeypatch.setenv('BENTER_ENABLED', '1')
    monkeypatch.setenv('BENTER_NOTIFY', '1')
    monkeypatch.setenv('BENTER_MULT', '3')
    logs = str(tmp_path)
    dl = dt.datetime(2026, 12, 5, 15, 0)
    sent = []
    status = ['送信失敗']
    def send(title, body, **k):
        sent.append((title, body))
        return dict(status=status[0])
    probs = {'1-2-3': 0.6, '2-1-3': 0.4}
    om = {'1-2-3': 4.0, '2-1-3': 3.0}
    benter.run(logs, '20261205', 1, 5, '桐生', dl, dl, probs, om, send, lambda d: 10, 2)
    assert len(sent) == 1 and sent[0][0].startswith('【ベンター】') and '桐生5R' in sent[0][0]
    status[0] = '受付成功'
    benter.retry_failed(logs, '20261205', {(1, 5): dl}, send, lambda d: 10, 2)
    benter.retry_failed(logs, '20261205', {(1, 5): dl}, send, lambda d: 10, 2)
    assert len(sent) == 2 and sent[0] == sent[1]


def test_no_notify_without_flag(tmp_path, monkeypatch):
    monkeypatch.setenv('BENTER_ENABLED', '1')
    monkeypatch.delenv('BENTER_NOTIFY', raising=False)
    sent = []
    dl = dt.datetime(2026, 12, 5, 15, 0)
    benter.run(str(tmp_path), '20261205', 1, 5, 'x', dl, dl, {'1-2-3': 0.6, '2-1-3': 0.4},
               {'1-2-3': 4.0, '2-1-3': 3.0}, lambda *a, **k: sent.append(1) or {}, lambda d: 10, 2)
    assert not sent
