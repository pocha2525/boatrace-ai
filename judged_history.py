"""Refresh sheet decision history from saved records, without network or notifications."""
import csv
import datetime as dt
import io
import json
from pathlib import Path

from settlement import settle

FIELDS = ['日付', '締切', '会場', 'R', '判定', '朝の候補', '本命', '本命オッズ',
          '本命期待値', '2番手', '2番手オッズ', '2番手期待値', '結果', '払戻',
          '本命当たり', '当たり', '見送り理由']
PENDING = {'', '結果未取得', '3連単未確認', '未確定'}


def read(path):
    if not path.exists():
        return []
    with path.open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if r.get('hd') != 'hd' and r.get('日付') != '日付']


def key(row):
    return int(row['jcd']), int(row['rno'])


def run(logs, hd):
    logs = Path(logs)
    path = logs / 'judged_all.csv'
    old = read(path)
    history = {(r['日付'], r['会場'], str(r['R'])): r for r in old}
    day = dt.datetime.strptime(hd, '%Y%m%d').date()
    refreshed = []
    for date in (day - dt.timedelta(days=1), day):
        h, display = date.strftime('%Y%m%d'), date.strftime('%Y/%m/%d')
        notices = read(logs / f'notify_{h}.csv')
        if not notices:
            continue
        latest = {key(r): r for r in notices}
        morning = {key(r): r for r in read(logs / f'morning_{h}.csv')}
        outcomes = {key(r): r for r in read(logs / f'results_{h}.csv')}
        bought = {}
        for r in read(logs / f'{h}.csv'):
            if r.get('pick'):
                bought.setdefault(key(r), set()).add(r['pick'])
        # A morning-only row is explicitly provisional, never a final decision.
        for k, r in morning.items():
            if k not in latest:
                latest[k] = dict(r, status='朝候補・最終判断未記録', morning='○',
                                 odds='', evs='', reason='朝の暫定候補のみ。最終判断は未記録')
        for k, r in latest.items():
            picks, odds, evs = (r.get(c, '').split() for c in ('picks', 'odds', 'evs'))
            part = lambda values, i: values[i] if i < len(values) else ''
            status = r.get('status', '')
            received = status == '受付成功'
            got = bought.get(k, set()) if received else set()
            row = dict(zip(FIELDS, [''] * len(FIELDS)))
            row.update(日付=display, 締切=r.get('deadline', ''), 会場=r.get('venue', ''),
                       R=str(k[1]), 判定=(f'買い{len(got)}点' if got else '買い') if received else
                       '見送り' if status == '条件未達' else status,
                       朝の候補=r.get('morning', '') or ('○' if k in morning else ''),
                       本命=part(picks, 0), 本命オッズ=part(odds, 0), 本命期待値=part(evs, 0),
                       **{'2番手': part(picks, 1), '2番手オッズ': part(odds, 1),
                          '2番手期待値': part(evs, 1)},
                       結果='結果未取得', 本命当たり='-', 当たり='-',
                       見送り理由='' if received else r.get('reason', ''))
            result = outcomes.get(k, {})
            state, _, _, tri = settle(part(picks, 0), result)
            raw = result.get('tri_payouts') or '{}'
            try:
                payouts = json.loads(raw) if isinstance(raw, str) else raw
            except (ValueError, TypeError):
                payouts = {}
            if not isinstance(payouts, dict):
                payouts = {}
            if not payouts and result.get('tri') and result.get('tri_pay'):
                payouts = {result['tri']: int(float(result['tri_pay']))}
            if payouts:
                winners = set(payouts)
                row.update(結果='/'.join(payouts), 払戻='/'.join(str(v) for v in payouts.values()),
                           本命当たり='◎' if part(picks, 0) in winners else '×',
                           当たり=('本命◎' if part(picks, 0) in winners else
                                  '2番手◎' if part(picks, 1) in winners else '×') +
                                  ('（的中）' if winners.intersection(got) else ''))
                if not picks:
                    row['本命当たり'] = row['当たり'] = '-'
            elif state == 'refunded' and result.get('race_status') == 'cancelled':
                row['結果'] = '中止・返還'
            record_key = display, row['会場'], row['R']
            prior = history.get(record_key)
            if prior and row['結果'] in PENDING and prior.get('結果') not in PENDING:
                for column in ('結果', '払戻', '本命当たり', '当たり'):
                    row[column] = prior.get(column, '')
            history[record_key] = row
        refreshed.append(h)
    if not refreshed:
        return dict(status='no_saved_decisions', updated=False)
    refreshed_dates = {f'{h[:4]}/{h[4:6]}/{h[6:]}' for h in refreshed}
    rows = [r for r in old if r['日付'] not in refreshed_dates]
    rows += sorted((r for r in history.values() if r['日付'] in refreshed_dates),
                   key=lambda r: (r['日付'], r['締切'], r['会場'], int(r['R'])))
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\n')
    writer.writeheader()
    writer.writerows({c: r.get(c, '') for c in FIELDS} for r in rows)
    content = stream.getvalue()
    changed = not path.exists() or path.read_text(encoding='utf-8') != content
    if changed:
        path.write_text(content, encoding='utf-8')
    return dict(status='ok', updated=changed, days=refreshed, rows=len(rows))
