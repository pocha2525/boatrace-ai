"""「チャッピー」4点・資金配分つき通知"""
import datetime
import os

import pytest

import chappy


@pytest.fixture(autouse=True)
def _enable(monkeypatch):
    monkeypatch.setenv('CHAPPY_ENABLED', '1')

JST = datetime.timezone(datetime.timedelta(hours=9))
DL = datetime.datetime(2026, 12, 1, 12, 40, tzinfo=JST)
NOW = datetime.datetime(2026, 12, 1, 12, 27, tzinfo=JST)
REASONED = {'eligible': True, 'picks': ['1-3-5', '1-3-2', '1-5-3', '1-2-3']}
OM = {'1-3-5': 6.6, '1-3-2': 7.6, '1-5-3': 9.9, '1-2-3': 31.0}


def test_allocate_sums_to_budget_in_100_units_and_favors_low_odds():
    a = chappy.allocate([6.6, 7.6, 9.9, 31.0], 400)
    assert sum(a) == 400 and all(x % 100 == 0 for x in a)
    assert a[0] >= a[1] >= a[2] >= a[3]
    assert chappy.allocate([2.0, 2.0, 2.0, 2.0], 400) == [100, 100, 100, 100]
    assert sum(chappy.allocate([3.1, 50.0, 80.0, 120.0], 800)) == 800


def test_build_rejects_missing_odds_and_short_picks():
    assert chappy.build(REASONED, {**OM, '1-2-3': float('nan')})[0] is None
    assert chappy.build({'picks': ['1-2-3']}, OM)[0] is None
    assert chappy.build(None, OM)[0] is None
    (picks, odds, amounts, payouts), _ = chappy.build(REASONED, OM, 400)
    assert picks == REASONED['picks'] and sum(amounts) == 400
    assert payouts == [round(a * o) for a, o in zip(amounts, odds)]
    assert payouts[0] == round(amounts[0] * 6.6)   # 100円×6.6倍=660円


def _send_ok(sent):
    def f(title, body, notification_id=None, deadline=None):
        sent.append((title, body, notification_id))
        return dict(status='受付成功', http=200, error='')
    return f


def test_run_sends_once_with_chappy_label_and_logs(tmp_path):
    sent = []
    args = (str(tmp_path), '20261201', 6, 6, '浜名湖', DL, NOW, NOW, REASONED, OM,
            _send_ok(sent), lambda dl: 13, 2)
    chappy.run(*args)
    chappy.run(*args)          # 同じレースは2回送らない
    assert len(sent) == 1
    assert sent[0][0] == '【チャッピー】4点 浜名湖6R'
    assert '払戻そろえ' in sent[0][1] and '合計 400円' in sent[0][1]
    assert sent[0][2] == 'chappy4-v1-20261201-06-06'
    bets = chappy._rows(os.path.join(tmp_path, 'chappy_bets_20261201.csv'))
    assert len(bets) == 4 and sum(int(b['amount']) for b in bets) == 400


def test_failed_send_is_retried_until_two_minutes(tmp_path):
    calls = []

    def fail(title, body, notification_id=None, deadline=None):
        calls.append(1)
        return dict(status='送信失敗', http=429, error='limit')
    logs = str(tmp_path)
    chappy.run(logs, '20261201', 6, 6, '浜名湖', DL, NOW, NOW, REASONED, OM, fail, lambda dl: 13, 2)
    assert chappy.state(logs, '20261201', 'chappy4-v1-20261201-06-06') == '送信失敗'
    sent = []
    chappy.retry_failed(logs, '20261201', {(6, 6): DL}, _send_ok(sent), lambda dl: 8, 2)
    assert len(sent) == 1
    assert chappy.state(logs, '20261201', 'chappy4-v1-20261201-06-06') == '受付成功'
    chappy.retry_failed(logs, '20261201', {(6, 6): DL}, _send_ok(sent), lambda dl: 8, 2)
    assert len(sent) == 1      # 受付成功のあとは送らない


def test_ratio_scope_skips_low_payout(monkeypatch, tmp_path):
    monkeypatch.setenv('CHAPPY_SCOPE', 'ratio')
    monkeypatch.setenv('CHAPPY_MIN_RATIO', '5')
    sent = []
    chappy.run(str(tmp_path), '20261201', 6, 6, '浜名湖', DL, NOW, NOW, REASONED, OM,
               _send_ok(sent), lambda dl: 13, 2)
    assert sent == []
    assert chappy.state(str(tmp_path), '20261201', 'chappy4-v1-20261201-06-06') == '送らない'


def test_daily_compares_allocation_with_equal(tmp_path):
    logs = str(tmp_path)
    chappy.run(logs, '20261201', 6, 6, '浜名湖', DL, NOW, NOW, REASONED, OM,
               _send_ok([]), lambda dl: 13, 2)
    with open(os.path.join(logs, 'results_20261201.csv'), 'w', encoding='utf-8') as f:
        f.write('hd,jcd,venue,rno,deadline,tri,tri_pay,got_at,tri_payouts,refund_boats,race_status\n')
        f.write('20261201,6,浜名湖,6,12:40,1-3-5,660,12:52,"{""1-3-5"": 660}",,settled\n')
    chappy.update_daily(logs)
    d = chappy._rows(os.path.join(logs, 'chappy_daily.csv'))[0]
    a = chappy.allocate([6.6, 7.6, 9.9, 31.0], 400)[0]
    assert d['投資'] == '400' and d['払戻'] == str(round(a / 100 * 660))
    assert d['均等の投資'] == '400' and d['均等の払戻'] == '660'
    assert d['的中レース'] == '1'


def test_disabled_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv('CHAPPY_ENABLED', raising=False)
    sent = []
    chappy.run(str(tmp_path), '20261201', 6, 6, '浜名湖', DL, NOW, NOW, REASONED, OM,
               _send_ok(sent), lambda dl: 13, 2)
    assert sent == [] and not os.listdir(tmp_path)


def test_edge_scope_sends_only_when_ai_beats_odds(monkeypatch, tmp_path):
    monkeypatch.setenv('CHAPPY_SCOPE', 'edge')
    monkeypatch.setenv('CHAPPY_MIN_EDGE', '1.0')
    market = sum(1 / o for o in OM.values())           # オッズから見た確率の合計
    high = {p: market / 4 * 1.3 for p in OM}           # 比1.3
    low = {p: market / 4 * 0.8 for p in OM}            # 比0.8
    assert abs(chappy.edge(list(OM), list(OM.values()), high) - 1.3) < 1e-9
    sent = []
    chappy.run(str(tmp_path), '20261201', 6, 6, '浜名湖', DL, NOW, NOW, REASONED, OM,
               _send_ok(sent), lambda dl: 13, 2, probs=low)
    assert sent == []
    assert chappy.state(str(tmp_path), '20261201', 'chappy4-v1-20261201-06-06') == '送らない'
    chappy.run(str(tmp_path), '20261201', 6, 7, '浜名湖', DL, NOW, NOW, REASONED, OM,
               _send_ok(sent), lambda dl: 13, 2, probs=high)
    assert len(sent) == 1 and '比 1.30' in sent[0][1]
    sent2 = []
    chappy.run(str(tmp_path), '20261201', 6, 8, '浜名湖', DL, NOW, NOW, REASONED, OM,
               _send_ok(sent2), lambda dl: 13, 2, probs=None)
    assert sent2 == []      # AI確率が無ければ送らない


def test_min_ai_filters_longshots(monkeypatch):
    import chappy
    monkeypatch.setenv('CHAPPY_SCOPE', 'edge')
    monkeypatch.setenv('CHAPPY_MIN_EDGE', '1.0')
    monkeypatch.setenv('CHAPPY_MIN_AI', '0.10')
    picks = ['1-2-3', '1-3-2', '2-1-3', '3-1-2']
    odds = [100.0, 100.0, 100.0, 100.0]           # オッズ確率 4%
    lo = {p: 0.02 for p in picks}                 # AI 8%：比2.0でも10%未満で外す
    ok, why = chappy.passes_scope([], [], 0, picks, odds, lo)
    assert not ok and '10%未満' in why
    hi = {p: 0.03 for p in picks}                 # AI 12%
    assert chappy.passes_scope([], [], 0, picks, odds, hi)[0]


def test_six_points_from_pair_comparison(monkeypatch):
    import chappy
    monkeypatch.setenv('CHAPPY_POINTS', '6')
    pc = ['1-2-3', '1-3-2', '1-2-4', '1-4-2', '1-2-5', '1-5-2', '1-3-4']
    reasoned = {'picks': pc[:4], 'pair_comparison': [{'pick': p, 'score': 1 - i / 10} for i, p in enumerate(pc)]}
    om = {p: 10.0 + i for i, p in enumerate(pc)}
    built, _ = chappy.build(reasoned, om, 5000)
    assert built[0] == pc[:6] and sum(built[2]) <= 5000
    built4, _ = chappy.build(reasoned, om, 5000, n=4)
    assert built4[0] == pc[:4]


def test_chappy_notify_off_records_only(tmp_path, monkeypatch):
    monkeypatch.setenv('CHAPPY_NOTIFY', '0')
    sent = []
    args = (str(tmp_path), '20261201', 6, 6, '浜名湖', DL, NOW, NOW, REASONED, OM,
            _send_ok(sent), lambda dl: 13, 2)
    chappy.run(*args)
    chappy.run(*args)
    assert not sent
    rows = chappy._rows(os.path.join(tmp_path, 'chappy_notify_20261201.csv'))
    assert [r['status'] for r in rows] == ['記録だけ']
    bets = chappy._rows(os.path.join(tmp_path, 'chappy_bets_20261201.csv'))
    assert len(bets) == 4
