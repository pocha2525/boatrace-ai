"""2026-11-29 ユーザー指示：買い通知は条件を満たしたレースごとに何度でも送る／
朝の候補の見送りの知らせが送信失敗したら、締切に間に合う限り次の回に送り直す。"""
import csv
import os

import consensus
import predict


def test_race_ids_differ_per_race_and_day():
    a = consensus.race_id('20261129', 18, 2)
    assert a == 'consensus-v1-20261129-18-02'
    assert a != consensus.race_id('20261129', 15, 8)
    assert a != consensus.race_id('20261130', 18, 2)


def _write(path, rows):
    cols = predict.NOTIFY_COLS
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, '') for c in cols})


def test_failed_skip_notice_is_not_done_but_sent_one_is(monkeypatch, tmp_path):
    monkeypatch.setattr(predict, 'LOGS', str(tmp_path))
    _write(os.path.join(tmp_path, 'notify_20261129.csv'), [
        dict(hd='20261129', jcd='15', rno='8', status=predict.ST_SKIP, notice=predict.SENT_FAIL),
        dict(hd='20261129', jcd='24', rno='7', status=predict.ST_SKIP, notice=predict.SENT_OK),
        dict(hd='20261129', jcd='18', rno='2', status=predict.SENT_OK),
    ])
    done = predict.done_races('20261129')
    assert (15, 8) not in done      # 送り直す
    assert (24, 7) in done
    assert (18, 2) in done


def test_failed_skip_notice_is_not_logged_and_records_error(monkeypatch):
    notices, logged = [], []
    monkeypatch.setattr(predict, 'send_skip_notice', lambda *a, **k: dict(
        status=predict.SENT_FAIL, http=429, error='limit reached'))
    monkeypatch.setattr(predict, 'write_notify', lambda hd, row: notices.append(row))
    monkeypatch.setattr(predict, 'write_log', lambda hd, rows: logged.extend(rows))
    import datetime
    now = datetime.datetime.fromisoformat('2026-11-29T18:29:00+09:00')
    monkeypatch.setattr(predict, 'now_jst', lambda: now)
    monkeypatch.setattr(predict, 'predict', lambda *a, **k: object())
    monkeypatch.setattr(predict, 'tri_probs', lambda _: {})
    monkeypatch.setattr(predict, 'odds_map', lambda *a: {})
    monkeypatch.setattr(predict, 'combos', lambda *a: [(.5, '1-2-3', .05, 10)])
    monkeypatch.setattr(predict, 'save_sample', lambda *a: None)
    monkeypatch.setattr(predict, 'rank_text', lambda *a: '')
    predict.run_race([], {'_model_ids': ['baseline']}, 15, 8, '20261129',
                     now + datetime.timedelta(minutes=11), now, cand=True)
    assert notices and notices[-1]['notice'] == predict.SENT_FAIL
    assert notices[-1]['error'] == 'limit reached'
    assert logged == []
