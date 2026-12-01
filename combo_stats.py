"""決着した3連単の統計（成績ファイル2023-01〜、Actionsのキャッシュから読むだけ）。

出力（logs/stats/）：
  combo_overall.csv  … 3連単120通りそれぞれの出現回数・出現率・平均/中央値の配当・
                       毎レース100円買い続けた場合の回収率
  combo_by_year.csv  … 年ごと（安定しているかの確認）
  combo_by_venue.csv … 会場ごと
  head_by_venue.csv  … 会場ごとの1着の艇番の割合
ユーザー指示（2026-12-01 09:30）。予想・通知には使わない。
"""
import os
import glob

import pandas as pd

from common import DATA, read_k

OUT = os.path.join('logs', 'stats')
VENUES = {1: '桐生', 2: '戸田', 3: '江戸川', 4: '平和島', 5: '多摩川', 6: '浜名湖', 7: '蒲郡',
          8: '常滑', 9: '津', 10: '三国', 11: 'びわこ', 12: '住之江', 13: '尼崎', 14: '鳴門',
          15: '丸亀', 16: '児島', 17: '宮島', 18: '徳山', 19: '下関', 20: '若松', 21: '芦屋',
          22: '福岡', 23: '唐津', 24: '大村'}


def load():
    races = []
    for p in sorted(glob.glob(os.path.join(DATA, 'K', 'K*.TXT'))):
        _, rc = read_k(p)
        races += rc
    rc = pd.DataFrame(races)
    rc = rc[rc['tri'].astype(str).str.fullmatch(r'[1-6]-[1-6]-[1-6]')]
    rc = rc[pd.to_numeric(rc['tri_pay'], errors='coerce') > 0].copy()
    rc['tri_pay'] = rc['tri_pay'].astype(float)
    rc['year'] = rc['date'].astype(str).str[:4]
    return rc


def table(rc, keys=None):
    combos = [f'{a}-{b}-{c}' for a in range(1, 7) for b in range(1, 7)
              for c in range(1, 7) if len({a, b, c}) == 3]
    groups = rc.groupby(keys) if keys else [((), rc)]
    out = []
    for k, g in groups:
        n = len(g)
        s = g.groupby('tri')['tri_pay'].agg(['count', 'mean', 'median', 'sum'])
        for c in combos:
            cnt = int(s['count'].get(c, 0))
            total = float(s['sum'].get(c, 0.0))
            row = dict(combo=c, races=n, hits=cnt,
                       hit_pct=round(cnt / n * 100, 2) if n else None,
                       avg_pay=round(float(s['mean'].get(c, 0)), 0) if cnt else None,
                       median_pay=round(float(s['median'].get(c, 0)), 0) if cnt else None,
                       roi_pct=round(total / (n * 100) * 100, 1) if n else None)
            if keys:
                row.update(dict(zip(keys if isinstance(keys, list) else [keys],
                                    k if isinstance(k, tuple) else (k,))))
            out.append(row)
    return pd.DataFrame(out)


def main():
    rc = load()
    os.makedirs(OUT, exist_ok=True)
    print('レース数', len(rc), rc['date'].min(), '〜', rc['date'].max())
    o = table(rc).sort_values('hits', ascending=False)
    o.to_csv(os.path.join(OUT, 'combo_overall.csv'), index=False)
    y = table(rc, ['year'])
    y.to_csv(os.path.join(OUT, 'combo_by_year.csv'), index=False)
    v = table(rc, ['venue'])
    v['venue_name'] = v['venue'].map(VENUES)
    v.to_csv(os.path.join(OUT, 'combo_by_venue.csv'), index=False)
    rc['head'] = rc['tri'].str[0]
    h = (rc.groupby(['venue', 'head']).size() / rc.groupby('venue').size() * 100).round(1)
    h = h.unstack().reset_index()
    h['venue_name'] = h['venue'].map(VENUES)
    h.to_csv(os.path.join(OUT, 'head_by_venue.csv'), index=False)
    with open(os.path.join(OUT, 'combo_meta.txt'), 'w', encoding='utf-8') as f:
        f.write(f"races={len(rc)} from={rc['date'].min()} to={rc['date'].max()}\n")


if __name__ == '__main__':
    main()
