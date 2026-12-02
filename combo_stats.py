"""決着した3連単の統計（成績ファイル2023-01〜、Actionsのキャッシュから読むだけ）。

出力（logs/stats/）：
  combo_overall.csv  … 3連単120通りそれぞれの出現回数・出現率・平均/中央値の配当・
                       毎レース100円買い続けた場合の回収率
  combo_by_year.csv  … 年ごと（安定しているかの確認）
  combo_by_venue.csv … 会場ごと
  head_by_venue.csv  … 会場ごとの1着の艇番の割合
  combo_by_venue_day.csv … 3連単120通り×会場×節の何日目
  in_by_day.csv      … 会場×節の何日目ごとの1コース1着率・1号艇1着率・平均配当・万舟率（2026-12-03 追加）
ユーザー指示（2026-12-01 09:30）。予想・通知には使わない。
"""
import os
import glob

import re
import unicodedata
import datetime as dt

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



def day_map(path):
    """成績ファイルから 会場→節の何日目 を読む（見出しの「第 N日」）"""
    out, venue = {}, None
    with open(path, encoding='cp932', errors='ignore') as f:
        for raw in f:
            line = unicodedata.normalize('NFKC', raw)
            m = re.match(r'^(\d{2})KBGN', line.strip())
            if m:
                venue = int(m.group(1))
                continue
            if venue is not None and venue not in out:
                m = re.search(r'第\s*(\d+)\s*日', line)
                if m:
                    out[venue] = int(m.group(1))
    return out


def in_by_day():
    recs = []
    for p in sorted(glob.glob(os.path.join(DATA, 'K', 'K*.TXT'))):
        rows, rc = read_k(p)
        days = day_map(p)
        win = {}
        for r in rows:
            if r.get('rank') == 1:
                win[(r['venue'], r['race'])] = (r.get('course'), r.get('boat'))
        for k, x in (rc.items() if isinstance(rc, dict) else ((None, x) for x in rc)):
            v, rno = x['venue'], x['race']
            t = str(x.get('tri', ''))
            if not re.fullmatch(r'[1-6]-[1-6]-[1-6]', t) or not (x.get('tri_pay') or 0) > 0:
                continue
            c, b = win.get((v, rno), (None, None))
            recs.append(dict(date=x['date'], venue=v, day=days.get(v), course1=int(c == 1) if c else None,
                             boat1=int(t[0] == '1'), pay=float(x['tri_pay']),
                             tri=t, tri_pay=float(x['tri_pay'])))
    d = pd.DataFrame(recs).dropna(subset=['day'])
    d['day'] = d['day'].astype(int)
    d['dt'] = pd.to_datetime(d['date'].astype(str))
    have = set(zip(d['venue'], d['dt'], d['day']))
    d['last'] = [(v, t + pd.Timedelta(days=1), n + 1) not in have for v, t, n in zip(d['venue'], d['dt'], d['day'])]
    d['label'] = d['day'].map(lambda n: '初日' if n == 1 else f'{n}日目')
    d.loc[d['last'] & (d['day'] >= 3), 'label'] = '最終日'
    d['man'] = (d['pay'] >= 10000).astype(int)
    g = d.groupby(['venue', 'label']).agg(races=('pay', 'size'), in_win=('course1', 'mean'),
                                          boat1_win=('boat1', 'mean'), avg_pay=('pay', 'mean'),
                                          man_rate=('man', 'mean')).reset_index()
    g2 = d.groupby(['label']).agg(races=('pay', 'size'), in_win=('course1', 'mean'),
                                  boat1_win=('boat1', 'mean'), avg_pay=('pay', 'mean'),
                                  man_rate=('man', 'mean')).reset_index()
    g2['venue'] = 0
    g = pd.concat([g2, g])
    for c in ('in_win', 'boat1_win', 'man_rate'):
        g[c] = (g[c] * 100).round(1)
    g['avg_pay'] = g['avg_pay'].round(0)
    g['venue_name'] = g['venue'].map(VENUES).fillna('全国')
    g.to_csv(os.path.join(OUT, 'in_by_day.csv'), index=False)
    # 3連単120通り × 会場 × 節の何日目（全国は venue=0）
    t = pd.concat([table(d, ['label']).assign(venue=0), table(d, ['venue', 'label'])])
    t['venue_name'] = t['venue'].map(VENUES).fillna('全国')
    t.to_csv(os.path.join(OUT, 'combo_by_venue_day.csv'), index=False)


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
    in_by_day()


if __name__ == '__main__':
    main()
