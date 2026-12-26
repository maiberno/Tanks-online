"""Сервер: FastAPI + WebSocket. Запуск: uvicorn server:app --host 0.0.0.0 --port $PORT"""
import asyncio
import hashlib
import hmac
import json
import os
import re
import random
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

import storage
from engine import DIFF, LEVELS, TICK, Room

ROOT = Path(__file__).parent
rooms = {}
tasks = set()


SECRET = os.environ.get("PROGRESS_SECRET", "").encode() or os.urandom(32)


def sign(pid, level):
    mac = hmac.new(SECRET, f"{pid}:{level}".encode(), "sha256").hexdigest()[:32]
    return f"{level}.{mac}"


def verify(pid, token):
    level = str(token).split(".")[0]
    if level.isdigit() and len(level) < 3 and int(level) < len(LEVELS):
        if hmac.compare_digest(sign(pid, int(level)).encode(), str(token).encode()):
            return int(level)
    return 0


def digest(password, salt=None):
    salt = salt or os.urandom(8)
    return salt.hex() + ":" + hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 10000).hex()


def find(code):
    """Комната из памяти или восстановленная из базы."""
    if code not in rooms and len(rooms) < 50:
        room = Room()
        if storage.restore(code, room):
            room.load(room.cfg["level"])
            rooms[code] = room
    return rooms.get(code)


def enter(data, ws):
    """Возвращает (код, комната, номер игрока) или текст ошибки."""
    code = str(data.get("code") or "").upper().strip()
    pid = str(data.get("id", ""))[:40]
    name = str(data.get("name", "")).strip()[:12] or "Игрок"
    password = str(data.get("password") or "")[:30]
    if not pid:
        return "Нет идентификатора игрока"
    if data.get("type") == "create":
        while not code:
            code = "".join(random.choices("ABCDEFGHJKMNPQRSTUVWXYZ23456789", k=5))
            if find(code):
                code = ""
        if not re.fullmatch("[A-Z0-9]{3,8}", code):
            return "Код: 3–8 латинских букв или цифр"
        if find(code):
            return "Этот код уже занят"
        if len(rooms) >= 50:
            return "Сервер заполнен"
        room = rooms[code] = Room()
        room.owner = pid
        room.unlocked = verify(pid, data.get("progress"))
        room.cfg["public"] = bool(data.get("public", True))
        room.password = digest(password) if password else ""
        storage.save(code, room)
    else:
        room = find(code)
        if not room:
            return "Комната не найдена"
        known = any(s and s["id"] == pid for s in room.slots.values())
        if room.password and not known:
            now = time.monotonic()
            room.fails = [t for t in getattr(room, "fails", []) if now - t < 60]
            if len(room.fails) >= 10:
                return "Слишком много попыток, подождите минуту"
            if digest(password, bytes.fromhex(room.password.split(":")[0])) != room.password:
                room.fails.append(now)
                return "Неверный пароль"
    old = next((s["ws"] for s in room.slots.values() if s and s["id"] == pid), None)
    n = room.add(pid, name, ws)
    if not n:
        return "Комната заполнена"
    if old:  # та же игра открыта во второй вкладке
        task = asyncio.create_task(old.send_text(json.dumps({"type": "error", "text": "Вы вошли с другой вкладки"})))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
    return code, room, n


def configure(room, key, value):
    allowed = {"level": range(room.unlocked + 1), "lives": range(1, 10), "diff": DIFF,
               "max": range(1, 9), "public": (True, False)}
    if key in allowed and type(value) in (int, str, bool) and value in allowed[key]:
        room.cfg[key] = value
        if key == "level":
            room.load(value)


async def push(slot, ws, message):
    try:
        await asyncio.wait_for(ws.send_text(message), timeout=.5)
    except Exception:
        try:
            await asyncio.wait_for(ws.close(), timeout=.5)
        except Exception:
            pass
    finally:
        slot["busy"] = False


def broadcast(room):
    state = room.snapshot()
    meta = {k: state.pop(k) for k in ("p", "cfg", "unlocked", "record", "host")}
    tanks = {t.kind: t for t in room.tanks if not t.enemy}
    events, effects = state.pop("e"), state.pop("fx")
    grid = "".join("".join(row) for row in room.map)
    for n in room.active():
        slot = room.slots[n]
        if slot["busy"]:  # медленный телефон не тормозит остальных
            continue
        out = dict(state)
        if slot.get("event_run") != room.run:
            slot.update(event_run=room.run, last_event=0, last_fx=0)
        out["e"] = [e for e in events if e[0] > slot.get("last_event", 0)]
        out["fx"] = [e for e in effects if e[0] > slot.get("last_fx", 0)]
        if out["e"]:
            slot["last_event"] = out["e"][-1][0]
        if out["fx"]:
            slot["last_fx"] = out["fx"][-1][0]
        if slot.get("progress_lv") != room.unlocked:
            slot.update(progress_lv=room.unlocked, progress_token=sign(slot["id"], room.unlocked))
        full = dict(meta, save=slot["progress_token"])
        key = json.dumps(full, separators=(",", ":"))
        if slot.get("meta") != key:  # редко меняющееся шлём только при изменении
            out.update(full)
            slot["meta"] = key
        if "ping" in slot:
            out["pong"] = slot.pop("ping")  # ровно один ответ на каждый ping
        tank = tanks.get(n)
        out["sa"] = slot["shot_ack"]
        if tank:
            out["me"] = [slot["ack"], tank.x, tank.y, tank.d, tank.slide, tank.id,
                         tank.cool, 3 if tank.boost else 2, 5.5 if tank.boost else 4]
        if slot["mv"] != room.mv:
            if slot.get("run") == room.run:  # тот же уровень: только разбитые кирпичи
                out["md"] = [[i, b] for i, (a, b) in enumerate(zip(slot["grid"], grid)) if a != b]
            else:
                out["map"] = grid
            slot.update(mv=room.mv, run=room.run, grid=grid)
        slot["busy"] = True
        task = asyncio.create_task(push(slot, slot["ws"], json.dumps(out, separators=(",", ":"))))
        tasks.add(task)
        task.add_done_callback(tasks.discard)


async def ticker():
    frame = 0
    due = time.monotonic()
    while True:
        started = time.monotonic()
        frame += 1
        for code, room in list(rooms.items()):
            try:
                room.step()
                # 30 Гц до четырёх игроков, 20 Гц при 5–8, 5 Гц в лобби.
                if (len(room.active()) <= 4 or frame % 3 != 0) if room.started else frame % 6 == 0:
                    broadcast(room)
                status = room.status()
                if status in ("over", "win") and not room.recorded:
                    room.recorded = True
                    asyncio.get_running_loop().run_in_executor(
                        None, storage.finish, code, room, "победа" if status == "win" else "поражение")
                if status == "clear" and room.level + 1 < len(LEVELS) and room.unlocked <= room.level:
                    room.unlocked = room.level + 1
                    asyncio.get_running_loop().run_in_executor(None, storage.save, code, room)
                if room.active():
                    room.empty_since = started
                elif started - room.empty_since > 600:
                    del rooms[code]
            except Exception as error:
                print("room error", code, repr(error), flush=True)
        due = max(due + TICK, time.monotonic() - 0.2)
        await asyncio.sleep(max(0.001, due - time.monotonic()))


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(ticker())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
def index():
    return FileResponse(ROOT / "index.html")


@app.get("/style.css")
def style():
    return FileResponse(ROOT / "style.css")


@app.get("/game.js")
def script():
    return FileResponse(ROOT / "game.js")


@app.get("/rooms")
async def room_list():
    return [{"code": c, "players": len(r.active()), "max": r.cfg["max"], "level": r.level + 1,
             "started": r.started, "locked": bool(r.password)}
            for c, r in rooms.items() if r.cfg["public"] and r.active()]


@app.post("/history")
async def match_history(data: dict = Body(...)):
    return storage.history(str(data.get("id", ""))[:40])


@app.websocket("/ws")
async def socket(ws: WebSocket):
    await ws.accept()
    room, n = None, 0
    try:
        while True:
            text = await ws.receive_text()
            if len(text) > 500:
                break
            data = json.loads(text)
            if not isinstance(data, dict):
                break
            kind = data.get("type")
            if room is None:
                if kind not in ("create", "join"):
                    continue
                result = enter(data, ws)
                if isinstance(result, str):
                    await ws.send_text(json.dumps({"type": "error", "text": result}))
                    break
                code, room, n = result
                await ws.send_text(json.dumps({"type": "joined", "code": code, "you": n}))
                continue
            slot = room.slots[n]
            if not slot or slot["ws"] is not ws:
                break
            slot["seen"] = time.monotonic()
            if kind == "ping":
                slot["ping"] = data.get("t") if isinstance(data.get("t"), (int, float)) else 0
            elif kind == "m":
                seq, d = data.get("s"), data.get("d")
                if (type(seq) is int and type(d) is int and -1 <= d <= 3
                        and room.status() == "play" and data.get("run") == room.run
                        and slot["seq"] < seq < 2**53):
                    slot["seq"] = seq
                    slot["q"].append((seq, d))
            elif kind == "shot":
                seq = data.get("s")
                if (type(seq) is int and slot["shot_seq"] < seq < 2**53
                        and data.get("run") == room.run and room.status() == "play"):
                    slot["shot_seq"] = seq
                    slot["shots"].append(seq)
            elif kind == "input":
                d = data.get("d")
                slot["d"] = d if d in (0, 1, 2, 3) else -1
                slot["f"] = bool(data.get("f"))
                room.latch[n] = room.latch[n] or slot["f"]
            elif kind == "leave":
                room.slots[n] = None
                break
            elif n != room.host():
                continue
            elif kind == "cfg" and not room.started:
                configure(room, data.get("key"), data.get("value"))
                await asyncio.to_thread(storage.save, code, room)
            elif kind == "lobby":
                room.started = False
                room.load(room.level)
                room.cfg["level"] = room.level
            elif kind == "restart" or (kind == "start" and not room.started):
                level = room.level if kind == "restart" else room.cfg["level"]
                room.started = True
                room.new("coop", n, level)
    except (WebSocketDisconnect, ValueError, RuntimeError, KeyError):
        pass
    finally:
        if room and room.slots[n] and room.slots[n]["ws"] is ws:
            room.slots[n].update(ws=None, left=time.monotonic())
