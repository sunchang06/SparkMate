"""One user-initiated update at a time. Only the UI thread changes job state."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from release_feed import DEFAULT_SOURCE, VERSION, version_tuple
from update_download import download, check_cancel, DownloadCancelled, DownloadError

HELPER = Path(__file__).resolve().parent / 'go_core' / 'sparkupdate.exe'
PREFIX = '.sparkmate-update-'
ROOT = Path(sys.executable).resolve().parent


def child_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith('_PYI_')}
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    return env


def owned(work):
    return (work is not None and work.parent == ROOT and
            re.fullmatch(re.escape(PREFIX) + r'[a-z0-9_]{8}', work.name) and
            work.is_dir() and not work.is_symlink() and not work.is_junction())


def cleanup(work):
    if owned(work):
        shutil.rmtree(work, ignore_errors=True)


def after_restart():
    if (not getattr(sys, 'frozen', False) or len(sys.argv) != 3 or
            sys.argv[1] not in ('--updated', '--update-failed')):
        return ''
    work = ROOT / sys.argv[2]
    if (not owned(work) or not all((work / flag).is_file()
            for flag in ('ready', 'commit', 'SparkMateUpdate.exe')) or
            not (work / 'previous').is_dir()):
        return ''
    success = sys.argv[1] == '--updated'
    if success:
        import winreg
        try:
            key = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\SparkMate'
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0,
                                winreg.KEY_READ | winreg.KEY_SET_VALUE) as reg:
                if Path(winreg.QueryValueEx(reg, 'InstallLocation')[0]).resolve() == ROOT:
                    winreg.SetValueEx(reg, 'DisplayVersion', 0, winreg.REG_SZ, VERSION)
        except (OSError, TypeError, ValueError):
            pass
    timer = threading.Timer(2, cleanup, args=(work,))
    timer.daemon = True
    timer.start()
    return '已更新至 v' + VERSION if success else '新版未能通过安装检查，已恢复至 v' + VERSION


def unpack(work, package, digest, version):
    with package.open('rb') as file:
        if hashlib.file_digest(file, 'sha256').hexdigest() != digest:
            raise DownloadError('安装包校验失败，请重新下载。')
    staged = work / 'new'
    staged.mkdir()
    # NSIS requires an unquoted /D=path as the last argument, even for spaces.
    cmd = subprocess.list2cmdline([str(package), '/S', '/EXTRACT', '/WITHUNINSTALLER'])
    env = dict(child_env(), TEMP=str(work), TMP=str(work))
    result = subprocess.run(cmd + ' /D=' + str(staged), cwd=work,
                            env=env, creationflags=subprocess.CREATE_NO_WINDOW, timeout=120)
    if result.returncode or not all((staged / name).is_file() for name in
            ('SparkMate.exe', 'Uninstall.exe', '_internal/docs/feed.json', '_internal/go_core/sparkupdate.exe')):
        if len(str(staged)) > 196:
            raise DownloadError('安装路径过长，无法展开新版文件。请用安装向导选择较短的目录。')
        raise DownloadError('新版文件解包失败，请检查可用空间后重试。')
    if json.loads((staged / '_internal/docs/feed.json').read_text('utf-8-sig'))['version'] != version:
        raise DownloadError('安装包内的版本与更新信息不符，已停止安装。')
    shutil.copyfile(HELPER, work / 'SparkMateUpdate.exe')


class Updater:
    def __init__(self, results, offline, home):
        self.results = results
        self.enabled = (not offline and os.name == 'nt' and getattr(sys, 'frozen', False)
                        and Path(sys.executable).name.lower() == 'sparkmate.exe'
                        and HELPER.is_file() and (ROOT / 'Uninstall.exe').is_file()
                        and not Path(home).resolve().is_relative_to(ROOT / '_internal'))
        self.cancel = threading.Event()
        self.work = self.helper = None
        self.committed = False
        self.state = dict(phase='idle', version='', received=0, total=0, error='')

    @property
    def locked(self):
        return self.state['phase'] not in ('idle', 'error')

    def snapshot(self, source):
        reason = ''
        if source != DEFAULT_SOURCE:
            reason = '自定义更新源仅支持查看发布页。切回官方更新源后可在应用内更新。'
        elif not self.enabled:
            reason = '应用内更新仅适用于安装版。'
        return dict(self.state, available=not reason, reason=reason)

    def start(self, feed, version):
        feed.download_url(version)
        if self.locked or version_tuple(version) <= version_tuple(VERSION):
            raise ValueError('请核对当前版本和更新进度')
        if not self.snapshot(feed.source)['available']:
            raise ValueError('仅官方更新源和已安装的客户端支持直接更新')
        self.cancel.clear()
        self.state.update(phase='downloading', version=version, received=0, total=0, error='')
        threading.Thread(target=self._prepare, args=(version,), daemon=True,
                         name='sparkmate-download').start()

    def _prepare(self, version):
        def progress(phase, received, total):
            self.results.put(('updateProgress', dict(phase=phase, received=received, total=total), None))
        work = None
        error = ''
        try:
            work = Path(tempfile.mkdtemp(prefix=PREFIX, dir=ROOT))
            package, digest = download(version, work, self.cancel, progress)
            check_cancel(self.cancel)
            progress('preparing', package.stat().st_size, package.stat().st_size)
            unpack(work, package, digest, version)
            check_cancel(self.cancel)
            self.results.put(('updateReady', work, None))
            return
        except DownloadCancelled:
            pass
        except DownloadError as exc:
            error = str(exc)
        except PermissionError:
            error = '无法写入安装目录，请检查文件权限或安全软件后重试。'
        except subprocess.TimeoutExpired:
            error = '解包超时，原版本未变动，请稍后重试。'
        except Exception:
            error = '未能准备更新，请检查网络连接和磁盘空间后重试。'
        cleanup(work)
        self.results.put(('updateReady', None, error))

    def receive(self, kind, data, error):
        if kind == 'updateProgress':
            if not self.cancel.is_set():
                self.state.update(data)
            return
        if self.cancel.is_set():
            cleanup(data)
            self.state.update(phase='idle', error='')
        elif data is None:
            self.state.update(phase='error', error=error)
        else:
            self.work = data
            self.state.update(phase='ready', error='')

    def stop(self):
        if self.committed or self.helper is not None:
            return
        self.cancel.set()
        if self.work:
            cleanup(self.work)
            self.work = None
            self.state.update(phase='idle', error='')
        elif self.locked:
            self.state.update(phase='cancelling')

    def apply(self, version, blocked):
        if self.state['phase'] != 'ready' or version != self.state['version'] or not owned(self.work):
            raise ValueError('请先下载对应的安装包')
        self.state['error'] = blocked
        if blocked:
            return
        try:
            self.helper = subprocess.Popen(
                [self.work / 'SparkMateUpdate.exe', str(os.getpid()), VERSION, version],
                env=child_env(), cwd=self.work, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            self.state['error'] = '无法启动更新程序，请检查安全软件后重试。'
            return
        self.deadline = time.monotonic() + 6
        self.state.update(phase='installing')

    def handoff(self, blocked):
        if self.helper is None:
            return False
        try:
            if self.helper.poll() is not None or time.monotonic() > self.deadline:
                raise OSError()
            if not (self.work / 'ready').is_file():
                return False
            if blocked:
                raise OSError()
            (self.work / 'commit').write_bytes(b'ok')
            self.committed = True
            return True
        except OSError:
            # No commit was written. This process is still alive, so the helper
            # cannot have started swapping files.
            if self.helper.poll() is None:
                self.helper.terminate()
                self.helper.wait(timeout=3)
            self.helper = None
            for name in ('ready', 'commit'):
                (self.work / name).unlink(missing_ok=True)
            previous = self.work / 'previous'
            if previous.is_dir():
                previous.rmdir()
            self.state.update(phase='ready', error=blocked or '无法开始安装，原版本仍在运行。请重试。')
            return False
