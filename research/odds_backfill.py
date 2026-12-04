"""研究用：過去レースの3連単「確定オッズ」と結果を公式サイトから直接集める（中継は使わない）。

使い方: python research/odds_backfill.py 開始日 終了日 [同時数]
保存先: research/odds/odds_YYYYMMDD.jsonl（1行1レース。取得済みのレースは飛ばす）
本番の記録（logs/）には触れない。
"""
import json
import os
import sys
import time
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests
from bs4 import BeautifulSoup

import predict  # odds の並び・結果の読み方は本番と同じものを使う
from common import BR, UA, get

BUDGET = int(os.environ.get('ODDS_BUDGET', '2000'))   # 中継のページ数の上限（本番の分を残す）
USED = [0]

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'odds')
SESSION = requests.Session()


def fetch(url):
    if os.environ.get('RELAY_URL'):
        if USED[0] >= BUDGET:
            return None
        USED[0] += 1
        r = get(url, tries=4, direct_fallback=False)
        if r is None:
            return ''
        r.encoding = 'utf-8'
        return r.text
    for i in range(3):
        try:
            r = SESSION.get(url, headers=UA, timeout=20)
            if r.status_code == 200:
                r.encoding = 'utf-8'
                return r.text
            if r.status_code == 404:
                return ''
        except requests.RequestException:
            pass
        time.sleep(2 * (i + 1))
    return None


def odds_from(html):
    v = [td.get_text(strip=True) for td in BeautifulSoup(html, 'html.parser').select('td.oddsPoint')]
    m = {}
    if len(v) < 120:
        return m
    for i in range(1, 7):
        ot = [x for x in range(1, 7) if x != i]
        prs = [(s, t) for s in ot for t in ot if t != s]
        for r, (s, t) in enumerate(prs):
            try:
                m[f'{i}-{s}-{t}'] = float(v[r * 6 + i - 1])
            except ValueError:
                pass
    return m


def one(hd, jcd, rno):
    q = f'?rno={rno}&jcd={jcd:02d}&hd={hd}'
    res = fetch(f'{BR}raceresult{q}')
    if not res:
        return None
    pr = predict.parse_result(res)
    if not pr:
        return None
    oh = fetch(f'{BR}odds3t{q}')
    if not oh:
        return None
    om = odds_from(oh)
    if len(om) < 100:
        return None
    time.sleep(0.3)
    return dict(hd=hd, jcd=jcd, rno=rno, tri=pr[0], tri_pay=pr[1], odds=om)


def day(hd, workers):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f'odds_{hd}.jsonl')
    have = set()
    if os.path.exists(path):
        for line in open(path, encoding='utf-8'):
            x = json.loads(line)
            have.add((x['jcd'], x['rno']))
    idx = fetch(f'{BR}index?hd={hd}') or fetch(f'{BR}index?hd={hd}')
    if idx is None:
        print(hd, '開催一覧が取れない')
        return 0
    import re
    jcds = sorted({int(x) for x in re.findall(r'jcd=(\d{2})', idx)})
    jobs = [(hd, j, r) for j in jcds for r in range(1, 13) if (j, r) not in have]
    n = 0
    with ThreadPoolExecutor(workers) as ex, open(path, 'a', encoding='utf-8') as f:
        for x in ex.map(lambda a: one(*a), jobs):
            if x:
                f.write(json.dumps(x, ensure_ascii=False) + '\n')
                n += 1
    print(hd, '会場', len(jcds), '新規', n, '既存', len(have))
    return n


def auto(workers):
    """毎晩用：前日分を取り、残りの上限で、集めた中で一番古い日のさらに前へさかのぼる"""
    t0 = time.time()
    y = dt.date.today() - dt.timedelta(days=1)
    have = sorted(f[5:13] for f in os.listdir(OUT)) if os.path.isdir(OUT) else []
    todo = [y]
    d = dt.datetime.strptime(have[0], '%Y%m%d').date() if have else y
    while len(todo) < 60:
        d -= dt.timedelta(days=1)
        todo.append(d)
    for d in todo:
        if USED[0] >= BUDGET or time.time() - t0 > float(os.environ.get('MAX_SEC', '9e9')):
            break
        day(f'{d:%Y%m%d}', workers)
    print('使った中継ページ', USED[0])


if __name__ == '__main__':
    if sys.argv[1] == 'auto':
        auto(int(sys.argv[2]) if len(sys.argv) > 2 else 4)
        sys.exit(0)
    a = dt.datetime.strptime(sys.argv[1], '%Y%m%d').date()
    b = dt.datetime.strptime(sys.argv[2], '%Y%m%d').date()
    w = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    t0 = time.time()
    d = b
    while d >= a:   # 新しい日から
        day(f'{d:%Y%m%d}', w)
        d -= dt.timedelta(days=1)
        if USED[0] >= BUDGET:
            print('中継の上限に達したので終了', USED[0])
            break
        if time.time() - t0 > float(os.environ.get('MAX_SEC', '9e9')):
            print('時間切れで終了')
            break
