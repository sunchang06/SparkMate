"""Atomic changes to SparkMate job schedules. No UI or messaging dependencies."""
from contextlib import contextmanager
from datetime import date
import re
import sqlite3


_TIME = re.compile(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]')
_LINE_BREAKS = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]')
_DUPLICATE = '同一对象在同一分钟只能有一条任务，请调整时间或缩小选择范围。'
_STALE = '所选任务已修改或删除，请刷新列表后重新选择。'


@contextmanager
def _snapshot(db):
    # Releasing an outermost savepoint commits our batch. Inside an existing
    # transaction, both success and failure leave the caller's other work intact.
    try:
        db.execute('SAVEPOINT sparkmate_batch_edit')
        try:
            yield
            db.execute('RELEASE sparkmate_batch_edit')
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK TO sparkmate_batch_edit')
                db.execute('RELEASE sparkmate_batch_edit')
            raise
    except sqlite3.IntegrityError:
        raise ValueError('任务发生冲突，本次修改未保存，请刷新后重试。') from None
    except sqlite3.OperationalError as exc:
        if getattr(exc, 'sqlite_errorcode', 0) & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise ValueError('任务库正在使用，请稍后刷新并重试。') from None
        raise


def _plan(db, expected, hm, msg, mode):
    if not expected:
        raise ValueError('请先选择要修改的任务。')
    if hm is None and msg is None and mode is None:
        raise ValueError('请至少选择一项要修改的内容。')
    if msg is not None:
        if not isinstance(msg, str) or _LINE_BREAKS.search(msg) or not msg.strip():
            raise ValueError('请填写非空的单行消息，不要包含换行或控制字符。')
        msg = msg.strip()

    today = date.today().isoformat()
    has_states = db.execute("select 1 from sqlite_master where type='table' and name='states'").fetchone()
    checked = set()
    slots = set()
    changes = []
    for entry in expected:
        if not isinstance(entry, (tuple, list, sqlite3.Row)) or len(entry) != 6:
            raise ValueError('任务信息不完整，请刷新后重新选择。')
        before = tuple(entry)
        key, app, name, old_hm, old_msg, old_mode = before
        if app != '抖音':
            raise ValueError('只能修改抖音任务，请重新选择。')
        if not isinstance(key, str) or not key:
            raise ValueError(_STALE)
        if key in checked:
            raise ValueError('请勿重复选择同一条任务。')
        checked.add(key)
        current = db.execute('select id,app,name,hm,msg,mode from jobs where id=?', (key,)).fetchone()
        if current is None or tuple(current) != before:
            raise ValueError(_STALE)
        if has_states and db.execute(
            "select 1 from states where id=? and day=? and s in ('执行中','排队中')", (key, today)
        ).fetchone():
            raise ValueError('所选任务中有正在执行或排队的任务，请等待完成后再修改。')

        when = old_hm if hm is None else hm
        text = old_msg if msg is None else msg
        method = old_mode if mode is None else mode
        if not isinstance(when, str) or not _TIME.fullmatch(when):
            raise ValueError('时间应为 24 小时制，例如 08:05。')
        if method not in ('提醒', '自动发送', '暂停'):
            raise ValueError('方式只能选择提醒、自动发送或暂停。')
        if not isinstance(text, str) or not text.strip() or _LINE_BREAKS.search(text):
            raise ValueError('请填写非空的单行消息，不要包含换行或控制字符。')
        if text == '[续火花]' and name == '续火花':
            raise ValueError('好友名称与原生表情重名，请先设置唯一备注。')

        slot = (app, name, when)
        if slot in slots or db.execute(
            'select 1 from jobs where app=? and name=? and hm=? and id<>?', (*slot, key)
        ).fetchone():
            raise ValueError(_DUPLICATE)
        slots.add(slot)
        after = (key, app, name, when, text, method)
        if before != after:
            changes.append((before, after))
    if not changes:
        raise ValueError('所选任务没有变化，请调整要修改的内容。')
    return changes


def preview_batch(db, expected, *, hm=None, msg=None, mode=None):
    """Return changed (old_job, new_job) pairs in selection order. None keeps a field."""
    with _snapshot(db):
        return _plan(db, expected, hm, msg, mode)


def apply_batch(db, expected, *, hm=None, msg=None, mode=None):
    """Recheck the original selection and update it without resetting daily history."""
    with _snapshot(db):
        changes = _plan(db, expected, hm, msg, mode)
        for before, after in changes:
            result = db.execute(
                'update jobs set hm=?,msg=?,mode=? where id=? and app=? and name=? '
                'and hm=? and msg=? and mode=?', (*after[3:], *before)
            )
            if result.rowcount != 1:
                raise ValueError(_STALE)
        return changes
