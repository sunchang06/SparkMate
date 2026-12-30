"""Source launcher and task scheduling primitives shared with the installed client."""
from pathlib import Path
import sqlite3

DRAFT_WAIT_SECONDS=60
def connect(path):
    db=sqlite3.connect(path)
    db.executescript("""
    create table if not exists jobs(id text primary key,app text,name text,hm text,msg text,mode text,unique(app,name,hm));
    create table if not exists history(id text,day text,primary key(id,day));
    create table if not exists logs(t text,event text);
    """)
    return db
def due(db,now):
    for job in db.execute("select * from jobs where app='抖音' and hm=? and mode in ('提醒','自动发送')",(now.strftime('%H:%M'),)).fetchall():
        with db:
            added=db.execute('insert or ignore into history values(?,?)',(job[0],now.date().isoformat())).rowcount
        if added:yield job

def options(db, app='抖音'):
    return db.execute("select first,alt,policy from prefs where app='抖音'").fetchone() or ('[续火花]','','仅主消息')

def resolve(job,pref,date):
    first,alt,policy=pref
    msg=job[4]
    if msg==first and alt and policy=='每日轮换':
        choices=[first]+alt.split('|')
        msg=choices[date.toordinal()%len(choices)]
    backup=alt.split('|')[0] if policy=='表情不可用时备选' and msg=='[续火花]' else ''
    return (*job[:4],msg,job[5]),backup

if __name__ == '__main__':
    from client_entry import run
    raise SystemExit(run(source_dir=Path(__file__).resolve().parent / 'private_data'))
