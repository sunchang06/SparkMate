"""Windows entry point. Keep installed resources and user files separate."""
import ctypes
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, messagebox

from desktop import Desktop, launch
from runtime_core import RuntimeCore


def validate_old(directory):
    path = Path(directory) / 'tasks.db'
    if not path.is_file():
        return False
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            conn.execute('select id,app,name,hm,msg,mode from jobs limit 0')
            return True
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def profile(base, choose=False):
    base.mkdir(parents=True, exist_ok=True)
    default = base / 'UserData'
    pointer = base / 'profile.json'
    if not choose:
        if not pointer.exists():
            return default
        saved = Path(json.loads(pointer.read_text('utf-8'))['directory'])
        if saved == default or saved.is_absolute() and validate_old(saved):
            return saved
        messagebox.showwarning('原数据目录不可用', '请重新选择原来的数据目录，或切换到本机默认目录。')
    root = tk.Tk()
    root.withdraw()
    try:
        answer = messagebox.askyesnocancel(
            'SparkMate · 选择数据目录',
            '要沿用源码版的登录、任务和消息预设吗？\n\n'
            '选“是”后请选择原来的 private_data 文件夹。程序将在原目录读写，启动后恢复原定时计划。\n'
            '选“否”使用安装版默认数据目录。\n选“取消”退出，保留现有设置。', parent=root)
        if answer is None:
            return None
        directory = default
        if answer:
            folder = filedialog.askdirectory(title='选择含 tasks.db 的 private_data 文件夹',
                                             mustexist=True, parent=root)
            if not folder:
                return None
            directory = Path(folder).resolve()
            if not validate_old(directory):
                messagebox.showerror('没有找到任务数据', '请选择包含有效 tasks.db 的原数据目录。', parent=root)
                return None
        tmp = pointer.with_suffix('.tmp')
        tmp.write_text(json.dumps({'directory':str(directory)}, ensure_ascii=False), 'utf-8')
        tmp.replace(pointer)
        return directory
    finally:
        root.destroy()


def self_test():
    """Exercise the packaged WebView, local UI, image and timer without a user profile."""
    import queue
    from PIL import Image
    os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = (
        '--disable-background-networking --disable-component-update --disable-sync '
        '--no-first-run --no-proxy-server --host-resolver-rules="MAP * ~NOTFOUND"')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = tk.Tk()
        root.attributes('-alpha', 0)
        root.overrideredirect(True)
        app = Desktop(root, Path(temp), offline=True)
        root.geometry('1250x800+31000+31000')
        core = RuntimeCore()
        try:
            Image.new('RGBA', (4, 4)).save(Path(temp) / 'test.png')
            until = time.monotonic() + 17
            result = queue.Queue()
            requested = False
            while time.monotonic() < until:
                root.update()
                if app.shell.error:
                    return 11
                if app.ready and not requested:
                    app.shell.pending.put(('js', "!!document.querySelector('.rel-bar .rel-news')", result))
                    requested = True
                if core.running and not result.empty():
                    return 0 if result.get() == 'true' else 12
                time.sleep(.02)
            return 13 if not core.running else 14
        finally:
            core.close()
            app.close(True)


def run(source_dir=None):
    if '--self-test' in sys.argv:
        try:
            return self_test()
        except Exception:
            return 15
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, 'Local\\SparkMateDailyV2')
    exists = ctypes.get_last_error() == 183
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if exists:
            ctypes.windll.user32.MessageBoxW(None, '火花助手已在运行。切换数据目录前请先退出。', 'SparkMate', 64)
            return 0
        base = Path(os.environ['LOCALAPPDATA']) / 'SparkMate'
        home = source_dir if source_dir is not None else profile(base, '--select-profile' in sys.argv)
        if home is not None:
            launch(home)
        return 0
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, '启动失败，请检查数据目录及 Microsoft Edge WebView2 运行时。\n'
                                         + str(exc)[:350], 'SparkMate', 16)
        return 1
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


if __name__ == '__main__':
    sys.exit(run())
