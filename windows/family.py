"""Who Loop is, what he says, and the brothers who write to him. Both apps read assets/family.json."""
from datetime import datetime
import json
import os
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
ASSETS = Path(os.environ.get('WAYMARK_ASSETS') or (HERE / 'assets' if getattr(sys, 'frozen', False) else HERE.parent / 'assets'))


def _load():
    try:
        return json.loads((ASSETS / 'family.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'loop': {'name': 'Loop', 'color': '#39c6c2', 'story': [], 'lines': {}}, 'crew': []}


STORY = _load()
LOOP, CREW = STORY['loop'], STORY['crew']


def _duration(seconds, compact=False):
    try:
        from time_saved import format_duration
    except ImportError:
        from windows.time_saved import format_duration
    return format_duration(seconds, compact)


def count(number, noun):
    return f'{number} {noun}' + ('' if number == 1 else 's')


def progress(brother, record):
    """How far the record is on the way to this brother's card, from 0 to 1."""
    value = record[{'runs': 'totalRuns', 'steps': 'totalSteps', 'saved': 'totalSavedSeconds'}[brother['metric']]]
    return min(1.0, value / brother['at'])


def condition(brother):
    if brother['metric'] == 'saved':
        return _duration(brother['at']) + ' saved'
    return f'{brother["at"]:,} ' + brother['metric'].rstrip('s') + ('' if brother['at'] == 1 else 's')


def line(mood, previous=None):
    lines = LOOP['lines'].get(mood, [])
    return random.choice([text for text in lines if text != previous] or lines or [''])


def unread(record):
    return [b for b in CREW if b['id'] in record['postcards'] and b['id'] not in record['postcardsRead']]


def day(stamp):
    """The local day of a stored UTC time."""
    try:
        return datetime.fromisoformat(stamp.replace('Z', '+00:00')).astimezone().date().isoformat()
    except ValueError:
        return stamp[:10]


def mail_fact(record):
    names = [b['name'] for b in unread(record)]
    if not names:
        return ''
    return f'A postcard from {names[0]}.' if len(names) == 1 else f'Postcards from {names[0]} and {len(names) - 1} more.'


def top_jobs(record, names):
    """Saved jobs by time saved, best first. Jobs that were deleted since are left out."""
    known = [(names[key], stats) for key, stats in record['jobs'].items() if key in names]
    return sorted(known, key=lambda job: (-job[1]['savedSeconds'], job[0]))


def letter(record, week, names):
    """Loop's weekly report, ready to paste. Every number comes from the record."""
    if not record['totalRuns'] and not record['totalSteps']:
        return 'Dear all,\n\nNothing to report yet. The shop is open and the clipboard is clean.\n\nLoop'
    lines = ['Dear all,', '']
    if week['runs'] or week['steps']:
        lines.append(f'This week I did {count(week["runs"], "run")} and {count(week["steps"], "step")}. '
                     f'That is {_duration(week["savedSeconds"])} of clicking nobody had to do.')
    else:
        lines.append('A quiet week. No runs, so I dusted the clipboard.')
    best = [job for job in top_jobs(record, names) if job[1]['runs'] or job[1]['steps']]
    if best:
        lines.append(f'The job I know best is "{best[0][0]}": {count(best[0][1]["runs"], "run")}, '
                     f'{_duration(best[0][1]["savedSeconds"])} saved.')
    lines.append(f'Since I moved out: {_duration(record["totalSavedSeconds"])} saved in {count(record["totalRuns"], "run")}.')
    cards = len(record['postcards'])
    lines += ['', 'The wall is still empty. Write soon.' if not cards else
              'All of you are on the wall now. It looks like home.' if cards >= len(CREW) else
              f'{count(cards, "postcard")} on the wall. There is room for more.', '', 'Loop']
    return '\n'.join(lines)
