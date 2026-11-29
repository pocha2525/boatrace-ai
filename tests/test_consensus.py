import csv
import json
from pathlib import Path

import pytest

import consensus
import morning
import predict


def record():
    return dict(eligible=True, picks=['1-2-3', '1-3-2', '1-2-4', '1-4-2'])


def test_only_shared_top_four_with_individual_probability_and_ev():
    rows = [(2., '1-5-6', .22, 10), (1.5, '1-3-2', .15, 10),
            (.99, '1-2-3', .14, 7), (1.2, '1-2-4', .11, 11),
            (1.3, '1-4-2', .13, 10)]
    # Sorted top four includes 142, displaces 124. No new probabilities.
    assert [x[1] for x in consensus.select(rows, record())] == ['1-3-2', '1-4-2']
    assert consensus.select(rows, None) == []
    assert consensus.select(rows, dict(record(), eligible=False)) == []
    assert consensus.select(rows, dict(record(), picks=['1-2-3']*4)) == []


def test_top_four_limit_and_max_two():
    rows = [(2, '1-5-6', .3, 10), (2, '1-6-5', .25, 10),
            (2, '2-5-6', .2, 10), (2, '2-6-5', .15, 10), (2, '1-2-3', .14, 10)]
    assert consensus.select(rows, record()) == []
    rows = [(2, p, .2-i*.01, 10) for i, p in enumerate(record()['picks'])]
    assert len(consensus.select(rows, record())) == 2


@pytest.mark.parametrize('status,used', [(predict.SENT_OK, True), (predict.SENT_UNKNOWN, True),
                                       ('送信予約', True), (predict.SENT_FAIL, False), (predict.ST_SKIP, False)])
def test_daily_cap_from_csv_and_legacy_exclusion(tmp_path, status, used):
    path = tmp_path/'notify_20261128.csv'
    def write(policy):
        with path.open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['policy', 'status'])
            w.writeheader(); w.writerow(dict(policy=policy, status=status))
    write('')
    assert not consensus.day_used(tmp_path, '20261128')
    write(consensus.VERSION)
    assert consensus.day_used(tmp_path, '20261128') is used


@pytest.mark.parametrize('status,used', [('送信予約', True), (predict.SENT_UNKNOWN, True),
                                       (predict.SENT_OK, True), (predict.SENT_FAIL, False), ('締切により中止', False)])
def test_daily_cap_survives_lost_final_csv(tmp_path, status, used):
    folder = tmp_path/'delivery'; folder.mkdir()
    (folder/'claim.json').write_text(json.dumps(dict(notification_id=consensus.daily_id('20261128'), status=status)))
    assert consensus.day_used(tmp_path, '20261128') is used
    assert not consensus.day_used(tmp_path, '20261129')


def test_morning_sends_one_candidate_list_without_a_final_forecast(monkeypatch, tmp_path):
    monkeypatch.setattr(predict, 'LOGS', str(tmp_path))
    monkeypatch.setattr(predict, 'load_model', lambda: ([], {}))
    monkeypatch.setattr(predict, 'today_venues', lambda _: [])
    monkeypatch.setattr(morning, 'LOGS', str(tmp_path))
    sent = []
    monkeypatch.setattr(morning, 'send', lambda *a: (sent.append(a), predict.SENT_OK)[1])
    morning.main()
    assert len(list(tmp_path.glob('morning_*.csv'))) == 1
    assert len(sent) == 1 and '暫定' in sent[0][0]
    assert '最終買い目ではありません' in sent[0][1]


def test_only_daily_cancelled_delivery_can_release_the_unused_slot(monkeypatch):
    import base64
    import delivery
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    monkeypatch.setenv('GITHUB_TOKEN', 'test-only')
    monkeypatch.setenv('GITHUB_REPOSITORY', 'owner/repo')
    class Response:
        status_code = 200
        def __init__(self, data): self.data = data
        def json(self): return self.data
    content = base64.b64encode(json.dumps(dict(status='締切により中止')).encode()).decode()
    monkeypatch.setattr(delivery.requests, 'get', lambda *a, **k: Response(dict(content=content, sha='old')))
    writes = []
    def put(*args, **kwargs):
        writes.append(kwargs['json'])
        return Response(dict(content=dict(sha='new')))
    monkeypatch.setattr(delivery.requests, 'put', put)
    assert delivery.Ledger().reserve('20261128-18-04') is None
    assert delivery.Ledger().reserve(consensus.daily_id('20261128')) is not None
    assert len(writes) == 1 and writes[0]['sha'] == 'old'


def test_four_pick_ceiling_is_available_for_audit_without_changing_live_default():
    rows = [(2, p, .2-i*.01, 10) for i, p in enumerate(record()['picks'])]
    assert len(consensus.select(rows, record())) == 2
    assert len(consensus.select(rows, record(), max_bets=4)) == 4
    with pytest.raises(ValueError):
        consensus.select(rows, record(), max_bets=5)


def test_live_anchor_adds_a_supported_cover_below_anchor_floors():
    rows = [(1.01, '1-2-3', .15, 6.8), (.99, '1-3-2', .10, 9.9)]
    original = list(rows)
    assert len(consensus.select(rows, record())) == 1
    assert [x[1] for x in consensus.select_live(rows, record())] == ['1-2-3', '1-3-2']
    assert rows == original
    assert consensus.select_live(rows, None) == []
    assert consensus.select_live([(.99, '1-2-3', .15, 6.6)], record()) == []
    assert consensus.select_live([rows[0]], record()) == []


def test_cover_must_have_recorded_support_and_valid_odds():
    rows = [(1.1, '1-2-3', .15, 8), (2, '1-5-6', .14, 20),
            (float('nan'), '1-3-2', .10, float('nan')), (.7, '1-2-4', .08, 9)]
    assert [x[1] for x in consensus.select_live(rows, record())] == ['1-2-3', '1-2-4']


def test_cover_can_be_outside_top_four_without_changing_anchor_selection():
    rows = [(1.1, '1-2-3', .15, 8), (2, '1-5-6', .14, 20),
            (2, '1-6-5', .13, 20), (2, '1-4-6', .12, 20), (.7, '1-3-2', .10, 7)]
    assert [x[1] for x in consensus.select_live(rows, record())] == ['1-2-3', '1-3-2']


def test_live_policy_receipt_still_consumes_the_same_daily_slot(tmp_path):
    path = tmp_path/'notify_20261128.csv'
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['policy', 'status'])
        w.writeheader(); w.writerow(dict(policy=consensus.LIVE_VERSION, status=predict.SENT_OK))
    assert consensus.day_used(tmp_path, '20261128')
