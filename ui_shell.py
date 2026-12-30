"""Only the separate, offline shell receives app commands. The Douyin view has no bridge."""
import ctypes as C
import json
from pathlib import Path
import queue
import secrets

from browser import Browser, call, method, P

UI = Path(__file__).resolve().parent / 'ui'


def document(token):
    css = '\n'.join((UI / name).read_text('utf-8') for name in
                    ('base.css', 'desktop.css', 'home.css', 'release.css', 'create.css', 'presets.css', 'logs.css'))
    js = '\n;\n'.join((UI / name).read_text('utf-8') for name in
                      ('common.js', 'release.js', 'home.js', 'create.js', 'presets.js', 'logs.js', 'app.js'))
    policy = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; " \
             "script-src 'nonce-" + token + "'; base-uri 'none'; form-action 'none'"
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="' + policy + '">'
            '<title>SparkMate</title><style>' + css + '</style></head><body>'
            '<div class="appbox A"><aside class="side" id="side"></aside><main id="page"></main></div>'
            '<div id="modal"></div><div id="toast" role="status"></div>'
            '<script nonce="' + token + '">const bridgeKey=' + json.dumps(token) + ';\n' +
            js.replace('</script', r'<\/script') + '</script></body></html>')


class Shell(Browser):
    base_zoom = 1.0

    def __init__(self, frame, directory):
        super().__init__(frame, directory, True)
        self.key = secrets.token_hex(20)
        self.content = document(self.key)
        self.commands = queue.SimpleQueue()
        self.event_token = C.c_longlong()

    def navigate_initial(self):
        def receive(sender, args):
            value = P()
            try:
                call(args, 4, [C.POINTER(P)], C.byref(value))
                if not value.value:
                    return
                data = json.loads(C.wstring_at(value))
                if (isinstance(data, dict) and data.get('key') == self.key
                        and isinstance(data.get('action'), str) and isinstance(data.get('payload'), dict)):
                    self.commands.put((data['action'], data['payload']))
            except (ValueError, RuntimeError):
                return
            finally:
                if value.value:
                    C.windll.ole32.CoTaskMemFree(value)
        call(self.web, 34, [P, C.POINTER(C.c_longlong)], self.handler(receive), C.byref(self.event_token))
        method(self.web, 6, self.content)

    def emit(self, event, value=None):
        if self.closed or not self.web.value:
            return
        method(self.web, 32, json.dumps({'event':event,'value':value}, ensure_ascii=False))
