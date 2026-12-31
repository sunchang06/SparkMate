"""Text-only public release feed. Executable downloads have a separate trust path."""
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
import threading
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

VERSION = '1.1.1'
DEFAULT_SOURCE = 'https://sunchang06.github.io/SparkMate/feed.json'
BUNDLED = Path(__file__).resolve().parent/'docs'/'feed.json'
LIMIT = 128 * 1024


def version_tuple(s):
    if not isinstance(s,str) or not re.fullmatch(r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}',s):
        raise ValueError('无效的版本号')
    return tuple(map(int,s.split('.')))


def check_url(url,local=False):
    try:
        if not isinstance(url,str) or not 1<=len(url)<=1500 or re.search(r'[\x00-\x20\\<>"\x7f]',url):
            raise ValueError
        p=urlsplit(url)
        if not p.hostname or p.username is not None or p.password is not None or p.port==0 or p.fragment:
            raise ValueError
        if p.scheme!='https' and not (local and p.scheme=='http' and p.hostname in ('127.0.0.1','localhost','::1')):
            raise ValueError
        if not re.fullmatch(r'[a-zA-Z0-9.-]+|::1',p.hostname):raise ValueError
    except (ValueError,TypeError,UnicodeError):
        raise ValueError('请输入有效的 HTTPS 地址，不能包含登录信息或片段') from None
    return url


class Redirect(HTTPRedirectHandler):
    max_redirections=3
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        check_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch(url):
    req=Request(check_url(url,True),headers={'Accept':'application/json','User-Agent':'SparkMate/'+VERSION})
    with build_opener(Redirect).open(req,timeout=8) as rsp:
        raw=rsp.read(LIMIT+1)
    if len(raw)>LIMIT:raise ValueError('更新文件过大')
    return json.loads(raw.decode('utf-8-sig'))


def clean_feed(body):
    def field(d,k,maxlen,optional=False):
        v=d.get(k,'' if optional else None)
        if not isinstance(v,str) or len(v)>maxlen or (not optional and not v.strip()):raise ValueError(k)
        if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]',v):raise ValueError(k)
        return v.strip()
    if not isinstance(body,dict):raise ValueError('feed')
    version=field(body,'version',20)
    version_tuple(version)
    url=field(body,'url',1500,True)
    if url:check_url(url)
    if version_tuple(version)>version_tuple(VERSION) and not url:raise ValueError('missing download')
    data=dict(version=version,title=field(body,'title',96,True),notes=field(body,'notes',4000,True),
              url=url,date=field(body,'date',10,True),notices=[])
    if data['date']:date.fromisoformat(data['date'])
    groups=body.get('changes',[])
    if not isinstance(groups,list) or len(groups)>12:raise ValueError('changes')
    data['changes']=[]
    for group in groups:
        if not isinstance(group,dict):raise ValueError('change group')
        items=group.get('items')
        if not isinstance(items,list) or not 1<=len(items)<=30:raise ValueError('items')
        data['changes'].append(dict(title=field(group,'title',32),
            items=[field({'item':item},'item',500) for item in items]))
    rows=body.get('notices',[])
    if not isinstance(rows,list) or len(rows)>40:raise ValueError('notices')
    ids=set()
    for row in rows:
        if not isinstance(row,dict):raise ValueError('notice')
        key=field(row,'id',80)
        if key in ids or not re.fullmatch(r'[a-zA-Z0-9._-]+',key):raise ValueError('id')
        ids.add(key)
        when=date.fromisoformat(field(row,'date',10)).isoformat()
        data['notices'].append(dict(id=key,title=field(row,'title',100),body=field(row,'body',6000),date=when))
    data['notices'].sort(key=lambda r:r['date'],reverse=True)
    return data


def notice_key(row):
    return hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()


class ReleaseFeed:
    def __init__(self,home):
        self.path=Path(home)/'updates.json'
        self.lock=threading.RLock()
        self.default=clean_feed(json.loads(BUNDLED.read_text('utf-8-sig')))
        self.source=DEFAULT_SOURCE
        self.auto=True
        self.payload=self.default
        self.read=set()
        self.ignored=self.checked=self.error=''
        self.generation=0
        try:
            state=json.loads(self.path.read_text('utf-8-sig'))
            if not isinstance(state,dict):return
            if type(state['auto']) is not bool or not isinstance(state['source'],str):return
            source=check_url(state['source'],True) if state['source'] else ''
            payload=clean_feed(state['payload'])
            if not isinstance(state.get('read',[]),list):return
            self.source,self.auto,self.payload=source,state['auto'],payload
            self.checked=str(state.get('checked',''))[:20]
            self.ignored=str(state.get('ignored',''))[:20]
            self.read={x for x in state.get('read',[]) if isinstance(x,str) and len(x)==64}
            if version_tuple(self.payload['version'])<version_tuple(VERSION):self.payload=self.default
        except (OSError,ValueError,KeyError,TypeError,RecursionError):pass

    def _save(self):
        state=dict(source=self.source,auto=self.auto,checked=self.checked,ignored=self.ignored,
                   payload=self.payload,read=sorted(self.read))
        tmp=self.path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2),'utf-8')
        tmp.replace(self.path)

    def snapshot(self):
        with self.lock:
            p=self.payload
            notices=[dict(n,read=notice_key(n) in self.read) for n in p['notices']]
            update=None
            if version_tuple(p['version'])>version_tuple(VERSION):
                update={k:p[k] for k in ('version','title','notes','url','date','changes')}
                update['ignored']=p['version']==self.ignored
            status=('未配置更新源' if not self.source else '检查失败，保留本机信息' if self.error else
                    '发现新版本' if update else '已是最新版本' if self.checked else '尚未检查')
            return dict(version=VERSION,source=self.source,defaultSource=DEFAULT_SOURCE,auto=self.auto,
                        checked=self.checked,error=self.error,update=update,status=status,
                        notices=notices,unread=sum(not n['read'] for n in notices))

    def configure(self,source,auto):
        if not isinstance(source,str) or type(auto) is not bool:raise ValueError('更新设置无效')
        source=source.strip()
        if source:check_url(source,True)
        with self.lock:
            self.generation+=1
            if self.source!=source:
                self.checked=self.error=self.ignored=''
                self.read.clear()
                self.payload=self.default
            self.source,self.auto=source,auto
            self._save()

    def check(self,manual=False):
        with self.lock:
            source,gen=self.source,self.generation
            if not source or not (manual or self.auto):return self.snapshot()
        try:
            payload=clean_feed(fetch(source))
            error=''
        except (ValueError,RecursionError):
            error='更新文件格式不正确，请核对发布地址'
        except Exception:
            error='暂时无法连接更新源，请检查网络或稍后重试'
        with self.lock:
            if gen==self.generation:
                self.error=error
                if not error:
                    self.payload=payload
                    self.checked=datetime.now().strftime('%Y-%m-%d %H:%M')
                    self.read.intersection_update(notice_key(n) for n in payload['notices'])
                    if manual:self.ignored=''
                    self._save()
            return self.snapshot()

    def mark_read(self,identity):
        with self.lock:
            keys={notice_key(n) for n in self.payload['notices'] if identity is None or n['id']==identity}
            if keys-self.read:
                self.read.update(keys)
                self._save()

    def download_url(self,version):
        update=self.snapshot()['update']
        if not update or version!=update['version']:raise ValueError('版本已变化，请重新检查')
        return check_url(update['url'])

    def ignore(self,version):
        with self.lock:
            self.download_url(version)
            self.ignored=version
            self._save()
