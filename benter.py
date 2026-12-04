"""ベンター方式（記録だけ。通知も本番の買いもしない）。

ユーザー指示（2026-12-02 19:12）。香港のビル・ベンターの方法と、大阪の自動購入の例にならう。
1. AIの確率と、オッズから見た確率を混ぜる：
     混ぜた確率 ∝ AI確率^a × オッズ確率^b（レース内で合計1に直す）
   a, b は、過去のレースの結果に一番よく当てはまるように決める（対数尤度の最大化）。
   AIだけで割安を判断すると、AIが過大に見る大穴ばかり拾うため（チャッピー通知の反省）。
2. 混ぜた確率 × オッズ が BENTER_MIN_EV 以上の目だけを候補にする。
3. 賭け金はケリー基準の BENTER_KELLY（初期値 1/4）倍。1点は
     f = (p × オッズ − 1) ÷ (オッズ − 1)
   を資金 BENTER_BANKROLL（初期値 100,000円の仮想資金）に掛け、100円単位に切り捨てる。
   1レースの合計は資金の BENTER_RACE_CAP（初期値 5%）まで、1レース最大 BENTER_MAX_PICKS 点。
4. 記録：logs/benter_YYYYMMDD.csv（1点1行）、logs/benter_daily.csv（日ごとの成績）、
         logs/benter_params.json（a, b と推定に使ったレース数）。
"""
import csv
import glob
import json
import math
import os

COLS = ['hd', 'jcd', 'venue', 'rno', 'deadline', 'decided_at', 'a', 'b',
        'pick', 'odds', 'p_ai', 'p_mkt', 'p_blend', 'ev', 'kelly', 'amount']


def _f(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


def settings():
    return dict(min_ev=_f('BENTER_MIN_EV', '1.0'), kelly=_f('BENTER_KELLY', '0.25'),
                bankroll=_f('BENTER_BANKROLL', '100000'), race_cap=_f('BENTER_RACE_CAP', '0.05'),
                max_picks=int(_f('BENTER_MAX_PICKS', '5')),
                # 買い目は資金10万円の計算のまま、賭け金だけ何倍にするか（2026-12-04 ユーザー指示で3倍）
                mult=max(1, int(_f('BENTER_MULT', '1'))))


def market_probs(odds):
    inv = {c: 1.0 / float(o) for c, o in odds.items()
           if o is not None and _num(o) and float(o) > 0}
    s = sum(inv.values())
    return {c: v / s for c, v in inv.items()} if s > 0 else {}


def _num(x):
    try:
        return not math.isnan(float(x))
    except (TypeError, ValueError):
        return False


def blend(p_ai, odds, a, b):
    """混ぜた確率。オッズが無い目は除く。"""
    pm = market_probs(odds)
    out = {}
    for c, q in pm.items():
        p = float(p_ai.get(c, 0) or 0)
        if p <= 0:
            continue
        out[c] = math.exp(a * math.log(p) + b * math.log(q))
    s = sum(out.values())
    return {c: v / s for c, v in out.items()} if s > 0 else {}


def fit(records, grid=None):
    """records: [(p_ai, odds, 結果の目)] → (a, b, 1レースあたりの対数尤度)"""
    grid = grid or [x / 10 for x in range(0, 16)]
    rec = [(p, o, t) for p, o, t in records if t in o and _num(o.get(t))]
    if not rec:
        return 1.0, 0.0, None
    best = None
    for a in grid:
        for b in grid:
            if a == 0 and b == 0:
                continue
            ll = 0.0
            for p, o, t in rec:
                q = blend(p, o, a, b).get(t, 0)
                ll += math.log(max(q, 1e-9))
            ll /= len(rec)
            if best is None or ll > best[2]:
                best = (a, b, ll)
    return best


def choose(p_ai, odds, a, b, st=None):
    """混ぜた確率で期待値が基準以上の目を、ケリー基準で配分（100円単位）"""
    st = st or settings()
    pb = blend(p_ai, odds, a, b)
    pm = market_probs(odds)
    cands = []
    for c, p in pb.items():
        o = float(odds[c])
        ev = p * o
        if ev < st['min_ev'] or o <= 1:
            continue
        k = (p * o - 1) / (o - 1)
        if k <= 0:
            continue
        cands.append(dict(pick=c, odds=o, p_ai=float(p_ai.get(c, 0) or 0), p_mkt=pm.get(c, 0),
                          p_blend=p, ev=ev, kelly=k))
    cands.sort(key=lambda x: -x['ev'])
    cands = cands[:st['max_picks']]
    cap = st['bankroll'] * st['race_cap']
    raw = [st['bankroll'] * st['kelly'] * x['kelly'] for x in cands]
    tot = sum(raw)
    scale = min(1.0, cap / tot) if tot > 0 else 0
    out = []
    for x, r in zip(cands, raw):
        amt = int(r * scale // 100 * 100)
        if amt >= 100:
            out.append(dict(x, amount=amt * int(st.get('mult', 1))))
    return out


# ---------- 記録と推定 ----------

def _markets(logs, hd):
    """その日の、締切前の確定済み記録（レースごとに最初の1件）"""
    p = os.path.join(logs, f'market_{hd}.jsonl')
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, encoding='utf-8') as f:
        for line in f:
            try:
                x = json.loads(line)
            except ValueError:
                continue
            k = (int(x.get('jcd', 0)), int(x.get('rno', 0)))
            if k in out or not x.get('asof_verified') or not x.get('complete_market'):
                continue
            if x.get('probabilities') and x.get('odds'):
                out[k] = x
    return out


def _results(logs, hd):
    p = os.path.join(logs, f'results_{hd}.csv')
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            t = r.get('tri', '')
            if len(t) == 5 and t[1] == '-' and t[3] == '-':
                try:
                    out[(int(float(r['jcd'])), int(float(r['rno'])))] = (t, float(r.get('tri_pay') or 0))
                except ValueError:
                    pass
    return out


def days(logs):
    return sorted(os.path.basename(p)[7:15] for p in glob.glob(os.path.join(logs, 'market_*.jsonl')))


def training(logs, before):
    rec = []
    for hd in days(logs):
        if hd >= before:
            continue
        m, r = _markets(logs, hd), _results(logs, hd)
        for k, x in m.items():
            if k in r:
                rec.append((x['probabilities'], x['odds'], r[k][0]))
    return rec


def params(logs, hd):
    """その日に使う a, b（前日までの記録で1日1回だけ推定し、logs/benter_params.json に置く）"""
    path = os.path.join(logs, 'benter_params.json')
    try:
        with open(path, encoding='utf-8') as f:
            cur = json.load(f)
        if cur.get('for') == hd:
            return cur['a'], cur['b']
    except (OSError, ValueError, KeyError):
        pass
    rec = training(logs, hd)
    if len(rec) < 100:
        a, b, ll = 1.0, 0.0, None
    else:
        a, b, ll = fit(rec)
    out = {'for': hd, 'a': a, 'b': b, 'races': len(rec), 'loglik': ll}
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    return a, b


def enabled():
    return os.environ.get('BENTER_ENABLED', '') == '1'


def run(logs, hd, jcd, rno, name, dl, decided, probs, om,
        send_notify=None, remain=None, safe_min=2):
    """予想の判定と同じ回に呼ぶ。同じレースは1回だけ。例外は外に出さない。
    BENTER_NOTIFY=1 なら買い目があるレースを通知する（2026-12-05〜 ユーザー指示）。"""
    if not enabled():
        return
    try:
        path = os.path.join(logs, f'benter_{hd}.csv')
        if os.path.exists(path):
            with open(path, encoding='utf-8', newline='') as f:
                if any(int(r['jcd']) == int(jcd) and int(r['rno']) == int(rno)
                       for r in csv.DictReader(f)):
                    return
        if not probs or not om:
            return
        a, b = params(logs, hd)
        picks = choose(probs, om, a, b)
        base = dict(hd=hd, jcd=jcd, venue=name, rno=rno, deadline=f'{dl:%H:%M}',
                    decided_at=f'{decided:%H:%M:%S}', a=a, b=b)
        rows = [dict(base, **{k: (round(v, 5) if isinstance(v, float) else v) for k, v in x.items()})
                for x in picks] or [dict(base, pick='', amount=0)]   # 買わないレースも1行残す
        new = not os.path.exists(path)
        with open(path, 'a', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            if new:
                w.writeheader()
            for r in rows:
                w.writerow({c: r.get(c, '') for c in COLS})
        if picks and notify_enabled() and send_notify and remain:
            k = key(hd, jcd, rno)
            rec = dict(key=k, hd=hd, jcd=jcd, venue=name, rno=rno, deadline=f'{dl:%H:%M}',
                       title=f'【ベンター】{len(picks)}点 {name}{rno}R',
                       body=body(name, rno, dl, decided, picks, a, b, k))
            _send(logs, hd, rec, dl, send_notify, remain, safe_min)
    except Exception as e:
        print('ベンター方式の記録でエラー', type(e).__name__, e)


NOTIFY_COLS = ['key', 'hd', 'jcd', 'venue', 'rno', 'deadline', 'status', 'http', 'error',
               'send_end', 'title', 'body']


def notify_enabled():
    return os.environ.get('BENTER_NOTIFY', '') == '1'


def key(hd, jcd, rno):
    return f'benter-v1-{hd}-{int(jcd):02d}-{int(rno):02d}'


def body(name, rno, dl, decided, picks, a, b, k):
    lines = [f'締切 {dl:%H:%M}（判定 {decided:%H:%M}）',
             f'方式：ベンター（AI確率{a:g}×オッズ確率{b:g}で混合・1/4ケリー・資金10万円×{settings()["mult"]}倍）']
    for x in picks:
        lines.append(f"{x['pick']}  {x['odds']:.1f}倍  {x['amount']}円  "
                     f"想定払戻{int(x['amount'] * x['odds']):,}円（確率{x['p_blend'] * 100:.1f}%・期待値{x['ev']:.2f}）")
    lines.append(f"合計 {sum(x['amount'] for x in picks):,}円")
    lines.append('※オッズは判定時点の値。締切までに変わります。回収を約束するものではありません。')
    lines.append(f'通知ID: {k}')
    return '\n'.join(lines)


def _npath(logs, hd):
    return os.path.join(logs, f'benter_notify_{hd}.csv')


def _send(logs, hd, rec, dl, send_notify, remain, safe_min):
    from common import now_jst
    if remain(dl) < safe_min:
        out = dict(status='締切により中止')
    else:
        out = send_notify(rec['title'], rec['body'], notification_id=rec['key'], deadline=dl) or {}
    path = _npath(logs, hd)
    new = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=NOTIFY_COLS)
        if new:
            w.writeheader()
        w.writerow({c: v for c, v in dict(rec, status=out.get('status', ''), http=out.get('http', ''),
                                           error=out.get('error', ''),
                                           send_end=f'{now_jst():%H:%M:%S}').items() if c in NOTIFY_COLS})


def retry_failed(logs, hd, deadlines, send_notify, remain, safe_min):
    """送信失敗のまま終わったレースを、締切前まで同じ文面で送り直す。deadlines: {(jcd, rno): dl}"""
    if not notify_enabled():
        return
    try:
        path = _npath(logs, hd)
        if not os.path.exists(path):
            return
        latest = {}
        with open(path, encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                latest[r['key']] = r
        for r in latest.values():
            if r.get('status') != '送信失敗':
                continue
            dl = deadlines.get((int(r['jcd']), int(r['rno'])))
            if dl is not None and remain(dl) >= safe_min:
                _send(logs, hd, {c: r.get(c, '') for c in NOTIFY_COLS}, dl, send_notify, remain, safe_min)
    except Exception as e:
        print('ベンター通知の再送でエラー', type(e).__name__, e)


def update_daily(logs):
    try:
        rows, bank = [], None
        for p in sorted(glob.glob(os.path.join(logs, 'benter_2*.csv'))):
            hd = os.path.basename(p)[7:15]
            res = _results(logs, hd)
            d = dict(日付=f'{hd[:4]}/{hd[4:6]}/{hd[6:]}', 判定レース=0, 買ったレース=0, 点数=0,
                     結果待ち=0, 投資=0, 払戻=0, 的中レース=0)
            by = {}
            with open(p, encoding='utf-8', newline='') as f:
                for r in csv.DictReader(f):
                    by.setdefault((int(r['jcd']), int(r['rno'])), []).append(r)
            for k, bs in by.items():
                d['判定レース'] += 1
                bs = [b for b in bs if b.get('pick') and int(float(b.get('amount') or 0)) > 0]
                if not bs:
                    continue
                d['買ったレース'] += 1
                d['点数'] += len(bs)
                if k not in res:
                    d['結果待ち'] += 1
                    continue
                tri, pay = res[k]
                inv = sum(int(float(b['amount'])) for b in bs)
                ret = sum(int(float(b['amount'])) / 100 * pay for b in bs if b['pick'] == tri)
                d['投資'] += inv
                d['払戻'] += ret
                d['的中レース'] += int(ret > 0)
            d['払戻'] = round(d['払戻'])
            d['回収率%'] = round(d['払戻'] / d['投資'] * 100, 1) if d['投資'] else ''
            rows.append(d)
        if not rows:
            return
        ci = cr = 0
        for d in rows:
            ci += d['投資']; cr += d['払戻']
            d['累計収支'] = round(cr - ci)
            d['累計回収率%'] = round(cr / ci * 100, 1) if ci else ''
        cols = ['日付', '判定レース', '買ったレース', '点数', '結果待ち', '投資', '払戻', '回収率%',
                '的中レース', '累計収支', '累計回収率%']
        with open(os.path.join(logs, 'benter_daily.csv'), 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for d in rows:
                w.writerow({c: d.get(c, '') for c in cols})
    except Exception as e:
        print('ベンター方式の集計でエラー', type(e).__name__, e)
