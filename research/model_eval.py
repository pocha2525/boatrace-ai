"""研究用：AIの版ごとに「学習打切日より前だけで学習 → それ以降の全レースを予想」して、
各艇の確率を research/pred/ に保存する。本番のモデル（model/）は上書きしない。

使い方: python research/model_eval.py 打切日(YYYYMMDD) 版をカンマ区切り
  版: live   … 本番と同じ材料（27個）
      full   … 夜間の挑戦者と同じ全材料（今節・F歴・出走表・オリジナル展示・コメント・直前情報）
      rank   … full の材料で、着順を直接学ぶ（lambdarank）。強さの点数を保存
保存: research/pred/pred_{版}_{打切日}.csv（date,venue,race,boat,rank,w,t2,t3 または score）
      research/pred/summary.csv（版ごとの3連単の当てはまり・本命的中率）
"""
import datetime
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import pandas as pd
import lightgbm as lgb

from common import X, TARGETS
import train
import nightly
import setsu
import extra
import bfile
import before
import ot
import cm

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pred')
PARAMS = dict(objective='binary', learning_rate=0.05, num_leaves=63, bagging_fraction=0.8,
              bagging_freq=1, feature_fraction=0.8, verbose=-1)
KEYS = ['date', 'venue', 'race']


def full_feats(df):
    x = X + setsu.SETSU + extra.EXTRA + bfile.BFEATS + ot.OT + cm.CM + before.BEFORE
    return [c for c in dict.fromkeys(x) if c in df.columns]


def six(df):
    df = df.sort_values(KEYS + ['boat'])
    n = df.groupby(KEYS)['boat'].transform('count')
    return df[n == 6]


def main():
    cut = int(sys.argv[1])
    variants = sys.argv[2].split(',')
    t0 = time.time()
    train.download_all()
    nightly.download_b_all()
    df, rc = train.load_all()
    df = nightly.prepare(df, rc)
    print('読み込み', len(df), f'{time.time() - t0:.0f}秒')
    if any(v in ('full', 'rank') for v in variants):
        df = nightly.add_all(df, rc)
    else:
        df = nightly.features(df, rc)
    print('材料づくり', f'{time.time() - t0:.0f}秒')
    tr = df[(df['date'] >= train.TRAIN_FROM) & (df['date'] < cut)]
    ev = six(df[df['date'] >= cut])
    os.makedirs(OUT, exist_ok=True)
    rows = []
    for v in variants:
        feats = X if v == 'live' else full_feats(df)
        print(v, '材料', len(feats), feats)
        out = ev[KEYS + ['boat', 'rank']].copy()
        if v == 'rank':
            t = six(tr).copy()
            t['rel'] = (7 - t['rank'].clip(1, 7)).fillna(0).astype(int).clip(0, 6)
            grp = t.groupby(KEYS, sort=False).size().to_numpy()
            ds = lgb.Dataset(t[feats], t['rel'], group=grp, categorical_feature=['venue'])
            m = lgb.train(dict(PARAMS, objective='lambdarank', lambdarank_truncation_level=3,
                               label_gain=[0, 0, 0, 1, 3, 7, 15]), ds, num_boost_round=400)
            out['score'] = m.predict(ev[feats])
        else:
            for y in TARGETS:
                ds = lgb.Dataset(tr[feats], tr[y], categorical_feature=['venue'])
                m = lgb.train(PARAMS, ds, num_boost_round=400)
                out[{'win': 'w', 'top2': 't2', 'top3': 't3'}[y]] = m.predict(ev[feats])
                imp = sorted(zip(m.feature_name(), m.feature_importance('gain')), key=lambda z: -z[1])[:15]
                print(v, y, '重要な材料', ' '.join(k for k, _ in imp))
            models = None
        out.to_csv(os.path.join(OUT, f'pred_{v}_{cut}.csv'), index=False)
        print(v, '保存', len(out) // 6, 'レース', f'{time.time() - t0:.0f}秒')
        rows.append(dict(variant=v, cut=cut, races=len(out) // 6, n_feats=len(feats),
                         run_at=datetime.datetime.now().isoformat(timespec='seconds')))
    p = os.path.join(OUT, 'summary.csv')
    s = pd.DataFrame(rows)
    if os.path.exists(p):
        s = pd.concat([pd.read_csv(p), s], ignore_index=True)
    s.to_csv(p, index=False)


if __name__ == '__main__':
    main()
