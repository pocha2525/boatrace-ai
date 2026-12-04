import json
from pathlib import Path

import numpy as np
import pandas as pd

import profit_gate


def test_predict_frame_missing_sub_returns_none(tmp_path):
    frame = pd.DataFrame({'boat': range(1, 7)})
    assert profit_gate.predict_frame(frame, str(tmp_path), 'shadow2') is None


def test_predict_frame_reads_sub_folder(tmp_path, monkeypatch):
    for y in profit_gate.TARGETS:
        (tmp_path / f'model_{y}.txt').write_text('base' + y)
    sub = tmp_path / 'shadow2'
    sub.mkdir()
    for y in profit_gate.TARGETS:
        (sub / f'model_{y}.txt').write_text('cand' + y)
    manifest = dict(baseline_ids=profit_gate.hashes(tmp_path), candidate_ids=profit_gate.hashes(sub), temperature=1.0)
    (sub / 'manifest.json').write_text(json.dumps(manifest))

    class M:
        def __init__(self, v): self.v = v
        def feature_name(self): return ['boat']
        def predict(self, x): return np.array([0.3, 0.2, 0.15, 0.15, 0.1, 0.1]) * self.v

    import sys, types
    fake = types.SimpleNamespace(Booster=lambda model_file: M(1 if 'win' in model_file else 2 if 'top2' in model_file else 3))
    monkeypatch.setitem(sys.modules, 'lightgbm', fake)
    profit_gate._MODELS.clear()
    out = profit_gate.predict_frame(pd.DataFrame({'boat': range(1, 7)}), str(tmp_path), 'shadow2')
    assert out and len(out['probabilities']) == 120
    assert abs(sum(out['probabilities'].values()) - 1) < 1e-9
