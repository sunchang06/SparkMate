"""Only download assets from the project's own published GitHub release."""
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

from release_feed import VERSION, version_tuple

REPO = 'sunchang06/SparkMate'
LIMIT = 160 * 1024 * 1024
HOSTS = {'github.com', 'api.github.com', 'release-assets.githubusercontent.com',
         'objects.githubusercontent.com', 'github-releases.githubusercontent.com'}


class DownloadError(Exception):
    pass


class DownloadCancelled(Exception):
    pass


def validate(url):
    u = urlsplit(url)
    if u.scheme != 'https' or u.netloc not in HOSTS or '\\' in url or u.fragment:
        raise DownloadError('下载地址不在官方发布渠道内，已停止更新。')
    return url


class Redirect(HTTPRedirectHandler):
    max_redirections = 4

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, validate(newurl))


def check_cancel(cancel):
    if cancel.is_set():
        raise DownloadCancelled()


def _request(url):
    req = Request(validate(url), headers={'User-Agent': 'SparkMate/' + VERSION,
                                         'Accept-Encoding': 'identity'})
    return build_opener(Redirect).open(req, timeout=18)


def _read(url, limit):
    with _request(url) as response:
        validate(response.geturl())
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise DownloadError('官方发布信息异常，已停止更新。')
    return raw


def metadata(version, name, base):
    try:
        packet = json.loads(_read('https://api.github.com/repos/' + REPO +
                                  '/releases/tags/v' + version, 512 * 1024))
    except (OSError, ValueError):
        packet = None
    size = 0
    if packet is not None:
        if (not isinstance(packet, dict) or packet.get('tag_name') != 'v' + version
                or packet.get('draft') or packet.get('prerelease')):
            raise DownloadError('请使用正式发布的版本。')
        matches = [a for a in packet.get('assets', []) if a.get('name') == name]
        if len(matches) != 1 or matches[0].get('state') != 'uploaded':
            raise DownloadError('新版安装包还没有发布完成，请稍后重试。')
        asset = matches[0]
        size = asset.get('size')
        if type(size) is not int or not 0 < size <= LIMIT:
            raise DownloadError('安装包大小异常。')
        if asset.get('digest'):
            if not re.fullmatch(r'sha256:[0-9a-f]{64}', asset['digest']):
                raise DownloadError('安装包缺少有效的校验信息。')
            return size, asset['digest'][7:]
    # Older releases or a rate-limited API. Never use a digest from a custom feed.
    lines = _read(base + 'SHA256SUMS.txt', 8192).decode('ascii').splitlines()
    matches = [m[1] for line in lines if (m := re.fullmatch(
        r'([0-9a-fA-F]{64})  ' + re.escape(name), line.strip()))]
    if len(matches) != 1:
        raise DownloadError('无法核对官方校验文件，请稍后重试。')
    return size, matches[0].lower()


def download(version, folder, cancel, progress):
    version_tuple(version)
    name = 'SparkMate-Setup-' + version + '-x64.exe'
    base = 'https://github.com/' + REPO + '/releases/download/v' + version + '/'
    partial = Path(folder) / 'download.part'
    package = Path(folder) / name
    try:
        check_cancel(cancel)
        size, expected = metadata(version, name, base)
        check_cancel(cancel)
        received = 0
        last = 0
        with _request(base + name) as response, partial.open('xb') as output:
            validate(response.geturl())
            length = int(response.headers.get('Content-Length') or 0)
            if length and size and length != size:
                raise DownloadError('安装包大小与发布记录不一致。')
            size = size or length
            if not 0 <= size <= LIMIT:
                raise DownloadError('安装包超出大小限制。')
            while True:
                check_cancel(cancel)
                block = response.read(128 * 1024)
                if not block:
                    break
                received += len(block)
                if received > (size or LIMIT):
                    raise DownloadError('安装包大小异常。')
                output.write(block)
                now = time.monotonic()
                if now-last >= .14:
                    progress('downloading', received, size)
                    last = now
        if not received or (size and received != size):
            raise DownloadError('下载未完成，请重新下载。')
        progress('verifying', received, received)
        check_cancel(cancel)
        with partial.open('rb') as file:
            actual = hashlib.file_digest(file, 'sha256').hexdigest()
        if actual != expected:
            raise DownloadError('安装包 SHA-256 校验失败，已停止安装。')
        check_cancel(cancel)
        partial.replace(package)
        return package, actual
    finally:
        partial.unlink(missing_ok=True)
