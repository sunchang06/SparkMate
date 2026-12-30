"""Per-account, current-Windows-user cache for previously displayed conversations.

SQLite receives opaque lookup keys, retention timestamps and a DPAPI blob only.
The original conversation remains authoritative. An unavailable cache is empty.
"""
from contextlib import contextmanager
import ctypes as C
from datetime import datetime
from hashlib import sha256
import json
import os
import re
import time


LIMIT = 200
MAX_AGE = 30 * 24 * 60 * 60
_PNG = re.compile(r'data:image/png;base64,[a-zA-Z0-9+/]+=*')
_KINDS = ('text', 'sticker', 'photo', 'other')


class _Blob(C.Structure):
    _fields_ = [('size', C.c_uint32), ('ptr', C.c_void_p)]


def _dpapi(value, entropy, decrypt=False):
    if os.name != 'nt':
        raise OSError('Windows DPAPI unavailable')
    crypt = C.WinDLL('crypt32.dll', use_last_error=True)
    kernel = C.WinDLL('kernel32.dll', use_last_error=True)
    process = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    ptr = C.POINTER(_Blob)
    process.argtypes = [ptr, C.c_void_p, ptr, C.c_void_p, C.c_void_p, C.c_uint32, ptr]
    process.restype = C.c_int
    kernel.LocalFree.argtypes = [C.c_void_p]
    kernel.LocalFree.restype = C.c_void_p
    raw, extra = C.create_string_buffer(value), C.create_string_buffer(entropy)
    source = _Blob(len(value), C.addressof(raw))
    context = _Blob(len(entropy), C.addressof(extra))
    output = _Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN. Never set CRYPTPROTECT_LOCAL_MACHINE.
        if not process(C.byref(source), None, C.byref(context), None, None, 1, C.byref(output)):
            raise OSError(C.get_last_error(), 'Windows DPAPI operation failed')
        if not output.ptr or not output.size:
            raise OSError('Windows DPAPI returned no data')
        return C.string_at(output.ptr, output.size)
    finally:
        if output.ptr:
            if decrypt:
                C.memset(output.ptr, 0, output.size)
            kernel.LocalFree(output.ptr)
        C.memset(raw, 0, len(value))


@contextmanager
def _transaction(db):
    db.execute('SAVEPOINT sparkmate_chat_cache')
    try:
        yield
    except BaseException:
        db.execute('ROLLBACK TO sparkmate_chat_cache')
        raise
    finally:
        db.execute('RELEASE sparkmate_chat_cache')


def _now(value):
    if value is None:
        return int(time.time())
    if isinstance(value, datetime):
        return int(value.timestamp())
    return int(value)


def _account(key):
    if not isinstance(key, str) or not key.strip():
        return None
    return sha256(b'SparkMate/account/v1\0' + key.encode('utf-8')).digest()


def _thread(key, name):
    account = _account(key)
    if not account or not isinstance(name, str) or not name.strip():
        return None
    return sha256(b'SparkMate/chat/v1\0' + account + name.encode('utf-8')).digest()


def init(db):
    with _transaction(db):
        db.execute("""CREATE TABLE IF NOT EXISTS chat_cache (
            thread BLOB PRIMARY KEY, account BLOB NOT NULL, updated INTEGER NOT NULL,
            expires INTEGER NOT NULL, payload BLOB NOT NULL)""")
        db.execute('CREATE INDEX IF NOT EXISTS chat_cache_expiry ON chat_cache(expires)')
        _prune(db, _now(None))


def _row(row):
    if not isinstance(row, dict) or not isinstance(row.get('mine'), bool):
        return None
    mid = row.get('id')
    if type(mid) is int:
        mid = str(mid)
    if not isinstance(mid, str) or not mid.strip() or mid == '0':
        return None
    item = {'id': mid, 'mine': row['mine']}
    for field in ('text', 'time'):
        item[field] = row.get(field) if isinstance(row.get(field), str) else ''
    if row.get('kind') in _KINDS:
        item['kind'] = row['kind']
    img = row.get('image')
    if isinstance(img, str) and _PNG.fullmatch(img):
        item['image'] = img
    return item


def _decode(thread, payload):
    if not isinstance(payload, bytes) or not payload:
        return []
    try:
        data = json.loads(_dpapi(payload, thread, decrypt=True).decode('utf-8'))
        if not isinstance(data, list) or len(data) > LIMIT:
            return []
        valid = []
        for stamp, value in data:
            item = _row(value)
            if item is not None and type(stamp) is int:
                valid.append((stamp, item))
        return valid
    except (OSError, ValueError, TypeError, RecursionError):
        return []


def _encode(thread, entries):
    plain = json.dumps(entries, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return _dpapi(plain, thread)


def _prune(db, now):
    # expires is the oldest message's capture time plus the retention period.
    # A new message must not extend the lifetime of the rest of a conversation.
    expired = db.execute('SELECT thread,updated,payload FROM chat_cache WHERE expires<=?', (now,)).fetchall()
    for thread, updated, payload in expired:
        keep = [] if updated <= now-MAX_AGE else [
            pair for pair in _decode(thread, payload) if pair[0] > now-MAX_AGE]
        if keep:
            try:
                data = _encode(thread, keep)
            except OSError:
                continue
            expiry = min(stamp for stamp,_ in keep)+MAX_AGE
            db.execute('UPDATE chat_cache SET expires=?,payload=? WHERE thread=?', (expiry,data,thread))
        else:
            db.execute('DELETE FROM chat_cache WHERE thread=?', (thread,))


def _read(db, thread, now):
    result = db.execute('SELECT updated,payload FROM chat_cache WHERE thread=?', (thread,)).fetchone()
    if not result:
        return None, []
    return result[0], [pair for pair in _decode(thread, result[1]) if pair[0]>now-MAX_AGE]


def _merge(old, incoming, stamp):
    entries = {row['id']:(when,row) for when,row in old}
    original = list(entries)
    order = dict.fromkeys(row['id'] for row in incoming)
    for row in incoming:
        mid = row['id']
        if mid in entries:
            when, prev = entries[mid]
            # A virtual row may be re-captured before its image or timestamp
            # mounts. Do not replace a populated field with a loading state.
            if prev['mine'] != row['mine']:
                continue
            for field in ('time','text','image','kind'):
                if not row.get(field) and prev.get(field):
                    row[field] = prev[field]
            entries[mid] = (when,row)
        else:
            entries[mid] = (stamp,row)
    # Native decimal server IDs are monotonically increasing. Sort them by
    # length/value, never through a JavaScript float or a fixed-width integer.
    if all(k.isascii() and k.isdecimal() for k in entries):
        ids = sorted(entries, key=lambda k:(len(k.lstrip('0')), k.lstrip('0')))
    else:
        # For opaque IDs use the next overlap as an anchor. An old page may
        # contain only the first few IDs of the already cached newer page.
        before, pending = {}, []
        known = set(original)
        for mid in order:
            if mid in known:
                before[mid] = pending
                pending = []
            else:
                pending.append(mid)
        ids = []
        for mid in original:
            ids.extend(before.get(mid, ()))
            ids.append(mid)
        ids.extend(pending)
    return [entries[mid] for mid in ids[-LIMIT:]]


def save(db, key, name, rows, now=None, *, removed=()):
    """Merge a capture, returning True only when an encrypted snapshot changes."""
    thread = _thread(key, name)
    if not thread:
        return False
    invalid = {i for i in removed if isinstance(i,str) and re.fullmatch(r'[1-9][0-9]{0,23}',i)}
    incoming = [item for row in rows or () if (item := _row(row)) is not None and item['id'] not in invalid]
    stamp = _now(now)
    with _transaction(db):
        _prune(db, stamp)
        if not incoming and not invalid:
            return False
        _, old = _read(db, thread, stamp)
        merged = _merge([pair for pair in old if pair[1]['id'] not in invalid], incoming, stamp)
        if merged == old:
            return False
        if not merged:
            db.execute('DELETE FROM chat_cache WHERE thread=?',(thread,))
            return True
        try:
            payload = _encode(thread, merged)
        except (OSError, UnicodeError):
            return False
        expiry = min(t for t,_ in merged)+MAX_AGE
        db.execute('INSERT OR REPLACE INTO chat_cache(thread,account,updated,expires,payload) VALUES(?,?,?,?,?)',
                   (thread, _account(key), stamp, expiry, payload))
    return True


def load(db, key, name, now=None):
    result = {'name':name,'updated':'','rows':[]}
    thread = _thread(key, name)
    if not thread:
        return result
    stamp = _now(now)
    with _transaction(db):
        _prune(db, stamp)
        updated, entries = _read(db, thread, stamp)
    if entries:
        result['updated'] = datetime.fromtimestamp(updated).strftime('%m-%d %H:%M:%S')
        result['rows'] = [row for _,row in entries]
    return result


def clear(db, key=None):
    """Delete this account only, or all chat caches if no key was supplied."""
    with _transaction(db):
        if key is None:
            return db.execute('DELETE FROM chat_cache').rowcount
        return db.execute('DELETE FROM chat_cache WHERE account=?', (_account(key),)).rowcount
