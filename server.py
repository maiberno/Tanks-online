"""Сервер: FastAPI + WebSocket. Запуск: uvicorn server:app --host 0.0.0.0 --port $PORT"""
import asyncio
import json
import random
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from engine import TICK, Room

ROOT = Path(__file__).parent
rooms = {}
tasks = set()


async def push(slot, ws, message):
    try:
        await ws.send_text(message)
    except Exception:
        pass
    finally:
        slot["busy"] = False


def broadcast(room):
    state = room.snapshot()
    for n in room.active():
        slot = room.slots[n]
        if slot["busy"]:  # медленный телефон не тормозит остальных
            continue
        out = state
        if slot["mv"] != room.mv:
            out = dict(state, map="".join("".join(row) for row in room.map))
            slot["mv"] = room.mv
        slot["busy"] = True
        task = asyncio.create_task(push(slot, slot["ws"], json.dumps(out, separators=(",", ":"))))
        tasks.add(task)
        task.add_done_callback(tasks.discard)


async def ticker():
    frame = 0
    while True:
        started = time.monotonic()
        frame += 1
        for code, room in list(rooms.items()):
            try:
                room.step()
                if frame % 2 == 0:
                    broadcast(room)
                if room.active():
                    room.empty_since = started
                elif started - room.empty_since > 600:
                    del rooms[code]
            except Exception as error:
                print("room error", code, repr(error), flush=True)
        await asyncio.sleep(max(0.001, TICK - (time.monotonic() - started)))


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
                if kind == "create" and len(rooms) < 20:
                    code = "".join(random.choices("ABCDEFGHJKMNPQRSTUVWXYZ23456789", k=5))
                    rooms[code] = Room()
                else:
                    code = str(data.get("code", "")).upper().strip()
                found = rooms.get(code)
                pid = str(data.get("id", ""))[:40]
                name = str(data.get("name", "")).strip()[:12] or "Игрок"
                n = found.add(pid, name, ws) if found and pid else 0
                if not n:
                    await ws.send_text(json.dumps({"type": "error", "text": "Комната заполнена" if found else "Комната не найдена"}))
                    break
                room = found
                await ws.send_text(json.dumps({"type": "joined", "code": code, "you": n}))
                continue
            slot = room.slots[n]
            if not slot or slot["ws"] is not ws:
                break
            if kind == "input":
                d = data.get("d")
                slot["d"] = d if d in (0, 1, 2, 3) else -1
                slot["f"] = bool(data.get("f"))
                room.latch[n] = room.latch[n] or slot["f"]
            elif kind == "leave":
                room.slots[n] = None
                break
            elif kind in ("start", "restart") and n == room.host():
                if kind == "start" and room.started:
                    continue
                room.started = True
                room.new("coop", n, room.level)
    except (WebSocketDisconnect, ValueError, RuntimeError, KeyError):
        pass
    finally:
        if room and room.slots[n] and room.slots[n]["ws"] is ws:
            room.slots[n].update(ws=None, left=time.monotonic())
