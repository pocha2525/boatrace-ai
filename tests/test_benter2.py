import csv
import datetime as dt
import json
import os

import benter2


def test_exacta_probs_sum_by_first_two():
    p = benter2.exacta_probs({'1-2-3': 0.2, '1-2-4': 0.1, '2-1-3': 0.3})
    assert abs(p['1-2'] - 0.3) < 1e-9 and abs(p['2-1'] - 0.3) < 1e-9


def test_run_and_daily(tmp_path, monkeypatch):
    monkeypatch.setenv('BENTER_ENABLED', '1')
    monkeypatch.setenv('BENTER_MULT', '3')
    logs = str(tmp_path)
    hd = '20261205'
    dl = dt.datetime(2026, 12, 5, 15, 0)
    tri = {f'{a}-{b}-{c}': 0.0 for a in '123456' for b in '123456' for c in '123456' if len({a, b, c}) == 3}
    tri['1-2-3'] = 0.5
    tri['2-1-3'] = 0.3
    om2 = {f'{a}-{b}': 30.0 for a in '123456' for b in '123456' if a != b}
    om2['1-2'] = 3.0
    benter2.run(logs, hd, 1, 5, '桐生', dl, dl, tri, om2)
    benter2.run(logs, hd, 1, 5, '桐生', dl, dl, tri, om2)
    rows = list(csv.DictReader(open(os.path.join(logs, f'benter2_{hd}.csv'), encoding='utf-8')))
    assert rows and {r['rno'] for r in rows} == {'5'}
    assert all(int(r['amount']) % 100 == 0 for r in rows if r['pick'])   # 3倍は掛けない
    with open(os.path.join(logs, f'results_{hd}.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['jcd', 'rno', 'tri', 'tri_pay', 'ex_payouts'])
        w.writeheader()
        w.writerow(dict(jcd=1, rno=5, tri='1-2-3', tri_pay=900, ex_payouts=json.dumps({'1-2': 310})))
    benter2.update_daily(logs)
    d = list(csv.DictReader(open(os.path.join(logs, 'benter2_daily.csv'), encoding='utf-8')))
    assert d[0]['買ったレース'] == '1'


def test_parse_result_reads_exacta():
    import predict
    h = open('logs/samples/20261129_raceresult.html', encoding='utf-8').read()
    r = predict.parse_result_details(h)
    assert json.loads(r['ex_payouts']) == {'3-1': 480}


def test_cancelled_race_is_refund_and_settled():
    import predict
    import result_collector
    h = open('logs/samples/20261206_raceresult_unparsed_22_12.html', encoding='utf-8').read()
    r = predict.parse_result_details(h)
    assert r['race_status'] == 'race_cancelled' and result_collector.confirmed(r)
    normal = predict.parse_result_details(open('logs/samples/20261205_raceresult.html', encoding='utf-8').read())
    assert normal['race_status'] == 'settled'
