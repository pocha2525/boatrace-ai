"""締切時刻の読み取り：中止などでページが変わっても、別の時刻を締切と取り違えない"""
import os

import predict

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, '..', 'logs', 'samples', '20261127_racelist.html')


def row(times):
    return ('<table><tr><th>締切予定時刻</th>' + ''.join(f'<td>{t}</td>' for t in times)
            + '</tr></table>')


def test_real_sample_reads_twelve_times():
    html = open(SAMPLE, encoding='utf-8').read()
    d = predict.parse_deadlines(html, '20261127')
    assert len(d) == 12
    assert f'{d[1]:%H:%M}' == '10:45' and f'{d[12]:%H:%M}' == '15:55'


def test_missing_row_returns_empty():
    # 中止のお知らせなどで締切の行が無く、ページ内に他の時刻だけがある
    html = '<div>12:40</div><div>12:46</div>' * 12
    assert predict.parse_deadlines(html, '20261128') == {}


def test_too_few_times_returns_empty():
    assert predict.parse_deadlines(row(['15:00', '15:30']), '20261128') == {}


def test_unnatural_gap_returns_empty():
    t = [f'12:{m:02d}' for m in range(34, 34 + 6 * 12, 6)][:10] + ['13:34', '13:40']
    t = ['12:34', '12:40', '12:46', '12:52', '12:58', '13:04',
         '13:10', '13:16', '13:22', '13:28', '13:34', '13:40']
    assert predict.parse_deadlines(row(t), '20261128') == {}


def test_not_increasing_returns_empty():
    t = ['15:00', '15:30', '16:00', '15:50', '17:00', '17:30',
         '18:00', '18:30', '19:00', '19:30', '20:00', '20:30']
    assert predict.parse_deadlines(row(t), '20261128') == {}


def test_night_schedule_ok():
    t = ['15:13', '15:40', '16:06', '16:33', '17:00', '17:26',
         '17:52', '18:20', '18:48', '19:17', '19:47', '20:20']
    d = predict.parse_deadlines(row(t), '20261128')
    assert f'{d[7]:%H:%M}' == '17:52'
