import json

import reasoned_forecast as v1
import reasoned_forecast_v2 as v2


def boats():
    x = json.loads(open('logs/features_20261204.jsonl', encoding='utf-8').readline())
    return x['boats'], x['observed_at']


def test_exhibition_f_is_used_as_early_start():
    b, at = boats()
    assert any(r.get('ex_f') == 1 for r in b)
    old = v1.forecast(b, at)
    new = v2.forecast(b, at)
    assert 'ex_st' in old['omitted_metrics']
    assert 'ex_st' in new['used_metrics']['start']
    assert new['version'] == 'reasoned-four-v2' and len(new['rules_id']) == 64
    assert 'prep' in new['used_metrics']


def test_v1_left_untouched():
    b, at = boats()
    before = v1.forecast(b, at)
    v2.forecast(b, at)
    assert v1.forecast(b, at) == before
    assert 'prep' not in v1.GROUPS
