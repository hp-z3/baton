"""Own metadata DB: unified archive flags, handoff records."""
import os, sqlite3, time
from .paths import DATA_DIR, ensure_data_dir

DB = os.path.join(DATA_DIR, "meta.db")


def conn():
    ensure_data_dir()
    c = sqlite3.connect(DB)
    c.execute("create table if not exists archive(source text, session_id text, archived int, ts int, primary key(source,session_id))")
    c.execute("create table if not exists handoff(id integer primary key autoincrement, src text, src_id text, dst text, dst_id text, mode text, ts int, note text)")
    return c


def set_archived(source, sid, flag: bool):
    c = conn()
    c.execute("insert or replace into archive values(?,?,?,?)", (source, sid, int(flag), int(time.time() * 1000)))
    c.commit(); c.close()


def archived_map():
    c = conn()
    m = {(r[0], r[1]): bool(r[2]) for r in c.execute("select source,session_id,archived from archive")}
    c.close()
    return m


def add_handoff(src, src_id, dst, dst_id, mode, note=""):
    c = conn()
    c.execute("insert into handoff(src,src_id,dst,dst_id,mode,ts,note) values(?,?,?,?,?,?,?)",
              (src, src_id, dst, dst_id, mode, int(time.time() * 1000), note))
    c.commit(); c.close()


def handoffs():
    """Handoff log, newest first."""
    c = conn()
    cols = ("id", "src", "src_id", "dst", "dst_id", "mode", "ts", "note")
    rows = [dict(zip(cols, r)) for r in c.execute(
        "select id,src,src_id,dst,dst_id,mode,ts,note from handoff order by ts desc, id desc")]
    c.close()
    return rows


def plugin_settings():
    """{plugin id: enabled} for the plugins the user has explicitly chosen. Empty before the first choice.
    Reading never writes: the plugin table is created by the first set_plugin()."""
    c = conn()
    try:
        if not c.execute("select 1 from sqlite_master where type='table' and name='plugin'").fetchone():
            return {}
        return {r[0]: bool(r[1]) for r in c.execute("select id, enabled from plugin")}
    finally:
        c.close()


def set_plugin(pid, flag: bool):
    c = conn()
    c.execute("create table if not exists plugin(id text primary key, enabled int, ts int)")
    c.execute("insert or replace into plugin values(?,?,?)", (pid, int(flag), int(time.time() * 1000)))
    c.commit(); c.close()
