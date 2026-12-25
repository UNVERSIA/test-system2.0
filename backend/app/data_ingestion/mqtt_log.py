"""Bounded MQTT history. Single writer, independent read-only station cursors."""
from contextlib import closing
from datetime import datetime
import sqlite3
import uuid

LIMIT = 2048
MAX_BYTES = 64 * 1024 * 1024
PAGE = 64
NAME = "messages.sqlite3"


def init(folder, digest):
    with closing(sqlite3.connect(folder/NAME)) as db, db:
        db.execute("CREATE TABLE stream(id TEXT PRIMARY KEY, digest TEXT)")
        db.execute("INSERT INTO stream VALUES(?,?)", (uuid.uuid4().hex,digest))
        db.execute("CREATE TABLE frames(seq INTEGER PRIMARY KEY AUTOINCREMENT, stamp TEXT, payload BLOB)")


def append(folder, digest, stamp, payload):
    with closing(sqlite3.connect(folder/NAME, timeout=3)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT digest FROM stream").fetchone() != (digest,):
            raise ValueError("Wrong MQTT register")
        row = db.execute("SELECT stamp FROM frames ORDER BY seq DESC LIMIT 1").fetchone()
        if row and stamp <= datetime.fromisoformat(row[0]):
            raise ValueError("MQTT timestamp did not advance")
        seq = db.execute("INSERT INTO frames(stamp,payload) VALUES(?,?)",
                         (stamp.isoformat(),payload)).lastrowid
        db.execute("DELETE FROM frames WHERE seq<=?",(seq-LIMIT,))
        size = db.execute("SELECT SUM(length(payload)) FROM frames").fetchone()[0]
        while size>MAX_BYTES:
            first,n = db.execute("SELECT seq,length(payload) FROM frames ORDER BY seq LIMIT 1").fetchone()
            db.execute("DELETE FROM frames WHERE seq=?",(first,))
            size -= n


def reader(folder):
    return sqlite3.connect((folder/NAME).resolve().as_uri()+"?mode=ro",uri=True,timeout=2)


def last(folder):
    with closing(reader(folder)) as db:
        row = db.execute("SELECT payload FROM frames ORDER BY seq DESC LIMIT 1").fetchone()
        return row[0] if row else None


def page(db, folder, digest):
    db.execute("""CREATE TABLE IF NOT EXISTS mqtt_cursor(
        stream TEXT PRIMARY KEY, seq INTEGER, skipped INTEGER)""")
    with closing(reader(folder)) as source:
        source.execute("BEGIN")
        stream,expected = source.execute("SELECT id,digest FROM stream").fetchone()
        if digest!=expected:
            raise ValueError("Wrong MQTT register")
        seq, skipped = db.execute("SELECT seq,skipped FROM mqtt_cursor WHERE stream=?",
                                  (stream,)).fetchone() or (0,0)
        rows = source.execute("SELECT seq,payload FROM frames WHERE seq>? ORDER BY seq LIMIT ?",
                              (seq,PAGE)).fetchall()
        newest, latest = source.execute("SELECT seq,payload FROM frames ORDER BY seq DESC LIMIT 1").fetchone() or (0,None)
        if newest < seq:
            raise ValueError("MQTT log rollback")
        if rows:
            skipped += rows[-1][0]-seq-len(rows)
            seq = rows[-1][0]
            db.execute("INSERT OR REPLACE INTO mqtt_cursor VALUES(?,?,?)",(stream,seq,skipped))
        return [r[1] for r in rows],dict(sequence=seq,skipped=skipped,remaining=newest-seq),latest
