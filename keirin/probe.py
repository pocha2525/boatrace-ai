"""競輪データの取り方を確かめる（netkeirin）。2026-12-04 ユーザー指示「競輪やって」。

netkeirin の利用規約：私的利用の範囲・運営に支障を与えない（アクセスしすぎない）・商用利用しない。
→ 1回ごとに5秒あけ、確かめに要る最小限のページだけ読む。結果は logs/keirin_probe/ に保存。
"""
import json
import os
import re
import sys
import time

import requests

BASE = 'https://keirin.netkeiba.com'
UA = {'User-Agent': 'Mozilla/5.0 (personal research; low rate)'}
OUT = 'logs/keirin_probe'
WAIT = 5
log = []


def get(url, name):
    time.sleep(WAIT)
    try:
        r = requests.get(url, headers=UA, timeout=30)
    except requests.RequestException as e:
        log.append(dict(name=name, url=url, error=str(e)[:200]))
        return ''
    r.encoding = r.apparent_encoding or r.encoding
    text = r.text
    with open(os.path.join(OUT, name + '.html'), 'w', encoding='utf-8') as f:
        f.write(text)
    log.append(dict(name=name, url=url, status=r.status_code, bytes=len(text),
                    has_3rentan='3連単' in text, yen_amounts=len(re.findall(r'[0-9,]{3,}円', text)),
                    scripts=sorted(set(re.findall(r'(?:src|href)="([^"]*(?:api|json|ajax)[^"]*)"', text)))[:20]))
    return text


def main():
    os.makedirs(OUT, exist_ok=True)
    day = sys.argv[1] if len(sys.argv) > 1 else '20261203'
    lst = get(f'{BASE}/race/race_list/?kaisai_date={day}', f'race_list_{day}')
    pay = get(f'{BASE}/race/payback_list/?kaisai_date={day}', f'payback_list_{day}')
    ids = sorted(set(re.findall(r'race_id=(\d{12})', lst + pay)))
    links = sorted(set(re.findall(r'href="(/race/[a-z_]+/\?race_id=\d{12}[^"]*)"', lst + pay)))
    kinds = sorted({re.match(r'/race/([a-z_]+)/', l).group(1) for l in links})
    rid = ids[0] if ids else None
    # 画面の後から読み込む部分（API）
    first = re.search(r"_fstRaceid = '(\d{12})'", pay)
    api_list = get(f'{BASE}/race/api_race_list.html?pid=api_race_list&input=UTF-8&output=html&kaisai_date={day}&jyocd=&link_mode=',
                   f'api_race_list_{day}')
    if first:
        fr = first.group(1)
        get(f'{BASE}/race/payback_list/api_payback_result_v2.html?output=html&race_id={fr}&kaisai_date={day}&girls_flag=',
            f'api_payback_{fr}')
        rid = rid or fr
    ids2 = sorted(set(re.findall(r'race_id=(\d{12})', api_list)))
    kinds2 = sorted(set(re.findall(r'/race/([a-z_]+)/\?race_id=\d{12}', api_list)))
    ids = ids or ids2
    kinds = kinds or kinds2
    if rid:
        for k in (kinds2 or ['entry', 'odds', 'result'])[:6]:
            get(f'{BASE}/race/{k}/?race_id={rid}', f'{k}_{rid}')
    with open(os.path.join(OUT, 'summary.json'), 'w', encoding='utf-8') as f:
        json.dump(dict(day=day, race_ids=ids[:50], n_ids=len(ids), link_kinds=kinds, sample=rid, pages=log),
                  f, ensure_ascii=False, indent=1)
    print(json.dumps(dict(n_ids=len(ids), kinds=kinds, pages=[(p['name'], p.get('status'), p.get('bytes')) for p in log]),
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
