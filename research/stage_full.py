"""研究：材料を全部足したAI（full）を、今日より前の全データで学習して「2つ目の影の候補」を作る。
保存先は research/shadow2/（research 枝）。本番モデル・1つ目の影の候補には触れない。
main の model/shadow2/ へは Claude が中身を確かめてから手で入れる。"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lightgbm as lgb
import nightly
import train
import profit_gate
from common import MODEL, TARGETS, now_jst

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model_eval

OUT = Path(os.path.dirname(os.path.abspath(__file__))) / 'shadow2'


def main():
    train.download_all()
    nightly.download_b_all()
    raw, rc = train.load_all()
    cutoff = int(now_jst().strftime('%Y%m%d'))
    raw = raw[raw.date < cutoff].copy()
    rc = rc[rc.date < cutoff].copy()
    frame = nightly.add_all(nightly.prepare(raw, rc), rc)
    features = model_eval.full_feats(frame)
    frame = frame[frame.date >= train.TRAIN_FROM]
    OUT.mkdir(parents=True, exist_ok=True)
    params = dict(objective='binary', learning_rate=.05, num_leaves=63, bagging_fraction=.8, bagging_freq=1,
                  feature_fraction=.8, verbose=-1, num_threads=2, seed=20261205)
    for y in TARGETS:
        m = lgb.train(params, lgb.Dataset(frame[features], frame[y], categorical_feature=['venue']),
                      num_boost_round=400)
        m.save_model(str(OUT / f'model_{y}.txt'))
        print(y, '学習完了', flush=True)
    manifest = dict(version=1, name='full', created_at=now_jst().isoformat(), trained_before=cutoff,
                    baseline_ids=profit_gate.hashes(MODEL), candidate_ids=profit_gate.hashes(OUT),
                    temperature=1.0, features=features, policy='benter', min_days=28,
                    rule='prospective-28days')
    (OUT / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print('材料', len(features), '学習対象〜', frame.date.max())


if __name__ == '__main__':
    main()
