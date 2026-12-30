"""Message presets and self-contained job snapshots. No network or UI dependencies."""
from collections import Counter
from contextlib import contextmanager
from datetime import date
import json
import re
import uuid


PREFIX = 'SparkMate:Preset:v1:'
FIRE_ID = 'builtin:fire'
_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]')
_MAX_BYTES = 1024 * 1024  # Bound malformed bridge requests, not the number of messages.
_INVALID = '任务的预设快照已损坏，请重新选择预设。'
_STALE = '预设已被修改或删除，请返回列表重新打开。'


@contextmanager
def _transaction(db):
    # Never commit or roll back unrelated changes owned by the caller.
    db.execute('SAVEPOINT sparkmate_preset')
    try:
        yield
        db.execute('RELEASE sparkmate_preset')
    except BaseException:
        if db.in_transaction:
            db.execute('ROLLBACK TO sparkmate_preset')
            db.execute('RELEASE sparkmate_preset')
        raise


def _has(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()


def _field(value, name, *, optional=False):
    if not isinstance(value, str) or _CONTROL.search(value):
        raise ValueError(f'{name}应为单行内容，不能包含控制字符。')
    value = value.strip()
    if not optional and not value:
        raise ValueError(f'{name}不能为空。')
    return value


def _items(items):
    if not isinstance(items, list) or not items:
        raise ValueError('请至少添加一条消息。')
    result = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('消息格式有误，请重新编辑。')
        if item.get('type') == 'text':
            text = _field(item.get('text'), '文字消息')
            if text == '[续火花]':
                raise ValueError('请从表情面板选择「续火花」，避免把文字当作原生表情发送。')
            result.append({'type': 'text', 'text': text})
        elif item.get('type') == 'sticker':
            key = _field(item.get('id'), '表情标识')
            name = _field(item.get('name'), '表情名称')
            group = _field(item.get('group', ''), '表情分组', optional=key == FIRE_ID)
            if key == FIRE_ID and name != '续火花':
                raise ValueError('续火花表情标识与名称不符，请重新选择。')
            # Only stable selectors are persisted. Images and catalog state stay in memory.
            result.append({'type': 'sticker', 'id': key, 'name': name, 'group': group})
        else:
            raise ValueError('不支持的消息类型。')
    return result


def _snapshot(preset):
    if not isinstance(preset, dict):
        raise ValueError('预设格式有误。')
    version = preset.get('version', 1)
    if type(version) is not int or version < 1:
        raise ValueError('无效的预设版本。')
    return {'id': _field(preset.get('id'), '预设标识'),
            'title': _field(preset.get('title'), '预设名称'),
            'items': _items(preset.get('items')), 'version': version}


def _pack(data):
    value = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    if len(value.encode('utf-8')) > _MAX_BYTES:
        raise ValueError('预设数据过大，请拆分后保存。')
    return value


def encode(preset):
    """Freeze the current content into jobs.msg, independent of later edits/deletion."""
    return PREFIX + _pack(_snapshot(preset))


def decode(msg):
    """Return None for legacy messages. Never send a broken snapshot as plain text."""
    if not isinstance(msg, str) or not msg.startswith(PREFIX):
        return None
    try:
        data = msg[len(PREFIX):]
        if len(data.encode('utf-8')) > _MAX_BYTES:
            raise ValueError(_INVALID)
        return _snapshot(json.loads(data))
    except (TypeError, ValueError, RecursionError):
        raise ValueError(_INVALID) from None


def _legacy(db):
    # Each alternative was a separate possible message, never a sequence to send together.
    yield '[续火花]'
    if _has(db, 'prefs'):
        row = db.execute("SELECT first,alt FROM prefs WHERE app='抖音'").fetchone()
        if row:
            yield row[0]
            if isinstance(row[1], str):
                yield from row[1].split('|')
    if _has(db, 'texts'):
        for body, in db.execute('SELECT body FROM texts'):
            yield body


def init(db):
    """Initialize once. Removing the final preset does not re-import old defaults."""
    with _transaction(db):
        db.execute('''CREATE TABLE IF NOT EXISTS presets(
            id TEXT PRIMARY KEY, title TEXT NOT NULL, items TEXT NOT NULL,
            version INTEGER NOT NULL, seq INTEGER NOT NULL)''')
        db.execute('CREATE TABLE IF NOT EXISTS preset_meta(key TEXT PRIMARY KEY)')
        if db.execute("SELECT 1 FROM preset_meta WHERE key='imported-v1'").fetchone():
            return
        seen = set()
        for body in _legacy(db):
            if not isinstance(body, str) or _CONTROL.search(body):
                continue
            body = body.strip()
            if not body or body in seen:
                continue
            seen.add(body)
            if body == '[续火花]':
                title = '只发火花'
                item = {'type': 'sticker', 'id': FIRE_ID, 'name': '续火花', 'group': ''}
            else:
                title = body[:24] + ('…' if len(body) > 24 else '')
                item = {'type': 'text', 'text': body}
            try:
                save(db, {'title': title, 'items': [item]})
            except ValueError:
                # Skip malformed/oversized legacy rows without changing their original storage.
                continue
        db.execute("INSERT INTO preset_meta VALUES('imported-v1')")


def _links(db):
    if not _has(db, 'jobs'):
        return
    for job, msg in db.execute("SELECT id,msg FROM jobs WHERE app='抖音' AND msg LIKE ?", (PREFIX + '%',)):
        try:
            snapshot = decode(msg)
        except ValueError:
            continue  # A damaged task must not block access to the rest of the library.
        if snapshot:
            yield snapshot['id'], job, msg


def list_all(db):
    usage = Counter(key for key, _, _ in _links(db))
    rows = db.execute('SELECT id,title,items,version FROM presets ORDER BY seq DESC,id')
    return [{'id': key, 'title': title, 'items': json.loads(items), 'usage': usage[key],
             'version': version} for key, title, items, version in rows]


def _sync(db, key, message):
    has_states = _has(db, 'states')
    today = date.today().isoformat()
    for owner, job, old in list(_links(db)):
        if owner != key:
            continue
        if has_states and db.execute(
            "SELECT 1 FROM states WHERE id=? AND day=? AND s IN ('排队中','执行中')", (job, today)
        ).fetchone():
            raise ValueError('关联任务正在排队或执行，请稍后再同步。')
        result = db.execute("UPDATE jobs SET msg=? WHERE id=? AND app='抖音' AND msg=?", (message, job, old))
        if result.rowcount != 1:
            raise ValueError('关联任务已变化，请刷新后重试。')


def save(db, payload):
    if not isinstance(payload, dict) or type(payload.get('sync', False)) is not bool:
        raise ValueError('预设参数有误。')
    key = payload.get('id')
    new = key is None or key == ''
    key = uuid.uuid4().hex if new else _field(key, '预设标识')
    with _transaction(db):
        version = 1
        if not new:
            current = db.execute('SELECT version FROM presets WHERE id=?', (key,)).fetchone()
            expected = payload.get('version')
            if current is None or (expected is not None and
                                   (type(expected) is not int or expected != current[0])):
                raise ValueError(_STALE)
            version = current[0] + 1
        snapshot = _snapshot({**payload, 'id': key, 'version': version})
        message = PREFIX + _pack(snapshot)
        seq = db.execute('SELECT COALESCE(MAX(seq),0) + 1 FROM presets').fetchone()[0]
        db.execute('''INSERT INTO presets(id,title,items,version,seq) VALUES(?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET title=excluded.title,items=excluded.items,
            version=excluded.version,seq=excluded.seq''',
                   (key, snapshot['title'], _pack(snapshot['items']), version, seq))
        if not new and payload.get('sync') is True:
            _sync(db, key, message)
    return key


def delete(db, id):
    """Only remove the library entry. Scheduled jobs still carry their own content."""
    with _transaction(db):
        if db.execute('DELETE FROM presets WHERE id=?', (_field(id, '预设标识'),)).rowcount != 1:
            raise ValueError(_STALE)
