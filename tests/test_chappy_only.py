import datetime as dt

import common
import predict


def test_skip_notice_muted(monkeypatch):
    monkeypatch.setenv('NOTIFY_CHAPPY_ONLY', '1')
    sent = []
    monkeypatch.setattr(predict, 'send_notify', lambda *a, **k: sent.append(a) or {'status': 'x'})
    monkeypatch.setattr(predict, 'remain', lambda dl: 30)
    out = predict.send_skip_notice('桐生', 1, dt.datetime(2026, 12, 2, 20, 0), 'n', '理由', [])
    assert out['status'] == common.ST_MUTED and not sent


def test_flag_off_by_default(monkeypatch):
    monkeypatch.delenv('NOTIFY_CHAPPY_ONLY', raising=False)
    assert not common.chappy_only()
