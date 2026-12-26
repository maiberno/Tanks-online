"""Игровая логика: всё считается на сервере."""
import random
import time
from collections import deque

from levels import LEVELS

TICK = 1 / 30
BONUSES = ("guard", "boost", "stasis", "life", "pulse", "repair")
BONUS_DURATION = 30 * 14
DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))
SPAWNS = ((64,192),(128,192),(40,192),(152,192),(16,192),(176,192),(0,176),(192,176))

class Tank:
    next_id = 1

    def __init__(self, x, y, kind, d):
        Tank.next_id += 1
        self.id, self.x, self.y, self.kind, self.d = Tank.next_id, x, y, kind, d
        self.want, self.hp = d, 3 if kind == 13 else 1
        self.cool = self.shield = self.slide = self.boost = 0
        self.carrier = False

    @property
    def enemy(self):
        return self.kind > 10


class Game:
    def __init__(self):
        self.slots = dict.fromkeys(range(1, 9))
        self.mv = random.randrange(10 ** 8)
        self.run = random.randrange(10 ** 8)
        self.new("coop", 1)

    def new(self, mode, who, level=0):
        self.mode, self.solo = mode, who
        self.stats = {n: {"lives": self.cfg["lives"], "score": 0} for n in range(1, 9)}
        self.load(level)

    def load(self, level):
        self.level = level
        self.run += 1
        cells = []
        for row in LEVELS[level]:
            line = [c for ch in row for c in (ch, ch)]
            cells += [line[:], line[:]]
        for y in (23, 24, 25):
            for x in (11, 12, 13, 14):
                cells[y][x] = "B" if y == 23 or x in (11, 14) else "E"
        for x, y in SPAWNS:
            for j in (0, 1):
                cells[y // 8 + j][x // 8:x // 8 + 2] = [".", "."]
        self.map = cells
        self.mv += 1
        self.tanks, self.bullets, self.events = [], [], []
        self.bonuses, self.effects = [], []
        self.bonus_id = self.fxid = self.kills = self.freeze = self.base_guard = 0
        self.eid = 0
        self.queue = [random.choices((11, 12, 13), (max(12, 50 - level * 0.6), 15 + level * 0.4, 5 + level * 0.6))[0] for _ in range(10 + level // 3 + 2 * len(self.active()))]
        self.spawn_wait = self.timer = 0
        self.respawn = dict.fromkeys(range(1, 9), 0)
        self.base = True
        self.over = self.win = False
        self.latch = dict.fromkeys(range(1, 9), False)
        for s in self.slots.values():
            if s and "q" in s:
                s["q"].clear()
                s["shots"].clear()
                s["credit"] = 0
                s["f"] = False

    def active(self):
        return (1, 2) if self.mode == "coop" else (self.solo,)

    def online(self, n):
        s = self.slots[n]
        return bool(s) and time.monotonic() - s["seen"] < 2.5

    def status(self):
        if self.over:
            return "over"
        if self.win:
            return "win"
        if not all(self.online(n) for n in self.active()):
            return "wait"
        return "clear" if self.timer else "play"

    def join(self, pid):
        now = time.monotonic()
        for n, s in self.slots.items():
            if s and s["id"] == pid:
                s["seen"] = now
                return n
        for n, s in self.slots.items():
            if not s or now - s["seen"] > 8:
                self.slots[n] = {"id": pid, "seen": now, "d": -1, "f": False}
                return n
        return 0

    def boom(self, x, y, big=0):
        self.eid += 1
        self.events.append((self.eid, int(x), int(y), big, time.monotonic()))

    def free(self, t, x, y):
        if not (0 <= x <= 192 and 0 <= y <= 192):
            return False
        for ty in range(int(y // 8), int((y + 15.9) // 8) + 1):
            for tx in range(int(x // 8), int((x + 15.9) // 8) + 1):
                if self.map[ty][tx] in "BSWE":
                    return False
        for o in self.tanks:
            if o is not t and abs(o.x - x) < 16 and abs(o.y - y) < 16:
                if abs(o.x - x) + abs(o.y - y) < abs(o.x - t.x) + abs(o.y - t.y):
                    return False
        return True

    def move(self, t, d, speed):
        if (d - t.d) % 2:  # поворот на 90°: выравниваем по сетке
            x, y = t.x, t.y
            if d % 2 == 0:
                x = round(x / 8) * 8
            else:
                y = round(y / 8) * 8
            if self.free(t, x, y):
                t.x, t.y = x, y
        t.d = d
        dx, dy = DIRS[d]
        for step in (speed, 0.5):
            x, y = t.x + dx * step, t.y + dy * step
            if self.free(t, x, y):
                t.x, t.y = x, y
                return True
        return False

    def drive(self, t, d):
        """Один шаг танка игрока. Те же правила повторены в game.js."""
        ice = self.map[int((t.y + 8) // 8)][int((t.x + 8) // 8)] == "I"
        if d >= 0:
            self.move(t, d, 1.6)
            t.slide = 10 if ice else 0
        elif t.slide and ice:
            t.slide -= 1
            self.move(t, t.d, 1.2)

    def fx(self, kind, x=0, y=0, owner=0, detail=""):
        self.fxid += 1
        self.effects.append((self.fxid, kind, round(x, 1), round(y, 1), owner, detail, time.monotonic()))

    def shoot(self, t, shot=0):
        limit = 1 if t.enemy else (3 if t.boost else 2)
        if t.cool or sum(b["owner"] == t.id for b in self.bullets) >= limit:
            return False
        dx, dy = DIRS[t.d]
        t.cool = 30 if t.enemy else (5 if t.boost else 8)
        Tank.next_id += 1
        self.bullets.append({"id": -Tank.next_id, "owner": t.id, "kind": t.kind, "d": t.d,
                             "x": t.x + 8 + dx * 6, "y": t.y + 8 + dy * 6,
                             "shot": shot, "speed": 3 if t.enemy else (5.5 if t.boost else 4)})
        self.fx("shot", t.x + 8, t.y + 8, t.kind)
        return True

    def drop_bonus(self, t):
        if len(self.bonuses) >= 3:
            return
        self.bonus_id += 1
        self.bonuses.append({"id": self.bonus_id, "kind": random.choice(BONUSES),
                             "x": t.x + 8, "y": t.y + 8, "ttl": BONUS_DURATION})
        self.fx("drop", t.x + 8, t.y + 8)

    def kill_enemy(self, t, player, drop=True):
        self.tanks.remove(t)
        self.boom(t.x + 8, t.y + 8, 1)
        self.stats[player]["score"] += (t.kind - 10) * 100
        self.kills += 1
        if drop and (t.carrier or self.kills % 5 == 0):
            self.drop_bonus(t)

    def use_bonus(self, t, b):
        kind = b["kind"]
        self.fx("bonus", b["x"], b["y"], t.kind, kind)
        if kind == "guard":
            t.shield = max(t.shield, 30 * 8)
        elif kind == "boost":
            t.boost = 30 * 12
            t.cool = 0
        elif kind == "stasis":
            self.freeze = 30 * 6
        elif kind == "life":
            self.stats[t.kind]["lives"] = min(9, self.stats[t.kind]["lives"] + 1)
        elif kind == "pulse":
            for e in self.tanks[:]:
                if e.enemy and (e.x-t.x)**2 + (e.y-t.y)**2 < 75**2:
                    self.kill_enemy(e, t.kind, drop=False)
            self.bullets = [p for p in self.bullets if p["kind"] <= 10 or
                            (p["x"]-t.x-8)**2 + (p["y"]-t.y-8)**2 >= 75**2]
        elif kind == "repair":
            self.base_guard = 30 * 10
            for y in (23, 24, 25):
                for x in (11, 12, 13, 14):
                    if (y == 23 or x in (11, 14)) and self.map[y][x] == "." and not any(
                            o.x < x*8+8 and o.x+16 > x*8 and o.y < y*8+8 and o.y+16 > y*8
                            for o in self.tanks):
                        self.map[y][x] = "B"
                        self.mv += 1

    def pick_bonuses(self):
        for b in self.bonuses[:]:
            b["ttl"] -= 1
            if b["ttl"] <= 0:
                self.bonuses.remove(b)
                continue
            t = next((o for o in self.tanks if not o.enemy and
                      abs(o.x+8-b["x"]) < 13 and abs(o.y+8-b["y"]) < 13), None)
            if t:
                self.bonuses.remove(b)
                self.use_bonus(t, b)

    def hit(self, b):
        x, y, d = b["x"], b["y"], b["d"]
        if not (0 <= x < 208 and 0 <= y < 208):
            self.boom(x, y)
            return True
        stop = False
        for off in (-4, 3):
            px = x + (off if d % 2 == 0 else 0)
            py = y + (off if d % 2 else 0)
            if not (0 <= px < 208 and 0 <= py < 208):
                continue
            tx, ty = int(px // 8), int(py // 8)
            c = self.map[ty][tx]
            if c in "BSE":
                stop = True
                if c == "B":
                    self.map[ty][tx] = "."
                    self.mv += 1
                elif c == "E" and self.base and not self.base_guard:
                    self.base = False
                    self.over = True
                    self.boom(104, 200, 1)
        if stop:
            self.boom(x, y)
            return True
        for t in self.tanks:
            if t.enemy != (b["kind"] > 10) and abs(x - t.x - 8) < 9 and abs(y - t.y - 8) < 9:
                if t.shield:
                    return True
                t.hp -= 1
                self.boom(x, y)
                if t.hp <= 0:
                    if t.enemy:
                        self.kill_enemy(t, b["kind"])
                    else:
                        self.tanks.remove(t)
                        self.boom(t.x + 8, t.y + 8, 1)
                        self.stats[t.kind]["lives"] -= 1
                        t.boost = 0
                        self.respawn[t.kind] = 45
                return True
        return False

    def step(self):
        now = time.monotonic()
        self.events = [e for e in self.events if now - e[4] < .65]
        self.effects = [e for e in self.effects if now - e[6] < .65]
        status = self.status()
        if status == "clear":
            self.timer -= 1
            if not self.timer:
                if self.level + 1 < len(LEVELS):
                    self.load(self.level + 1)
                else:
                    self.win = True
        if status != "play":
            return
        for n in self.active():
            t = next((t for t in self.tanks if t.kind == n), None)
            if not t:
                slot = self.slots[n]
                if slot["q"]:
                    slot["ack"] = slot["q"][-1][0]
                    slot["q"].clear()
                if slot["shots"]:
                    slot["shot_ack"] = slot["shots"][-1]
                    slot["shots"].clear()
                if self.stats[n]["lives"] <= 0:
                    continue
                if self.respawn[n]:
                    self.respawn[n] -= 1
                    continue
                t = Tank(*SPAWNS[n - 1], n, 0)
                if any(abs(o.x - t.x) < 16 and abs(o.y - t.y) < 16 for o in self.tanks):
                    continue
                t.shield = 90
                self.tanks.append(t)
            s = self.slots[n]
            # одна команда = один шаг; запас позволяет догнать после задержки сети, но не ускориться
            s["credit"] = min(4, s["credit"] + 1)
            while s["q"] and s["credit"]:
                s["ack"], d = s["q"].popleft()
                s["credit"] -= 1
                self.drive(t, d)
            while s["shots"]:
                shot = s["shots"].popleft()
                s["shot_ack"] = shot
                self.shoot(t, shot)
            if s["f"] or self.latch[n]:  # совместимость со старым клиентом
                self.shoot(t)
            self.latch[n] = False
        self.pick_bonuses()
        self.freeze = max(0, self.freeze - 1)
        self.base_guard = max(0, self.base_guard - 1)
        enemies = [t for t in self.tanks if t.enemy]
        if self.spawn_wait:
            self.spawn_wait -= 1
        elif self.queue and len(enemies) < 4 + len(self.active()) // 3 + self.level // 17:
            x = random.choice((0, 96, 192))
            if not any(abs(o.x - x) < 16 and o.y < 16 for o in self.tanks):
                e = Tank(x, 0, self.queue.pop(), 2)
                e.shield = 20
                e.carrier = len(self.queue) % 4 == 2
                self.tanks.append(e)
                self.spawn_wait = 60
        for t in self.tanks:
            t.cool = max(0, t.cool - 1)
            t.shield = max(0, t.shield - 1)
            t.boost = max(0, t.boost - 1)
            if t.enemy and not self.freeze:
                moved = self.move(t, t.want, (1.7 if t.kind == 12 else 1.0) * DIFF[self.cfg["diff"]][0] * (1 + self.level * 0.006))
                if random.random() < (0.015 if moved else 0.15):
                    t.want = random.choices((0, 1, 2, 3), (1, 2, 4, 2))[0]
                if random.random() < DIFF[self.cfg["diff"]][1] * (1 + self.level * 0.02):
                    self.shoot(t)
        for b in self.bullets[:]:
            for _ in range(2):
                if b not in self.bullets:
                    break
                if b["kind"] > 10 and self.freeze:
                    break
                speed = b["speed"] / 2
                b["x"] += DIRS[b["d"]][0] * speed
                b["y"] += DIRS[b["d"]][1] * speed
                other = next((o for o in self.bullets if o is not b
                              and abs(o["x"] - b["x"]) < 5 and abs(o["y"] - b["y"]) < 5
                              and (o["kind"] > 10) != (b["kind"] > 10)), None)
                if other:
                    self.bullets.remove(other)
                    self.bullets.remove(b)
                elif self.hit(b):
                    self.bullets.remove(b)
        if all(self.stats[n]["lives"] <= 0 for n in self.active()):
            self.over = True
        elif not self.queue and not any(t.enemy for t in self.tanks) and not self.over:
            self.timer = 90


# сложность: (скорость врагов, частота стрельбы)
DIFF = {"easy": (0.8, 0.012), "normal": (1.0, 0.025), "hard": (1.25, 0.045)}


class Room(Game):
    """Комната на 8 игроков."""

    def __init__(self):
        self.started = False
        self.owner, self.password = "", ""
        self.cfg = {"level": 0, "lives": 3, "diff": "normal", "max": 8, "public": True}
        self.unlocked = self.record = 0
        self.recorded = False
        self.empty_since = time.monotonic()
        super().__init__()

    def online(self, n):
        return bool(self.slots[n]) and self.slots[n]["ws"] is not None

    def active(self):
        return [n for n in self.slots if self.online(n)]

    def host(self):
        on = self.active()
        return next((n for n in on if self.slots[n]["id"] == self.owner), on[0] if on else 0)

    def load(self, level):
        super().load(level)
        self.recorded = False
        self.unlocked = max(self.unlocked, level)

    def status(self):
        if not self.started:
            return "lobby"
        if self.over:
            return "over"
        if self.win:
            return "win"
        if not self.active():
            return "wait"
        return "clear" if self.timer else "play"

    def add(self, pid, name, ws):
        now = time.monotonic()
        n = next((n for n, s in self.slots.items() if s and s["id"] == pid), 0)
        if not n:
            if sum(map(bool, (s and (s["ws"] or now - s["left"] <= 120) for s in self.slots.values()))) >= self.cfg["max"]:
                return 0
            n = next((n for n, s in self.slots.items()
                      if not s or (s["ws"] is None and now - s["left"] > 120)), 0)
            if not n:
                return 0
            self.stats[n] = {"lives": self.cfg["lives"], "score": 0}
        self.slots[n] = {"id": pid, "name": name, "ws": ws, "left": now, "d": -1,
                         "f": False, "mv": -1, "busy": False,
                         "q": deque(maxlen=12), "credit": 0, "ack": 0, "seq": 0,
                         "shots": deque(maxlen=8), "shot_ack": 0, "shot_seq": 0}
        return n

    def step(self):
        self.tanks = [t for t in self.tanks if t.enemy or self.online(t.kind)]
        now = time.monotonic()
        for s in self.slots.values():
            if s and now - s.get("seen", now) > 1.5:  # связь зависла: танк не едет сам
                s["d"], s["f"] = -1, False
                s["q"].clear()
                s["shots"].clear()
        if self.status() != "play":
            for s in self.slots.values():
                if s:
                    s["q"].clear()
                    s["shots"].clear()
        super().step()

    def snapshot(self):
        return {
            "type": "state", "ts": int(time.monotonic() * 1000), "st": self.status(), "lv": self.level, "mv": self.mv,
            "run": self.run, "base": self.base, "host": self.host(), "total": len(LEVELS),
            "freeze": self.freeze, "base_guard": self.base_guard,
            "bonus": [[b["id"], b["kind"], b["x"], b["y"], b["ttl"]] for b in self.bonuses],
            "fx": [x[:6] for x in self.effects], "cfg": self.cfg, "unlocked": self.unlocked, "record": self.record,
            "left": len(self.queue) + sum(t.enemy for t in self.tanks),
            "p": [[n, s["name"], self.online(n), self.stats[n]["lives"], self.stats[n]["score"]]
                  for n, s in self.slots.items() if s],
            "t": [[t.id, round(t.x, 1), round(t.y, 1), t.d, t.kind, t.hp, t.shield > 0, t.carrier, t.boost > 0]
                  for t in self.tanks],
            "b": [[b["id"], round(b["x"], 1), round(b["y"], 1), b["d"], b["kind"], b["owner"], b["shot"], b["speed"]] for b in self.bullets],
            "e": [x[:4] for x in self.events],
        }
