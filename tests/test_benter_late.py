import csv
import datetime as dt
import json
import os

import benter

JST = dt.timezone(dt.timedelta(hours=9))
LS = dict(target=3.0, window=3.0, next=6.0)


def t(h, m, s=0):
    return dt.datetime(2026, 12, 5, h, m, s, tzinfo=JST)


def _p(dl):
    return dict(jcd=1, rno=dl.minute, venue='桐生', deadline=dl.isoformat(), probabilities={})


def test_plan():
    st = t(10, 0)
    pend = [_p(t(10, 2)),    # 残り2分：間に合わない
            _p(t(10, 4)),    # 3分前=10:01 → そこまで待つ
            _p(t(10, 6)),    # 3分前=10:03 → 窓の終わりちょうど
            _p(t(10, 8)),    # 次の回(10:06)では残り2分 → 窓の終わり(10:03)で
            _p(t(10, 9)),    # 次の回では残り3分 → 次に任せる
            _p(t(10, 3))]    # 3分前を過ぎている（残り3分）→ すぐ
    plan = benter.late_plan(pend, st, st, LS, 2)
    got = [(at, dt.datetime.fromisoformat(x['deadline'])) for at, x in plan]
    assert got == [(t(10, 0), t(10, 3)), (t(10, 1), t(10, 4)), (t(10, 3), t(10, 6)), (t(10, 3), t(10, 8))]


def test_run_late_waits_and_notifies(tmp_path, monkeypatch):
    for k, v in dict(BENTER_ENABLED='1', BENTER_NOTIFY='1', BENTER_LATE='1', BENTER_MULT='3').items():
        monkeypatch.setenv(k, v)
    logs = str(tmp_path)
    hd = '20261205'
    probs = {f'{a}-{b}-{c}': 0.001 for a in '123456' for b in '123456' for c in '123456' if len({a, b, c}) == 3}
    probs['1-2-3'] = 0.5
    dl = t(10, 4)
    benter.save_pending(logs, hd, 1, 4, '桐生', dl, probs)
    benter.save_pending(logs, hd, 1, 4, '桐生', dl, probs)   # 2回目は無視
    clock = [t(10, 0)]
    sent = []
    odds = {c: 100.0 for c in probs}
    odds['1-2-3'] = 5.0
    n = benter.run_late(logs, hd, t(10, 0), lambda j, r: odds,
                        lambda title, body, **k: sent.append(title) or {'status': '送信成功'},
                        lambda d: (d - clock[0]).total_seconds() / 60, 2,
                        lambda: clock[0], lambda s: clock.__setitem__(0, clock[0] + dt.timedelta(seconds=s)))
    assert n == 1 and clock[0] == t(10, 1)          # 締切3分前まで待った
    assert sent and sent[0].startswith('【ベンター】')
    rows = list(csv.DictReader(open(os.path.join(logs, f'benter_{hd}.csv'), encoding='utf-8')))
    x = [r for r in rows if r['pick'] == '1-2-3'][0]
    assert x['decided_at'] == '10:01:00' and int(x['amount']) % 300 == 0
    assert os.path.exists(os.path.join(logs, f'benter_late_{hd}.jsonl'))
    # 2回目の回では判定済みなので何もしない
    assert benter.run_late(logs, hd, t(10, 1), lambda j, r: odds, None,
                           lambda d: 3.0, 2, lambda: clock[0], lambda s: None) == 0


def test_off_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv('BENTER_ENABLED', '1')
    monkeypatch.delenv('BENTER_LATE', raising=False)
    assert benter.run_late(str(tmp_path), '20261205', t(10, 0), None, None, None, 2, None, None) == 0
