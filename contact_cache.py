"""Local, account-scoped contact snapshots. Never serialize a chat row wholesale."""

import base64
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import math
import re
import sqlite3
import time
import zlib

from friends import Friends
from streak_status import recovery_label


VERSION = 1
_MAX_PNG = 49152
_MAX_JSON = 32 * 1024 * 1024

# Embedded already restricts execution to Douyin's top-level document. Only look
# at explicit account controls, never at profile links in feeds or conversations.
_ACCOUNT = r"""() => {
  const visible = el => {
    if (!el || el.closest('[hidden],[aria-hidden=true],[inert]')) return false;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || r.bottom <= 0 || r.right <= 0 ||
        r.top >= innerHeight || r.left >= innerWidth) return false;
    for (let p = el; p; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (s.display === 'none' || s.visibility !== 'visible' || +s.opacity === 0) return false;
    }
    return true;
  };
  if ([...document.querySelectorAll('[data-e2e=login-button],.douyin_login_new_class,'+
      '[class*=login-modal i],[class*=loginModal i]')].some(visible)) return '';
  const top = 'header,[role=banner],nav,[data-e2e=top-nav],[data-e2e=top-header]';
  const own = '[data-e2e=top-user-avatar],[data-e2e=nav-user],[data-e2e=own-profile]';
  const avatar = '[data-e2e=user-avatar],[class*=user-avatar i]';
  const unrelated = 'article,[role=listitem],[contenteditable=true],.imContainer,'+
    '[data-message-server-id],[class*=conversation i],[class*=comment i],'+
    '[class*=chat i],[class*=friend-list i],[class*=message-item i],[data-e2e=feed-item]';
  const ids = new Set();
  const anchors = new Set();
  for (const box of document.querySelectorAll(top+','+own)) {
    if (box.closest(unrelated)) continue;
    const parent = box.closest('a[href]');
    if (parent) anchors.add(parent);
    for (const a of box.querySelectorAll('a[href*="/user/"]')) anchors.add(a);
  }
  for (const a of anchors) {
    if (a.closest(unrelated) || !visible(a)) continue;
    const inside = s => !!a.closest(s) || [...a.querySelectorAll(s)].some(visible);
    if (!inside(own)) {
      if (!a.closest(top)) continue;
      const ownLabel = [a.title,a.getAttribute('aria-label'),a.innerText].some(
        x => /^(我|我的主页|我的个人主页|个人主页)$/.test((x || '').trim()));
      if (!inside(avatar) && !ownLabel) continue;
    }
    let url;
    try { url = new URL(a.getAttribute('href'),'https://www.douyin.com/'); }
    catch { continue; }
    if (!['https://www.douyin.com','https://douyin.com'].includes(url.origin) ||
        url.username || url.password) continue;
    const m = /^\/user\/([a-zA-Z0-9_-]{3,192})\/?$/.exec(url.pathname);
    if (m && !/^(self|me|mine|home|profile|login|current|undefined|null|settings)$/i.test(m[1]))
      ids.add(m[1]);
  }
  return ids.size === 1 ? [...ids][0] : '';
}"""


def account_key(dy):
    """Return a stable pseudonymous key, or '' when the page cannot establish it."""
    try:
        identifier = dy.evaluate(_ACCOUNT)
    except RuntimeError:
        return ''
    if not isinstance(identifier, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{3,192}', identifier):
        return ''
    return 'dy-user-v1:' + hashlib.sha256(identifier.encode('ascii')).hexdigest()


@dataclass
class Contacts:
    friends: Friends
    recent: list
    details: dict
    synced: float


def _scope(key):
    if not isinstance(key, str) or not key.strip():
        return ''
    # Also hash the optional host-provided profile/session identifier.
    return hashlib.sha256(key.encode('utf-8')).hexdigest()


@contextmanager
def _transaction(db):
    # SAVEPOINT works both alone and inside the host's jobs/logging transaction.
    db.execute('SAVEPOINT contact_snapshot')
    try:
        yield
    except BaseException:
        db.execute('ROLLBACK TO contact_snapshot')
        raise
    finally:
        db.execute('RELEASE contact_snapshot')


def init(db):
    with _transaction(db):
        db.execute('''CREATE TABLE IF NOT EXISTS contact_cache(
            scope TEXT PRIMARY KEY, version INTEGER NOT NULL,
            synced REAL NOT NULL, payload TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS contact_photos(
            scope TEXT NOT NULL, name TEXT NOT NULL, png BLOB NOT NULL,
            PRIMARY KEY(scope,name)) WITHOUT ROWID''')


def _png(raw):
    """Accept only bounded 36 px canvas PNGs. Drop arbitrary text/EXIF chunks."""
    if not isinstance(raw, bytes) or len(raw) > _MAX_PNG or not raw.startswith(
            b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00$\x00\x00\x00$\x08'):
        return None
    if len(raw) < 57 or raw[25] not in (2, 6) or raw[26:29] != b'\0\0\0':
        return None
    result = bytearray(raw[:8])
    data = bytearray()
    pos = 8
    while pos + 12 <= len(raw):
        size = int.from_bytes(raw[pos:pos+4], 'big')
        end = pos + size + 12
        kind = raw[pos+4:pos+8]
        if end > len(raw) or zlib.crc32(raw[pos+4:end-4]) != int.from_bytes(raw[end-4:end], 'big'):
            return None
        if kind == b'IDAT':
            data.extend(raw[pos+8:end-4])
        elif kind == b'IEND':
            if size or end != len(raw):
                return None
            stride = 36 * (4 if raw[25] == 6 else 3) + 1
            decompress = zlib.decompressobj()
            try:
                rows = decompress.decompress(data, 36 * stride + 1)
            except zlib.error:
                return None
            if (not decompress.eof or decompress.unused_data or len(rows) != 36 * stride
                    or any(x > 4 for x in rows[::stride])):
                return None
            return bytes(result) + raw[pos:end]
        elif kind == b'IHDR' and pos != 8:
            return None
        elif kind != b'IHDR' and not (kind[0] & 32):
            return None
        if kind in (b'IHDR', b'IDAT') or (kind == b'sRGB' and size == 1):
            result.extend(raw[pos:end])
        pos = end
    return None


def _thumbnail(value):
    if not isinstance(value, str) or not value or len(value) > 65536:
        return None
    try:
        return _png(base64.b64decode(value.removeprefix('data:image/png;base64,'), validate=True))
    except ValueError:
        return None


_TIME = re.compile(
    r'(?:刚刚|\d{1,3}\s*(?:秒|分钟|小时|天)前|'
    r'(?:(?:今天|昨天|前天|(?:周|星期)[一二三四五六日天]|(?:\d{4}[-/.年])?\d{1,2}[-/.月]\d{1,2}日?)\s*)?'
    r'(?:(?:早上|上午|中午|下午|晚上)?\s*\d{1,2}[:：]\d{2}(?::\d{2})?)?)')
_STREAK = re.compile(
    r'(?:\d{1,3}\s*天后消失|火花|🔥|连续聊天|连续|已连续|已持续|灰色火花|橙色火花|已点亮|待点亮|未点亮|即将熄灭|'
    r'已熄灭|已中断|已续火花|可恢复|恢复中|已恢复|已重燃|已复燃|即将消失|待续火花|已续上|已断开|重燃中|重燃|复燃中|复燃)?'
    r'(?:\s*·?\s*\d{1,5}\s*(?:天火花|天)?)?')


def _public_fields(row):
    fields = {}
    if isinstance(row, dict):
        if row.get('group') is True:fields['group']=True
        if fields.get('group') and isinstance(row.get('iconKey'),str) and re.fullmatch('[a-f0-9]{64}',row['iconKey']):
            fields['iconKey']=row['iconKey']
        for field, pattern in (('time', _TIME), ('streak', _STREAK)):
            value = row.get(field)
            if field=='streak' and (progress:=recovery_label(value)):
                fields[field]=progress
                continue
            if isinstance(value, str) and 0 < len(value) <= 32 and pattern.fullmatch(value.strip()):
                if value.strip():
                    fields[field] = value.strip()
    return fields


def _snapshot(friends, recent, details, synced, total):
    if not isinstance(details, dict):
        raise ValueError('Invalid contact metadata')
    for names in (friends, recent):
        if not isinstance(names, (list, tuple)) or len(names) > 100000:
            raise ValueError('Invalid contact list')
        if any(not isinstance(n, str) or not n.strip() or len(n) > 200 or
               re.search(r'[\x00-\x1f\ud800-\udfff]', n) for n in names):
            raise ValueError('Invalid contact name')
    if not isinstance(synced, (int, float)) or not math.isfinite(synced) or synced < 0:
        raise ValueError('Invalid sync time')
    if type(total) is not int or total < 0:
        total = None
    counts = Counter(friends) | Counter(recent)
    unique = {name for name, count in counts.items() if count == 1}
    clean = {}
    for name in unique.intersection(recent):
        fields = _public_fields(details.get(name))
        if fields:
            clean[name] = fields
    return Contacts(Friends(friends, total=total), list(recent), clean, float(synced)), unique


def _metadata(db, scope):
    row = db.execute('''SELECT synced,payload FROM contact_cache
        WHERE scope=? AND version=? AND length(CAST(payload AS BLOB))<=?''',
        (scope, VERSION, _MAX_JSON)).fetchone()
    if not row:
        return None, set()
    try:
        info = json.loads(row[1])
        return _snapshot(info['friends'], info['recent'], info['details'], row[0], info.get('total'))
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        return None, set()


def load(db, key):
    """Read a complete snapshot, retaining order and duplicate display names."""
    scope = _scope(key)
    if not scope:
        return None
    try:
        with _transaction(db):
            result, unique = _metadata(db, scope)
            if result is None:
                return None
            roster, chats = set(result.friends), set(result.recent)
            for name, raw in db.execute('''SELECT name,png FROM contact_photos
                    WHERE scope=? AND length(png)<=?''', (scope, _MAX_PNG)):
                if name not in unique:
                    continue
                valid = _png(raw)
                if valid:
                    image = base64.b64encode(valid).decode('ascii')
                    if name in roster:
                        result.friends.avatars[name] = image
                    if name in chats:
                        result.details.setdefault(name, {})['avatar'] = image
            return result
    except sqlite3.DatabaseError:
        return None


def save(db, key, friends, recent, details, synced=None):
    """Replace a full snapshot. Missing/invalid thumbnails retain a unique match only."""
    scope = _scope(key)
    if not scope:
        return False
    try:
        result, unique = _snapshot(friends, recent, details,
            time.time() if synced is None else synced, getattr(friends, 'total', None))
        payload = json.dumps(dict(friends=list(result.friends), total=result.friends.total,
            recent=result.recent, details=result.details), ensure_ascii=False, separators=(',', ':'))
        if len(payload.encode('utf-8')) > _MAX_JSON:
            return False
        roster, chats = set(friends), set(recent)
        photos = getattr(friends, 'avatars', None) or {}
        images = {}
        for name in unique:
            png = _thumbnail(photos.get(name)) if name in roster and isinstance(photos, dict) else None
            detail = details.get(name)
            if not png and name in chats and isinstance(detail, dict):
                png = _thumbnail(detail.get('avatar'))
            if png:
                images[name] = png
        with _transaction(db):
            old, formerly_unique = _metadata(db, scope)
            keep = set()
            if old:
                # A removed name, a new ambiguity, or a change from friend-only
                # to chat-only breaks continuity. Never resurrect such an avatar.
                keep = unique & formerly_unique & (
                    roster.intersection(old.friends) | chats.intersection(old.recent))
            stored = {r[0] for r in db.execute('SELECT name FROM contact_photos WHERE scope=?', (scope,))}
            db.executemany('DELETE FROM contact_photos WHERE scope=? AND name=?',
                           ((scope, name) for name in stored - keep - images.keys()))
            db.executemany('''INSERT INTO contact_photos(scope,name,png) VALUES(?,?,?)
                ON CONFLICT(scope,name) DO UPDATE SET png=excluded.png WHERE png!=excluded.png''',
                ((scope, name, png) for name, png in images.items()))
            db.execute('INSERT OR REPLACE INTO contact_cache(scope,version,synced,payload) VALUES(?,?,?,?)',
                       (scope, VERSION, result.synced, payload))
        return True
    except (sqlite3.DatabaseError, TypeError, ValueError, OverflowError):
        return False


def clear(db, key=None):
    """Clear a scope, or all contact caches when called without a key."""
    scope = _scope(key)
    if key is not None and not scope:
        return
    with _transaction(db):
        for table in ('contact_photos', 'contact_cache'):
            if key is None:
                db.execute(f'DELETE FROM {table}')
            else:
                db.execute(f'DELETE FROM {table} WHERE scope=?', (scope,))
