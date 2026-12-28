"""Portable workflow validation, profile storage and replay geometry."""
import copy
import json
import math
import os
from pathlib import Path
import random
import uuid
from datetime import datetime, timezone

KINDS = {'click', 'copy', 'cut', 'paste', 'clipboardWait', 'key', 'scroll'}
MODIFIERS = {'ctrl', 'shift', 'alt', 'cmd', 'alt_gr'}


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_take(data):
    if not isinstance(data, dict) or not isinstance(data.get('clicks'), list) or not data['clicks']:
        raise ValueError('No recorded steps in this file')
    for name in ('screenW', 'screenH'):
        if not number(data.get(name)) or data[name] <= 0:
            raise ValueError('Invalid recording screen size')
    previous = -1
    for step in data['clicks']:
        if not isinstance(step, dict) or (step.get('kind') or 'click') not in KINDS:
            raise ValueError('Unsupported step type')
        if not all(number(step.get(k)) for k in ('x', 'y', 't')) or step['t'] < previous:
            raise ValueError('Invalid step coordinates or order')
        previous = step['t']
        if step['t'] < 0:
            raise ValueError('Invalid step time')
        if step.get('targetBundleId') or data.get('platform') == 'darwin':
            raise ValueError('Record this workflow on Windows before playing it here')
        for key in ('dragEndX', 'dragEndY', 'endT'):
            if step.get(key) is not None and not number(step[key]):
                raise ValueError('Invalid drag')
        if (step.get('dragEndX') is None) != (step.get('dragEndY') is None):
            raise ValueError('Incomplete drag')
        if 'endT' in step and (not number(step['endT']) or step['endT'] < step['t']):
            raise ValueError('Invalid drag duration')
        previous = step.get('endT', step['t'])
        if step.get('button', 'left') not in ('left', 'right', 'middle'):
            raise ValueError('Unsupported mouse button')
        if step.get('markedArea') is not None and not isinstance(step['markedArea'], dict):
            raise ValueError('Invalid marked area')
        for area in (step.get('targetArea'), (step.get('markedArea') or {}).get('selection')):
            if area is not None and (not isinstance(area, dict) or not all(number(area.get(k)) for k in ('x', 'y', 'width', 'height'))
                                     or area['width'] <= 2 or area['height'] <= 2):
                raise ValueError('Invalid click area')
        if not isinstance(step.get('modifiers', []), list) or any(m not in MODIFIERS for m in step.get('modifiers', [])):
            raise ValueError('Invalid keyboard modifiers')
        if step.get('kind') == 'key':
            key = step.get('key', {})
            if not isinstance(key, dict) or not (isinstance(key.get('vk'), int) and 0 <= key['vk'] <= 255
                    or isinstance(key.get('char'), str) and len(key['char']) == 1
                    or isinstance(key.get('name'), str) and key['name'] in KEY_NAMES):
                raise ValueError('Invalid keyboard step')
        if step.get('kind') == 'scroll' and not all(number(step.get(k)) for k in ('dx', 'dy')):
            raise ValueError('Invalid scroll step')
    return data


KEY_NAMES = {'enter', 'tab', 'esc', 'space', 'backspace', 'delete', 'insert', 'home', 'end',
             'page_up', 'page_down', 'up', 'down', 'left', 'right', 'caps_lock', 'num_lock',
             'print_screen', 'pause', 'menu', *('f' + str(n) for n in range(1, 25))}


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    try:
        with temp.open('w', encoding='utf-8') as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class ProfileStore:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def path(self, profile_id):
        return self.folder / (str(uuid.UUID(profile_id)) + '.json')

    def save(self, name, take, model, profile_id=None):
        validate_take(take)
        if not name.strip():
            raise ValueError('Enter a profile name')
        profile_id = profile_id or str(uuid.uuid4())
        path = self.path(profile_id)
        created = datetime.now(timezone.utc).isoformat()
        if path.exists():
            created = json.loads(path.read_text(encoding='utf-8'))['createdAt']
        profile = dict(id=profile_id, name=name.strip(), createdAt=created,
                       take=copy.deepcopy(take), model=copy.deepcopy(model))
        atomic_json(path, profile)
        return profile

    def list(self):
        profiles, errors = [], []
        for path in self.folder.glob('*.json'):
            try:
                profile = json.loads(path.read_text(encoding='utf-8'))
                if self.path(profile['id']) != path or not isinstance(profile['name'], str):
                    raise ValueError('Invalid profile identity')
                validate_take(profile['take'])
                profiles.append(profile)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                errors.append(f'{path.name}: {exc}')
        return sorted(profiles, key=lambda p: p['name'].casefold()), errors

    def delete(self, profile_id):
        self.path(profile_id).unlink()


def landing(step, sx, sy, width, height, rigid=False, blocked=lambda x, y: False):
    area = (step.get('markedArea') or {}).get('selection')
    # Only explicitly marked regions allow random landing. Unknown controls use exact coordinates.
    if area and step.get('dragEndX') is None:
        left, top = max(1, area['x'] * sx), max(1, area['y'] * sy)
        right = min(width - 1, (area['x'] + area['width']) * sx)
        bottom = min(height - 1, (area['y'] + area['height']) * sy)
        if right - left <= 2 or bottom - top <= 2:
            raise ValueError('Marked area is outside the display')
        candidates = [((left + right) / 2, (top + bottom) / 2)]
        if not rigid:
            candidates = [(random.uniform(left + 1, right - 1), random.uniform(top + 1, bottom - 1)) for _ in range(6)] + candidates
        for point in candidates:
            if not blocked(*point):
                return point
        raise ValueError('Waymark covers the marked area; move the card')
    point = step['x'] * sx, step['y'] * sy
    if not (0 <= point[0] < width and 0 <= point[1] < height) or blocked(*point):
        raise ValueError('Target is outside the display or covered by Waymark')
    return point


def step_summary(step, index):
    kind = step.get('kind') or 'click'
    if kind == 'click':
        kind = 'Drag' if step.get('dragEndX') is not None else ('Area click' if step.get('markedArea') else 'Click')
        return f'{index}. {kind} ({step["x"]:.0f}, {step["y"]:.0f})'
    if kind == 'key':
        key = step['key']
        label = key.get('name') or key.get('char') or f'VK {key["vk"]}'
        return f'{index}. ' + '+'.join(step.get('modifiers', []) + [label])
    return f'{index}. ' + {'clipboardWait': 'Wait for the clipboard'}.get(kind, kind.capitalize())


MAX_FLOW_BYTES = 20 * 1024 * 1024


def decode_flow(data):
    if not isinstance(data, dict):
        raise ValueError('Not a Waymark flow file')
    if data.get('schema') == 'waymark-flow':
        if data.get('version') != 1:
            raise ValueError('This flow format needs a newer Waymark version')
        take, model = data.get('take'), data.get('model', {})
        name = data.get('name')
    elif 'take' in data:  # Existing saved profile JSON.
        take, model, name = data['take'], data.get('model', {}), data.get('name')
    else:  # Existing take JSON.
        take, model, name = data, {}, 'Imported flow'
    validate_take(take)
    if take.get('platform') not in ('win32', 'windows'):
        raise ValueError('This flow was recorded on another platform. Import it on its original platform.')
    if len(take['clicks']) > 50000:
        raise ValueError('Flow contains too many steps')
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError('Invalid flow name')
    validate_model(model)
    return name.strip(), copy.deepcopy(take), copy.deepcopy(model)


def validate_model(model):
    if not isinstance(model, dict):
        raise ValueError('Invalid motion settings')
    for key, value in model.items():
        if key in ('landingOffsetMean', 'landingOffsetStd'):
            if not isinstance(value, list) or len(value) != 2 or not all(number(v) for v in value):
                raise ValueError('Invalid motion settings')
        elif not number(value) or abs(value) > 1000000:
            raise ValueError('Invalid motion settings')


def flow_document(name, take, model, version):
    validate_take(take)
    validate_model(model)
    document = dict(schema='waymark-flow', version=1, name=name, take=copy.deepcopy(take),
                    model=copy.deepcopy(model), appVersion=version,
                    exportedAt=datetime.now(timezone.utc).isoformat())
    decode_flow(document)
    if len(json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False).encode('utf-8')) > MAX_FLOW_BYTES:
        raise ValueError('Flow file exceeds 20 MB')
    return document


def read_flow(path):
    path = Path(path)
    with path.open('rb') as stream:
        data = stream.read(MAX_FLOW_BYTES + 1)
    if len(data) > MAX_FLOW_BYTES:
        raise ValueError('Flow file exceeds 20 MB')
    return decode_flow(json.loads(data))
