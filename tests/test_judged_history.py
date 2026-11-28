import csv
import datetime as dt
import json
import sys
import types

import autonomous
import judged_history


def write(path, rows):
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def notice(rno=4, **overrides):
    return dict(hd='20261128', jcd='18', venue='徳山', rno=str(rno), deadline='10:09',
                status='条件未達', morning='○', picks='1-2-5 1-2-4', odds='4.8 6',
                evs='0.7 0.8', reason='条件未達') | overrides


def test_yesterday_history_is_backfilled_from_saved_decisions_without_reforecast(tmp_path):
    write(tmp_path/'notify_20261128.csv', [notice(), notice(status='受付成功')])
    write(tmp_path/'20261128.csv', [dict(hd='20261128', jcd='18', rno='4', pick='1-2-5')])
    write(tmp_path/'results_20261128.csv', [dict(hd='20261128', jcd='18', rno='4',
          tri='1-2-5', tri_pay='480', tri_payouts='{"1-2-5":480}', race_status='settled')])
    prior = dict(zip(judged_history.FIELDS, [''] * len(judged_history.FIELDS)))
    prior.update(日付='2026/11/27', 締切='12:00', 会場='桐生', R='1', 結果='1-2-3')
    write(tmp_path/'judged_all.csv', [prior])
    result = judged_history.run(tmp_path, '20261129')
    rows = judged_history.read(tmp_path/'judged_all.csv')
    assert result['updated'] and len(rows) == 2 and rows[0] == prior
    assert rows[1]['判定'] == '買い1点' and rows[1]['当たり'] == '本命◎（的中）'
    assert rows[1]['払戻'] == '480' and rows[1]['本命'] == '1-2-5'
    stamp = (tmp_path/'judged_all.csv').stat().st_mtime_ns
    assert not judged_history.run(tmp_path, '20261129')['updated']
    assert (tmp_path/'judged_all.csv').stat().st_mtime_ns == stamp


def test_pending_results_update_later_and_do_not_regress_when_source_disappears(tmp_path):
    write(tmp_path/'notify_20261128.csv', [notice()])
    judged_history.run(tmp_path, '20261128')
    row = judged_history.read(tmp_path/'judged_all.csv')[0]
    assert row['結果'] == '結果未取得' and row['払戻'] == '' and row['当たり'] == '-'
    write(tmp_path/'results_20261128.csv', [dict(jcd='18', rno='4', tri='1-2-4', tri_pay='600')])
    judged_history.run(tmp_path, '20261128')
    settled = judged_history.read(tmp_path/'judged_all.csv')[0]
    assert settled['当たり'] == '2番手◎' and settled['払戻'] == '600'
    (tmp_path/'results_20261128.csv').unlink()
    judged_history.run(tmp_path, '20261129')
    assert judged_history.read(tmp_path/'judged_all.csv')[0] == settled


def test_new_same_day_decisions_are_added_after_all_earlier_results_settle(tmp_path):
    write(tmp_path/'notify_20261128.csv', [notice()])
    write(tmp_path/'results_20261128.csv', [dict(jcd='18', rno='4', tri='1-2-5', tri_pay='480')])
    judged_history.run(tmp_path, '20261128')
    write(tmp_path/'notify_20261128.csv', [notice(), notice(5, status='unknown')])
    write(tmp_path/'20261128.csv', [dict(hd='20261128', jcd='18', rno='5', pick='1-2-5')])
    judged_history.run(tmp_path, '20261128')
    rows = judged_history.read(tmp_path/'judged_all.csv')
    assert len(rows) == 2 and rows[1]['判定'] == 'unknown' and '的中' not in rows[1]['当たり']


def test_unrecorded_final_is_explicitly_a_morning_only_candidate(tmp_path):
    write(tmp_path/'notify_20261128.csv', [notice()])
    write(tmp_path/'morning_20261128.csv', [dict(hd='20261128', jcd='20', venue='若松',
          rno='7', deadline='17:52', picks='1-3-5 1-3-2', probs='0.13 0.08')])
    judged_history.run(tmp_path, '20261129')
    row = judged_history.read(tmp_path/'judged_all.csv')[1]
    assert row['判定'] == '朝候補・最終判断未記録' and row['朝の候補'] == '○'
    assert row['本命'] == '1-3-5' and row['払戻'] == '' and row['当たり'] == '-'


def test_tied_results_and_cancellation_keep_official_status(tmp_path):
    write(tmp_path/'notify_20261128.csv', [notice(), notice(5, picks='')])
    write(tmp_path/'results_20261128.csv', [dict(jcd='18', rno='4', tri='', tri_pay='',
          tri_payouts='{"1-2-5":480,"1-2-4":600}', race_status='settled'),
          dict(jcd='18', rno='5', tri='', tri_pay='', tri_payouts='{}', race_status='cancelled')])
    judged_history.run(tmp_path, '20261129')
    rows = judged_history.read(tmp_path/'judged_all.csv')
    assert rows[0]['結果'] == '1-2-5/1-2-4' and rows[0]['払戻'] == '480/600'
    assert rows[1]['結果'] == '中止・返還' and rows[1]['当たり'] == '-'


def test_existing_autonomous_cycle_refreshes_history_without_extra_phase(monkeypatch, tmp_path):
    logs = tmp_path/'logs'
    logs.mkdir()
    write(logs/'notify_20261128.csv', [notice()])
    monkeypatch.setitem(sys.modules, 'fast_analysis', types.SimpleNamespace(run=lambda *a: {'metadata': {}}))
    now = dt.datetime(2026, 11, 28, 14, tzinfo=autonomous.JST)
    result = autonomous.operate(tmp_path, 'predict', now, lambda *a: {})
    assert result['ran'] == ['predict'] and not result['errors']
    state = json.loads((logs/'auto_runtime.json').read_text())
    assert state['judged_history']['updated'] and (logs/'judged_all.csv').exists()
