"""「チャッピー」4点・資金配分つき通知（統合予想とは別系統）。

ユーザー指示（2026-12-01）：チャッピー様の判断ルール（reasoned-four）の4点を、締切前のオッズで確認し、
1レースの予算を「払戻をそろえる」配り方（1÷オッズの比率、100円単位）で割り振って通知する。

- 統合予想（consensus）の判定・通知・成績には一切影響しない（例外はすべてここで止める）。
- 1レース1回。重複防止キー chappy4-v1-日付-場-R。送信失敗のときだけ、締切2分前まで同じ文面を送り直す。
- 記録：logs/chappy_notify_日付.csv（判定と送信）、logs/chappy_bets_日付.csv（通知した買い目と金額）、
        logs/chappy_daily.csv（日ごとの成績。同じ4点を均等に買った場合も並べる）。
- 送るレースの範囲：環境変数 CHAPPY_SCOPE
    all（初期値）… 判断ルールが4点を出したレースすべて
    edge        … 4点のAI確率の合計 ÷ オッズから見た確率の合計 が CHAPPY_MIN_EDGE（初期値1.0）以上のレースだけ（CHAPPY_MIN_AI を入れると、4点のAI確率の合計がその値以上も条件に足す）
                  （2026-12-01 10:45 からの本番設定）
    ratio       … 4点すべての想定払戻が予算の CHAPPY_MIN_RATIO 倍（初期値1.2）以上のレースだけ
- 予算：環境変数 CHAPPY_BUDGET（初期値400円）
- 動かすかどうか：環境変数 CHAPPY_ENABLED=1 のときだけ（predict.yml で設定）
- 検証中の配り方。儲かることを約束する書き方はしない。
"""
import csv
import glob
import json
import math
import os

VERSION = 'chappy4-v1'
TITLE = '【チャッピー】4点'
NOTIFY_COLS = ['key', 'hd', 'jcd', 'venue', 'rno', 'deadline', 'decided_at', 'odds_at',
               'remain_decided', 'scope', 'picks', 'odds', 'amounts', 'payouts',
               'status', 'reason', 'send_end', 'http', 'error', 'title', 'body']
BET_COLS = ['key', 'hd', 'jcd', 'venue', 'rno', 'pick', 'odds', 'amount', 'equal_amount']
FINAL = {'受付成功', '結果不明', '締切により中止', '送らない'}


def enabled():
    """本番（predict.yml で CHAPPY_ENABLED=1）のときだけ動く。テストや手動実行では動かない。"""
    return os.environ.get('CHAPPY_ENABLED', '') == '1'


def budget():
    try:
        b = int(os.environ.get('CHAPPY_BUDGET', '400'))
    except ValueError:
        b = 400
    return max(100, b // 100 * 100)


def scope():
    s = os.environ.get('CHAPPY_SCOPE', 'all').strip().lower()
    return s if s in ('all', 'ratio', 'edge') else 'all'


def points():
    """買う点数（CHAPPY_POINTS、初期値4）"""
    try:
        return max(1, int(os.environ.get('CHAPPY_POINTS', '4')))
    except ValueError:
        return 4


def min_ai():
    """4点のAI確率の合計の下限（CHAPPY_MIN_AI、0.10 = 10%）。0なら使わない"""
    try:
        return float(os.environ.get('CHAPPY_MIN_AI', '0'))
    except ValueError:
        return 0.0


def min_edge():
    try:
        return float(os.environ.get('CHAPPY_MIN_EDGE', '1.0'))
    except ValueError:
        return 1.0


def edge(picks, odds, probs):
    """4点のAI確率の合計 ÷ オッズから見た確率（1÷オッズ）の合計。1以上ならオッズが割安。"""
    if not probs:
        return None
    try:
        ai = sum(float(probs.get(p, 0) or 0) for p in picks)
    except (TypeError, ValueError):
        return None
    market = sum(1.0 / o for o in odds)
    return ai / market if market > 0 and ai > 0 else None


def min_ratio():
    try:
        return float(os.environ.get('CHAPPY_MIN_RATIO', '1.2'))
    except ValueError:
        return 1.2


def key(hd, jcd, rno):
    return f'{VERSION}-{hd}-{int(jcd):02d}-{int(rno):02d}'


def allocate(odds, total):
    """払戻をそろえる配り方：比率 1/オッズ、100円単位、最大剰余法。合計は必ず total。"""
    units = total // 100
    w = [1.0 / o for o in odds]
    s = sum(w)
    raw = [units * x / s for x in w]
    base = [int(math.floor(r)) for r in raw]
    left = units - sum(base)
    order = sorted(range(len(odds)), key=lambda i: (-(raw[i] - base[i]), odds[i]))
    for i in order[:left]:
        base[i] += 1
    return [b * 100 for b in base]


def build(reasoned, om, total=None, n=None):
    """記録済みの判断ルール4点と締切前のオッズ → (picks, odds, amounts, payouts) か (None, 理由)"""
    total = total or budget()
    if not reasoned or not reasoned.get('eligible', True):
        return None, '判断ルールの記録なし'
    n = n or points()
    picks = list(reasoned.get('picks') or [])[:4]
    # 5点目以降は、判断ルールの並べ比べ（pair_comparison）の5位・6位…を足す（2026-12-03 ユーザー指示「6点まで」）
    for r in reasoned.get('pair_comparison') or []:
        if len(picks) >= n:
            break
        p = r.get('pick') if isinstance(r, dict) else None
        if p and p not in picks:
            picks.append(p)
    picks = picks[:n]
    if len(picks) < n:
        return None, f'判断ルールの{n}点がそろわない'
    odds = []
    for p in picks:
        try:
            o = float(om.get(p))
        except (TypeError, ValueError):
            return None, f'{p}のオッズが取れない'
        if not (o > 0) or math.isnan(o):
            return None, f'{p}のオッズが取れない'
        odds.append(o)
    amounts = allocate(odds, total)
    payouts = [round(a * o) for a, o in zip(amounts, odds)]   # 金額 × オッズ（倍）
    return (picks, odds, amounts, payouts), ''


def passes_scope(payouts, amounts, total, picks=None, odds=None, probs=None):
    sc = scope()
    if sc == 'all':
        return True, ''
    if sc == 'edge':
        e = edge(picks or [], odds or [], probs)
        if e is None:
            return False, 'AI確率が取れない'
        if e < min_edge():
            return False, f'AI確率÷オッズ確率 {e:.2f}（{min_edge():.1f}未満）'
        ai = sum(float((probs or {}).get(p, 0) or 0) for p in picks or [])
        if ai < min_ai():
            return False, f'4点のAI確率 {ai * 100:.1f}%（{min_ai() * 100:.0f}%未満）'
        return True, ''
    bought = [p for p, a in zip(payouts, amounts) if a > 0]
    if bought and min(bought) >= total * min_ratio():
        return True, ''
    return False, f'想定払戻の最小が予算の{min_ratio():.1f}倍未満'


def body(name, rno, dl, decided, odds_at, picks, odds, amounts, payouts, k, probs=None):
    lines = [f'締切 {dl:%H:%M}（判定 {decided:%H:%M}・オッズ取得 {odds_at:%H:%M}）',
             f'方式：チャッピー判断ルール{len(picks)}点・払戻そろえ配分（検証中）']
    e = edge(picks, odds, probs)
    if e is not None:
        ai = sum(float(probs.get(p, 0) or 0) for p in picks)
        lines.append(f'{len(picks)}点のAI確率 {ai * 100:.1f}%／オッズから見た確率 {sum(1 / o for o in odds) * 100:.1f}%（比 {e:.2f}）')
    for p, o, a, y in zip(picks, odds, amounts, payouts):
        if a > 0:
            lines.append(f'{p}  {o:.1f}倍  {a}円  想定払戻{y:,}円')
        else:
            lines.append(f'{p}  {o:.1f}倍  0円（買わない）')
    bought = [y for y, a in zip(payouts, amounts) if a > 0]
    lines.append(f'合計 {sum(amounts)}円／想定払戻 {min(bought):,}〜{max(bought):,}円')
    lines.append('※オッズは判定時点の値。締切までに変わります。回収を約束するものではありません。')
    lines.append(f'通知ID: {k}')
    return '\n'.join(lines)


def _path(logs, kind, hd):
    return os.path.join(logs, f'chappy_{kind}_{hd}.csv')


def _rows(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def _append(path, cols, rows):
    new = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, '') for c in cols})


def state(logs, hd, k):
    """そのレースの最新の状態（無ければ ''）"""
    st = ''
    for r in _rows(_path(logs, 'notify', hd)):
        if r.get('key') == k:
            st = r.get('status', '')
    return st


def run(logs, hd, jcd, rno, name, dl, decided, odds_at, reasoned, om,
        send_notify, remain, safe_min, probs=None):
    """統合予想の判定と同じ回に1回だけ呼ぶ。例外は外に出さない。"""
    if not enabled():
        return
    try:
        k = key(hd, jcd, rno)
        if state(logs, hd, k):
            return
        total = budget()
        base = dict(key=k, hd=hd, jcd=jcd, venue=name, rno=rno, deadline=f'{dl:%H:%M}',
                    decided_at=f'{decided:%H:%M:%S}', odds_at=f'{odds_at:%H:%M:%S}',
                    remain_decided=round(remain(dl), 2), scope=scope())
        built, why = build(reasoned, om, total)
        if built is None:
            _append(_path(logs, 'notify', hd), NOTIFY_COLS, [dict(base, status='送らない', reason=why)])
            return
        picks, odds, amounts, payouts = built
        rec = dict(base, picks=' '.join(picks), odds=' '.join(f'{o:g}' for o in odds),
                   amounts=' '.join(map(str, amounts)), payouts=' '.join(map(str, payouts)))
        # レースを選ぶ条件は、いつも判断ルールの上位4点で見る（6点で見ると成績が悪かったため）
        if len(picks) != 4:
            b4, _ = build(reasoned, om, total, n=4)
            ok, why = passes_scope(b4[3], b4[2], total, b4[0], b4[1], probs) if b4 else (False, '上位4点がそろわない')
        else:
            ok, why = passes_scope(payouts, amounts, total, picks, odds, probs)
        if not ok:
            _append(_path(logs, 'notify', hd), NOTIFY_COLS, [dict(rec, status='送らない', reason=why)])
            return
        title = f'【チャッピー】{len(picks)}点 {name}{rno}R'
        text = body(name, rno, dl, decided, odds_at, picks, odds, amounts, payouts, k, probs)
        e = edge(picks, odds, probs)
        if e is not None:
            rec['reason'] = f'AI確率÷オッズ確率 {e:.2f}'
        _send(logs, hd, dict(rec, title=title, body=text), picks, odds, amounts,
              dl, send_notify, remain, safe_min)
    except Exception as e:  # 統合予想を止めない
        print('チャッピー通知でエラー', type(e).__name__, e)


def _send(logs, hd, rec, picks, odds, amounts, dl, send_notify, remain, safe_min):
    if remain(dl) < safe_min:
        _append(_path(logs, 'notify', hd), NOTIFY_COLS,
                [dict(rec, status='締切により中止', reason=f'締切まで{safe_min}分未満')])
        return
    if os.environ.get('CHAPPY_NOTIFY', '1') == '0':
        # 2026-12-05〜 ユーザー指示：チャッピーは通知を止めて記録だけ（ベンターと比べるため成績は残す）
        out = dict(status='記録だけ', error='通知停止（ベンターに切り替え）')
    else:
        out = send_notify(rec['title'], rec['body'], notification_id=rec['key'], deadline=dl)
    from common import now_jst
    rec = dict(rec, status=out.get('status', ''), http=out.get('http', ''),
               error=out.get('error', ''), send_end=f'{now_jst():%H:%M:%S}',
               reason='送信失敗（締切2分前まで送り直す）' if out.get('status') == '送信失敗'
               else rec.get('reason', ''))
    _append(_path(logs, 'notify', hd), NOTIFY_COLS, [rec])
    if out.get('status') in ('受付成功', '記録だけ'):
        _append(_path(logs, 'bets', hd), BET_COLS,
                [dict(key=rec['key'], hd=hd, jcd=rec['jcd'], venue=rec['venue'], rno=rec['rno'],
                      pick=p, odds=o, amount=a, equal_amount=100)
                 for p, o, a in zip(picks, odds, amounts)])


def retry_failed(logs, hd, deadlines, send_notify, remain, safe_min):
    """送信失敗のまま終わっていないレースを、同じ文面で送り直す。deadlines: {(jcd, rno): dl}"""
    if not enabled():
        return
    try:
        latest = {}
        for r in _rows(_path(logs, 'notify', hd)):
            latest[r['key']] = r
        for k, r in latest.items():
            if r.get('status') != '送信失敗':
                continue
            dl = deadlines.get((int(r['jcd']), int(r['rno'])))
            if dl is None:
                continue
            picks = r['picks'].split()
            odds = [float(x) for x in r['odds'].split()]
            amounts = [int(x) for x in r['amounts'].split()]
            _send(logs, hd, dict(r), picks, odds, amounts, dl, send_notify, remain, safe_min)
    except Exception as e:
        print('チャッピー通知の再送でエラー', type(e).__name__, e)


def _results(logs, hd):
    out = {}
    p = os.path.join(logs, f'results_{hd}.csv')
    for r in _rows(p):
        try:
            pays = json.loads(r.get('tri_payouts') or '{}')
        except ValueError:
            pays = {}
        if not pays and r.get('tri') and r.get('tri_pay'):
            try:
                pays = {r['tri']: float(r['tri_pay'])}
            except ValueError:
                pays = {}
        refund = (r.get('refund_boats') or '').split()
        out[(str(int(float(r['jcd']))), str(int(float(r['rno']))))] = dict(
            tri=r.get('tri', ''), pays=pays, refund=refund, status=r.get('race_status', ''))
    return out


def update_daily(logs):
    """chappy_bets と結果から日ごとの成績を作り直す（払戻そろえ と 均等の両方）。"""
    try:
        rows = []
        for p in sorted(glob.glob(os.path.join(logs, 'chappy_bets_*.csv'))):
            hd = os.path.basename(p)[len('chappy_bets_'):-4]
            res = _results(logs, hd)
            day = dict(日付=f'{hd[:4]}/{hd[4:6]}/{hd[6:]}', 通知レース=0, 結果待ち=0,
                       投資=0, 払戻=0, 的中レース=0, 均等の投資=0, 均等の払戻=0, 均等の的中レース=0)
            by = {}
            for b in _rows(p):
                by.setdefault((b['jcd'], b['rno']), []).append(b)
            for (j, r), bs in by.items():
                day['通知レース'] += 1
                x = res.get((str(int(float(j))), str(int(float(r)))))
                if not x or not (x['pays'] or x['refund']):
                    day['結果待ち'] += 1
                    continue
                hit = hit_eq = False
                for b in bs:
                    a, e = int(b['amount']), int(b['equal_amount'])
                    boats = b['pick'].split('-')
                    refund = any(v in x['refund'] for v in boats)
                    pay = 100 if refund else float(x['pays'].get(b['pick'], 0))
                    day['投資'] += a
                    day['均等の投資'] += e
                    day['払戻'] += a / 100 * pay
                    day['均等の払戻'] += e / 100 * pay
                    hit |= a > 0 and pay > 0 and not refund
                    hit_eq |= pay > 0 and not refund
                day['的中レース'] += int(hit)
                day['均等の的中レース'] += int(hit_eq)
            rows.append(day)
        if not rows:
            return
        ci = cr = ei = er = 0
        for d in rows:
            ci += d['投資']; cr += d['払戻']; ei += d['均等の投資']; er += d['均等の払戻']
            d['払戻'] = round(d['払戻']); d['均等の払戻'] = round(d['均等の払戻'])
            d['回収率%'] = round(d['払戻'] / d['投資'] * 100, 1) if d['投資'] else ''
            d['均等の回収率%'] = round(d['均等の払戻'] / d['均等の投資'] * 100, 1) if d['均等の投資'] else ''
            d['累計収支'] = round(cr - ci)
            d['累計回収率%'] = round(cr / ci * 100, 1) if ci else ''
            d['均等の累計回収率%'] = round(er / ei * 100, 1) if ei else ''
        cols = ['日付', '通知レース', '結果待ち', '投資', '払戻', '回収率%', '的中レース', '累計収支',
                '累計回収率%', '均等の投資', '均等の払戻', '均等の回収率%', '均等の的中レース', '均等の累計回収率%']
        with open(os.path.join(logs, 'chappy_daily.csv'), 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for d in rows:
                w.writerow({c: d.get(c, '') for c in cols})
    except Exception as e:
        print('チャッピー成績の集計でエラー', type(e).__name__, e)
