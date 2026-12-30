"""Build Windows x64 binaries from source, then compile the per-user NSIS setup."""
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from release_feed import VERSION, BUNDLED, clean_feed

BUILD = ROOT / 'build'
RELEASE = ROOT / 'release'
APP = ROOT / 'dist' / 'SparkMate'


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def build():
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64','x86_64') or sys.maxsize < 2**32:
        sys.exit('Windows x64 with 64-bit Python is required')
    if clean_feed(json.loads(BUNDLED.read_text('utf-8')))['version'] != VERSION:
        sys.exit('Set docs/feed.json and release_feed.VERSION to the same version')
    go = shutil.which('go')
    if not go:
        sys.exit('Install Go 1.22 or later and add it to PATH')
    run(go, 'build', '-buildvcs=false', '-trimpath', '-ldflags=-s -w', '-o', 'sparkcore.exe', '.', cwd='go_core')
    run(go, 'build', '-buildvcs=false', '-trimpath', '-ldflags=-s -w -H=windowsgui',
        '-o', 'sparkupdate.exe', './cmd/sparkupdate', cwd='go_core')
    goroot = Path(subprocess.check_output([go,'env','GOROOT'], text=True).strip())
    licenses = BUILD / 'licenses'
    licenses.mkdir(exist_ok=True, parents=True)
    notices = {'Go.txt':goroot/'LICENSE', 'Python.txt':Path(sys.base_prefix)/'LICENSE.txt'}
    for name, suffix in [('Pillow','/licenses/LICENSE'), ('PyInstaller','/licenses/COPYING.txt')]:
        notices[name+'.txt'] = next(f.locate() for f in metadata.files(name) if str(f).endswith(suffix))
    for name, source in notices.items():
        shutil.copyfile(source, licenses/name)
    assets = [(p,'ui') for p in sorted(Path('ui').iterdir()) if p.suffix in {'.js','.css','.ico'}]
    assets.extend((Path('webview') / f,'webview') for f in ('WebView2Loader.dll','LICENSE.txt','NOTICE.txt'))
    assets.extend([(Path('go_core/sparkcore.exe'),'go_core'),(BUNDLED,'docs'),(Path('LICENSE'),'.')])
    assets.append((Path('go_core/sparkupdate.exe'), 'go_core'))
    assets.extend((licenses/f,'licenses') for f in notices)
    opts = []
    for src,dest in assets:
        opts.extend(['--add-data',str(src.resolve())+';'+dest])
    for name in ['numpy','pytest','matplotlib','playwright','IPython','scipy','pandas','pythonnet','setuptools']:
        opts.extend(['--exclude-module',name])
    run(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--windowed',
        '--noupx', '--log-level', 'WARN', '--name','SparkMate', '--icon',str(ROOT/'ui/SparkMate.ico'),
        '--specpath',str(BUILD), '--workpath',str(BUILD/'pyi'), '--distpath',str(APP.parent),
        *opts, str(ROOT / 'client_entry.py'))


def setup():
    nsis = shutil.which('makensis') or str(ROOT/'build_tools/nsis/Bin/makensis.exe')
    if not Path(nsis).is_file():
        sys.exit('Install NSIS 3 with Unicode support and add makensis.exe to PATH')
    if not (APP/'SparkMate.exe').is_file():
        sys.exit('Missing dist/SparkMate. Run the application build first.')
    RELEASE.mkdir(exist_ok=True)
    # Uninstall only files owned by this release. Keep other files and all user data.
    paths = sorted((p.relative_to(APP) for p in APP.rglob('*')),key=lambda x: (-len(x.parts), str(x)))
    commands = []
    for rel in paths:
        op = 'RMDir' if (APP/rel).is_dir() else 'Delete'
        commands.append(op+' "$INSTDIR\\'+str(rel).replace('$','$$')+'"')
    (BUILD/'uninstall.nsh').write_text('\n'.join(commands)+'\n','utf-8-sig')
    run(nsis, '/INPUTCHARSET','UTF8','/V2', '/DVERSION='+VERSION, str(ROOT/'installer/SparkMate.nsi'))
    exe = RELEASE / ('SparkMate-Setup-'+VERSION+'-x64.exe')
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (RELEASE/'SHA256SUMS.txt').write_text(digest+'  '+exe.name+'\n', 'ascii')
    print(exe, digest)


if __name__ == '__main__':
    if '--setup-only' not in sys.argv:
        build()
    if '--app-only' not in sys.argv:
        setup()
