"""SQLite: настройки комнат, прогресс, рекорды и история."""
import json
import os
import sqlite3
import threading
import time

db = sqlite3.connect(os.environ.get("DB_PATH", "tanks.db"), check_same_thread=False)
db.execute("CREATE TABLE IF NOT EXISTS rooms(code TEXT PRIMARY KEY, data TEXT, updated REAL)")
db.execute("CREATE TABLE IF NOT EXISTS history(pid TEXT, time REAL, room TEXT, level INT, result TEXT, score INT)")
db.execute("DELETE FROM rooms WHERE updated < ?", (time.time() - 30 * 86400,))
db.commit()
lock = threading.RLock()


def locked(fn):
    def run(*args):
        with lock:
            return fn(*args)
    return run


FIELDS = ("owner", "password", "cfg", "unlocked", "record")


@locked
def save(code, room):
    data = json.dumps({k: getattr(room, k) for k in FIELDS})
    db.execute("REPLACE INTO rooms VALUES(?,?,?)", (code, data, time.time()))
    db.commit()


@locked
def restore(code, room):
    row = db.execute("SELECT data FROM rooms WHERE code=?", (code,)).fetchone()
    if not row:
        return False
    for key, value in json.loads(row[0]).items():
        setattr(room, key, value)
    return True


@locked
def finish(code, room, result):
    players = [n for n, s in room.slots.items() if s]
    room.record = max(room.record, sum(room.stats[n]["score"] for n in players))
    for n in players:
        db.execute("INSERT INTO history VALUES(?,?,?,?,?,?)", (room.slots[n]["id"], time.time(),
                   code, room.level + 1, result, room.stats[n]["score"]))
    save(code, room)


@locked
def history(pid):
    rows = db.execute("SELECT time,room,level,result,score FROM history WHERE pid=? "
                      "ORDER BY time DESC LIMIT 20", (pid,))
    return [dict(zip(("time", "room", "level", "result", "score"), r)) for r in rows]
