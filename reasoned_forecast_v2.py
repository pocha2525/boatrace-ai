"""チャッピー判断ルール v2（2026-12-04 ユーザー指示「直前情報は全て反映」）

v1（reasoned_forecast.py）は監査用に固定されているので、そのまま残し、
v2 はその上に直前情報を足したものとして、チャッピー4点の通知だけに使う。

v1 からの変更
- スタート展示でフライング（F）の艇：v1 は ST を「なし」にし、1艇でも F だと
  そのレースの展示ST全体を捨てていた。v2 は F を 0.00（かなり早い）として順位に入れる。
- 直前情報の「調整」グループを追加：
    体重（軽い方が良い）・チルト（高い方が良い）・部品交換の数（少ない方が良い）・調整重量（少ない方が良い）

過去の記録 876 レース（11/28〜12/4）で並べ直した結果（判断ルールの4点を均等買い）
    v1     : 1着的中 41.8% / 4点的中 18.3% / 回収 65.7%
    v2     : 1着的中 41.6% / 4点的中 19.7% / 回収 81.0%
  日ごとのばらつきは大きいので、通知の成績で見直す。
"""
import copy
import hashlib
import threading
from pathlib import Path

import reasoned_forecast as v1

VERSION = 'reasoned-four-v2'
GROUPS = dict(copy.deepcopy(v1.GROUPS),
              prep=[('bf_wt', -1), ('bf_tilt', 1), ('bf_parts', -1), ('bf_adj', -1)])
_LOCK = threading.Lock()


def rules_id():
    h = hashlib.sha256()
    for name in ('reasoned_forecast.py', 'reasoned_forecast_v2.py'):
        h.update((Path(__file__).resolve().parent/name).read_bytes())
    return h.hexdigest()


def forecast(frame, observed_at):
    rows = frame.to_dict('records') if hasattr(frame, 'to_dict') else copy.deepcopy(list(frame))
    for r in rows:
        try:
            f = float(r.get('ex_f') or 0)
        except (TypeError, ValueError):
            f = 0
        if f == 1:
            r['ex_st'] = 0.0   # 展示F：かなり早いスタートとして扱う
            r['ex_f'] = 0
    with _LOCK:
        saved = v1.GROUPS
        v1.GROUPS = GROUPS
        try:
            result = v1.forecast(rows, observed_at)
        finally:
            v1.GROUPS = saved
    result['version'] = VERSION
    result['rules_id'] = rules_id()
    return result
