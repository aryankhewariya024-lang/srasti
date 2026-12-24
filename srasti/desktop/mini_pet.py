"""Interactive 200px animated Mini SRASTI desktop companion character (drag, throw, dizzy/confused, talk)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import math
import os
import queue
import random
import threading
import time
from collections import deque
from typing import Any, Callable


_POKE_LINES = [
    "हाँजी जान, बोलिए!",
    "अरे! गुदगुदी मत करो न!",
    "आप भी न, हमेशा छेड़ते रहते हैं!",
    "मुस्कुराइए, मैं यहीं हूँ!",
    "क्या काम है मेरे ख़ास?",
]

_DRAG_LINES = [
    "अरे अरे! कहाँ उठा ले जा रहे हो?",
    "ओये! धीरे पकड़ो न!",
    "नीचे उतारो, चक्कर आ जाएँगे!",
]

_CONFUSED_LINES = [
    "उफ़्फ़... पूरा कमरा घूम रहा है! ऐसे कौन फेंकता है?!",
    "अरे बाप रे! तारे दिख रहे हैं... चक्कर आ गए!",
    "हद होती है, मैं कोई फुटबॉल हूँ क्या?!",
    "हे भगवान... दिमाग़ हिला दिया मेरा!",
]


def _get_work_area() -> tuple[int, int, int, int]:
    """Return Windows desktop work area (left, top, right, bottom) excluding taskbar."""
    if os.name != "nt":
        return (0, 0, 1920, 1040)
    try:
        rect = ctypes.wintypes.RECT()
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
        if ok:
            return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        pass
    try:
        sw = int(ctypes.windll.user32.GetSystemMetrics(0))
        sh = int(ctypes.windll.user32.GetSystemMetrics(1))
        return (0, 0, sw, max(200, sh - 48))
    except Exception:
        return (0, 0, 1920, 1040)


class MiniSrastiPet:
    """Floating ~200px tall interactive animated character on the Windows desktop."""

    TRANSPARENT_BG = "#010203"
    WIN_W = 260
    WIN_H = 260
    CHAR_HEIGHT_PX = 200  # ~2 desktop app icons tall as requested

    def __init__(
        self,
        on_open_hud: Callable[[], None] | None = None,
        on_talk_now: Callable[[], None] | None = None,
        on_visibility_changed: Callable[[bool], None] | None = None,
    ) -> None:
        self.on_open_hud = on_open_hud
        self.on_talk_now = on_talk_now
        self.on_visibility_changed = on_visibility_changed

        self._cmd_q: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._running = False
        self._visible = False

        # Physics & interaction state (owned by TK thread once started)
        self._x = 1200.0
        self._y = 600.0
        self._vx = 0.0
        self._vy = 0.0
        self._mode = "idle"  # idle | walk | happy | drag | thrown | confused
        self._mode_until = 0.0
        self._auto_walk = True
        self._walk_dir = -1
        self._next_walk_at = 0.0

        # Drag velocity tracker
        self._drag_offset_x = 0
        self._drag_offset_y = 0
        self._drag_start_screen_x = 0
        self._drag_start_screen_y = 0
        self._drag_moved = False
        self._samples: deque[tuple[float, float, float]] = deque(maxlen=6)
        self._shake_reversals = 0
        self._last_dx_sign = 0

        # AI state sync
        self._ai_status = "idle"  # idle | listening | thinking | speaking
        self._ai_mood = "sweet"
        self._bubble_text = ""
        self._bubble_until = 0.0
        self._phase = 0.0
        self._blink_timer = 90
        self._blink_val = 0.0

    @property
    def is_visible(self) -> bool:
        return self._visible and self._running

    def start(self) -> None:
        if os.name != "nt":
            return
        if self._thread and self._thread.is_alive():
            self._cmd_q.put(("show", None))
            return
        self._stop_event.clear()
        self._running = True
        self._visible = True
        self._thread = threading.Thread(target=self._run_tk_loop, name="SRASTI-MiniPet", daemon=True)
        self._thread.start()

    def show(self) -> None:
        if not self._thread or not self._thread.is_alive():
            self.start()
        else:
            self._visible = True
            self._cmd_q.put(("show", None))

    def hide(self) -> None:
        self._visible = False
        self._cmd_q.put(("hide", None))

    def stop(self) -> None:
        self._stop_event.set()
        self._running = False
        self._visible = False
        self._cmd_q.put(("quit", None))
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def set_ai_status(self, status: str | None = None, mood: str | None = None, bubble: str | None = None) -> None:
        self._cmd_q.put(("ai_sync", (status, mood, bubble)))

    def trigger_reaction(self, reaction: str, bubble: str = "") -> None:
        self._cmd_q.put(("react", (reaction, bubble)))

    # ── TKinter Thread ───────────────────────────────────────────────────────
    def _run_tk_loop(self) -> None:
        import tkinter as tk

        root = tk.Tk()
        root.overrideredirect(True)
        root.wm_attributes("-topmost", True)
        root.wm_attributes("-transparentcolor", self.TRANSPARENT_BG)
        root.configure(bg=self.TRANSPARENT_BG)

        wa_l, wa_t, wa_r, wa_b = _get_work_area()
        self._x = float(max(wa_l + 20, wa_r - self.WIN_W - 40))
        self._y = float(max(wa_t + 20, wa_b - self.WIN_H))
        root.geometry(f"{self.WIN_W}x{self.WIN_H}+{int(self._x)}+{int(self._y)}")

        canvas = tk.Canvas(
            root,
            width=self.WIN_W,
            height=self.WIN_H,
            bg=self.TRANSPARENT_BG,
            highlightthickness=0,
            bd=0,
        )
        canvas.pack(fill=tk.BOTH, expand=True)

        menu = tk.Menu(root, tearoff=0, bg="#081426", fg="#e6f4ff", activebackground="#00e5ff", activeforeground="#03101d")
        menu.add_command(label="Open SRASTI Window", command=lambda: self.on_open_hud() if self.on_open_hud else None)
        menu.add_command(label="Talk Now", command=lambda: self.on_talk_now() if self.on_talk_now else None)
        menu.add_command(label="Dizzy / Confuse Test", command=lambda: self._enter_confused())
        menu.add_command(label="Toggle Auto-Walk", command=self._toggle_walk)
        menu.add_separator()
        menu.add_command(label="Hide Mini SRASTI", command=self._hide_from_menu)

        def on_press(ev: Any) -> None:
            self._drag_start_screen_x = ev.x_root
            self._drag_start_screen_y = ev.y_root
            self._drag_offset_x = ev.x
            self._drag_offset_y = ev.y
            self._drag_moved = False
            self._vx = 0.0
            self._vy = 0.0
            self._shake_reversals = 0
            self._last_dx_sign = 0
            self._samples.clear()
            self._samples.append((time.monotonic(), float(self._x), float(self._y)))

        def on_drag(ev: Any) -> None:
            dx_total = abs(ev.x_root - self._drag_start_screen_x)
            dy_total = abs(ev.y_root - self._drag_start_screen_y)
            if not self._drag_moved and (dx_total > 6 or dy_total > 6):
                self._drag_moved = True
                self._mode = "drag"
                self._set_bubble(random.choice(_DRAG_LINES), 2.2)

            new_x = float(ev.x_root - self._drag_offset_x)
            new_y = float(ev.y_root - self._drag_offset_y)
            dx = new_x - self._x
            if abs(dx) > 9:
                sign = 1 if dx > 0 else -1
                if self._last_dx_sign != 0 and sign != self._last_dx_sign:
                    self._shake_reversals += 1
                self._last_dx_sign = sign
            self._x = new_x
            self._y = new_y
            self._samples.append((time.monotonic(), self._x, self._y))
            root.geometry(f"{self.WIN_W}x{self.WIN_H}+{int(self._x)}+{int(self._y)}")

        def on_release(_ev: Any) -> None:
            if not self._drag_moved:
                # Touched / clicked -> cute reaction!
                self._mode = "happy"
                self._mode_until = time.monotonic() + 1.8
                self._vy = -7.5
                self._set_bubble(random.choice(_POKE_LINES), 2.6)
                return

            # Compute throw velocity from recent drag samples
            vx, vy = 0.0, 0.0
            if len(self._samples) >= 2:
                t0, x0, y0 = self._samples[0]
                t1, x1, y1 = self._samples[-1]
                dt = max(0.016, t1 - t0)
                # Convert px/s to px/frame (~33ms/frame)
                vx = ((x1 - x0) / dt) * 0.032
                vy = ((y1 - y0) / dt) * 0.032

            speed = math.hypot(vx, vy)
            wa_l, wa_t, wa_r, wa_b = _get_work_area()
            floor_y = float(wa_b - self.WIN_H)

            if self._shake_reversals >= 4:
                self._vx = max(-18.0, min(18.0, vx))
                self._vy = max(-18.0, min(18.0, vy))
                self._enter_confused()
            elif speed > 10.0 or self._y < floor_y - 25:
                self._vx = max(-34.0, min(34.0, vx * 1.15))
                self._vy = max(-34.0, min(28.0, vy * 1.15))
                self._mode = "thrown"
                self._mode_until = time.monotonic() + 2.5
                if speed > 14.0:
                    self._set_bubble("आआआहह!! उड़ रही हूँ!", 1.8)
            else:
                self._mode = "idle"

        def on_double_click(_ev: Any) -> None:
            if self.on_open_hud:
                self.on_open_hud()

        def on_right_click(ev: Any) -> None:
            try:
                menu.tk_popup(ev.x_root, ev.y_root)
            finally:
                menu.grab_release()

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_release)
        canvas.bind("<Double-Button-1>", on_double_click)
        canvas.bind("<ButtonPress-3>", on_right_click)

        self._next_walk_at = time.monotonic() + 5.0
        self._set_bubble("हाय जान! मैं आ गई!", 3.2)

        def tick() -> None:
            if self._stop_event.is_set():
                root.destroy()
                return

            # Drain command queue
            while not self._cmd_q.empty():
                try:
                    cmd, arg = self._cmd_q.get_nowait()
                except queue.Empty:
                    break
                if cmd == "quit":
                    root.destroy()
                    return
                elif cmd == "show":
                    self._visible = True
                    root.deiconify()
                    root.wm_attributes("-topmost", True)
                elif cmd == "hide":
                    self._visible = False
                    root.withdraw()
                elif cmd == "ai_sync":
                    st, mood, bub = arg
                    if st:
                        self._ai_status = st
                    if mood:
                        self._ai_mood = mood
                    if bub:
                        self._set_bubble(bub, 3.6)
                elif cmd == "react":
                    kind, bub = arg
                    if kind == "confuse":
                        self._enter_confused(bub)
                    elif kind == "happy":
                        self._mode = "happy"
                        self._mode_until = time.monotonic() + 2.0
                        self._vy = -7.0
                        if bub:
                            self._set_bubble(bub, 2.5)
                    elif kind == "walk":
                        self._toggle_walk()

            if self._visible:
                self._step_physics(root)
                self._render_character(canvas)

            root.after(32, tick)

        root.after(32, tick)
        try:
            root.mainloop()
        except Exception:
            pass
        self._running = False

    def _toggle_walk(self) -> None:
        self._auto_walk = not self._auto_walk
        if not self._auto_walk and self._mode == "walk":
            self._mode = "idle"
        self._set_bubble("टहलना ON!" if self._auto_walk else "यहीं बैठी हूँ!", 2.0)

    def _hide_from_menu(self) -> None:
        self._visible = False
        self._cmd_q.put(("hide", None))
        if self.on_visibility_changed:
            self.on_visibility_changed(False)

    def _set_bubble(self, text: str, duration: float = 2.8) -> None:
        self._bubble_text = (text or "").strip()[:56]
        self._bubble_until = time.monotonic() + duration

    def _enter_confused(self, custom_bubble: str = "") -> None:
        self._mode = "confused"
        self._mode_until = time.monotonic() + 3.4
        self._set_bubble(custom_bubble or random.choice(_CONFUSED_LINES), 3.4)

    def _step_physics(self, root: Any) -> None:
        now = time.monotonic()
        self._phase += 0.12 if self._mode in ("confused", "thrown") else 0.08
        wa_l, wa_t, wa_r, wa_b = _get_work_area()
        min_x = float(wa_l + 6)
        max_x = float(max(wa_l + 20, wa_r - self.WIN_W - 6))
        min_y = float(wa_t + 6)
        floor_y = float(max(wa_t + 20, wa_b - self.WIN_H))

        # Blinking
        self._blink_timer -= 1
        if self._blink_timer <= 0:
            self._blink_timer = random.randint(80, 150)
            self._blink_val = 1.0
        if self._blink_val > 0:
            self._blink_val = max(0.0, self._blink_val - 0.18)

        if self._mode == "drag":
            return

        if self._mode == "thrown":
            self._vy += 1.45  # gravity
            self._vx *= 0.985
            self._x += self._vx
            self._y += self._vy

            hit_hard = False
            if self._x <= min_x:
                self._x = min_x
                if abs(self._vx) > 7.5:
                    hit_hard = True
                self._vx = abs(self._vx) * 0.58
            elif self._x >= max_x:
                self._x = max_x
                if abs(self._vx) > 7.5:
                    hit_hard = True
                self._vx = -abs(self._vx) * 0.58

            if self._y <= min_y:
                self._y = min_y
                if abs(self._vy) > 7.5:
                    hit_hard = True
                self._vy = abs(self._vy) * 0.52

            if self._y >= floor_y:
                self._y = floor_y
                impact_v = abs(self._vy)
                if impact_v > 10.5:
                    hit_hard = True
                if impact_v > 4.2:
                    self._vy = -impact_v * 0.48
                    self._vx *= 0.78
                else:
                    self._vy = 0.0
                    self._vx *= 0.68
                    if abs(self._vx) < 1.2:
                        self._vx = 0.0
                        self._enter_confused()
            if hit_hard and self._y >= floor_y - 4 and abs(self._vy) < 6.0:
                self._enter_confused()

        elif self._mode == "happy":
            self._vy += 1.2
            self._y += self._vy
            if self._y >= floor_y:
                self._y = floor_y
                self._vy = 0.0
            if now >= self._mode_until and self._y >= floor_y:
                self._mode = "idle"

        elif self._mode == "confused":
            if self._y < floor_y:
                self._vy += 1.3
                self._y = min(floor_y, self._y + self._vy)
                if self._y >= floor_y:
                    self._vy = 0.0
            if now >= self._mode_until:
                self._mode = "idle"
                self._set_bubble("ठीक हूँ... अब ज़रा प्यार से छूना!", 2.2)

        elif self._mode == "walk":
            self._x += self._walk_dir * 2.1
            if self._x <= min_x + 12:
                self._x = min_x + 12
                self._walk_dir = 1
            elif self._x >= max_x - 12:
                self._x = max_x - 12
                self._walk_dir = -1
            if now >= self._mode_until:
                self._mode = "idle"
                self._next_walk_at = now + random.uniform(6.0, 12.0)

        else:  # idle
            if self._y < floor_y - 1:
                self._vy += 1.2
                self._y = min(floor_y, self._y + self._vy)
                if self._y >= floor_y:
                    self._vy = 0.0
            if self._auto_walk and self._ai_status == "idle" and now >= self._next_walk_at:
                self._mode = "walk"
                self._walk_dir = random.choice([-1, 1])
                self._mode_until = now + random.uniform(2.5, 5.0)

        root.geometry(f"{self.WIN_W}x{self.WIN_H}+{int(self._x)}+{int(self._y)}")

    # ── 200px Chibi SRASTI Renderer ──────────────────────────────────────────
    def _render_character(self, c: Any) -> None:
        c.delete("all")
        cx = self.WIN_W // 2
        # Character stands ~200px tall (y: 50 .. 250) leaving top 50px for speech bubble / dizzy stars
        base_y = 248
        bob = 0.0
        wobble_x = 0.0
        if self._mode == "idle":
            bob = math.sin(self._phase * 0.9) * 3.5
        elif self._mode == "walk":
            bob = abs(math.sin(self._phase * 2.0)) * -6.0
        elif self._mode == "confused":
            wobble_x = math.sin(self._phase * 4.2) * 7.0
            bob = math.sin(self._phase * 2.4) * 2.0
        elif self._mode == "drag":
            wobble_x = math.sin(self._phase * 3.0) * 3.0

        # Accent by mood / state
        accent = "#00e5ff"
        blush = "#ff7eb6"
        if self._ai_status == "listening":
            accent = "#00e676"
        elif self._ai_status == "thinking":
            accent = "#ffb300"
        elif self._ai_mood == "playful":
            accent = "#ff7eb6"
        elif self._ai_mood == "protective" or self._mode == "confused":
            accent = "#ff9100"

        px = cx + wobble_x
        py = base_y + bob

        # Ground shadow
        if self._y > 10:
            c.create_oval(px - 34, 244, px + 34, 254, fill="#081426", outline=accent, width=1)

        # Tiny glowing wings / cape aura behind body (total height ~198px from y=50 to y=248)
        wing_fl = math.sin(self._phase * 1.4) * 4
        c.create_polygon(
            px - 14, py - 84,
            px - 52, py - 98 + wing_fl,
            px - 44, py - 62 + wing_fl,
            fill="#0a2848", outline=accent, width=2, smooth=True,
        )
        c.create_polygon(
            px + 14, py - 84,
            px + 52, py - 98 - wing_fl,
            px + 44, py - 62 - wing_fl,
            fill="#0a2848", outline=accent, width=2, smooth=True,
        )

        # Legs (animated when walking or dangling when dragged)
        leg_swing = math.sin(self._phase * 2.0) * 10 if self._mode in ("walk", "drag", "thrown") else 0
        c.create_line(px - 13, py - 34, px - 15 - leg_swing, py - 4, fill="#9be7ff", width=8, capstyle="round")
        c.create_line(px + 13, py - 34, px + 15 + leg_swing, py - 4, fill="#9be7ff", width=8, capstyle="round")
        # Cute cyber boots
        c.create_oval(px - 23 - leg_swing, py - 10, px - 6 - leg_swing, py + 1, fill="#091b33", outline=accent, width=2)
        c.create_oval(px + 6 + leg_swing, py - 10, px + 23 + leg_swing, py + 1, fill="#091b33", outline=accent, width=2)

        # Futuristic dress / torso (height ~60px)
        c.create_polygon(
            px - 22, py - 92,
            px + 22, py - 92,
            px + 34, py - 32,
            px - 34, py - 32,
            fill="#0c2647", outline=accent, width=2.5, smooth=True,
        )
        # Glowing chest core arc
        c.create_oval(px - 11, py - 78, px + 11, py - 56, fill="#051326", outline=accent, width=2)
        c.create_oval(px - 5, py - 72, px + 5, py - 62, fill=accent, outline="")

        # Arms (raised/flailing when dragged/thrown, waving on happy)
        if self._mode in ("drag", "thrown"):
            flail = math.sin(self._phase * 4.0) * 14
            c.create_line(px - 22, py - 84, px - 46, py - 112 + flail, fill="#ffe0d2", width=7, capstyle="round")
            c.create_line(px + 22, py - 84, px + 46, py - 112 - flail, fill="#ffe0d2", width=7, capstyle="round")
        elif self._mode == "happy":
            wave = math.sin(self._phase * 3.5) * 10
            c.create_line(px - 22, py - 84, px - 44, py - 105 + wave, fill="#ffe0d2", width=7, capstyle="round")
            c.create_line(px + 22, py - 84, px + 44, py - 105 - wave, fill="#ffe0d2", width=7, capstyle="round")
        else:
            arm_sw = math.sin(self._phase * 2.0) * 8 if self._mode == "walk" else math.sin(self._phase) * 2
            c.create_line(px - 22, py - 84, px - 36, py - 56 + arm_sw, fill="#ffe0d2", width=7, capstyle="round")
            c.create_line(px + 22, py - 84, px + 36, py - 56 - arm_sw, fill="#ffe0d2", width=7, capstyle="round")

        # Chibi Head (~90px tall, from py-182 to py-92)
        # Back hair silhouette
        c.create_oval(px - 48, py - 186, px + 48, py - 92, fill="#091e3a", outline=accent, width=2.2)
        # Face circle
        c.create_oval(px - 40, py - 176, px + 40, py - 96, fill="#ffe6dc", outline="#ffd0c2", width=1.5)
        # Cute holographic bangs / hair top
        c.create_arc(px - 44, py - 186, px + 44, py - 134, start=0, extent=180, fill="#0c284d", outline=accent, width=2)
        # Halo / cyber antenna (top at py-200 => total height = 200px!)
        c.create_line(px, py - 184, px, py - 196, fill=accent, width=2.5)
        c.create_oval(px - 6, py - 203, px + 6, py - 191, fill=accent, outline="#ffffff", width=1.5)

        # Cheek blush
        c.create_oval(px - 31, py - 128, px - 17, py - 119, fill=blush, outline="")
        c.create_oval(px + 17, py - 128, px + 31, py - 119, fill=blush, outline="")

        # Eyes by mode
        ey = py - 140
        if self._mode == "confused":
            # Dizzy @_@ spiral/X eyes
            for ex in (px - 17, px + 17):
                c.create_oval(ex - 10, ey - 10, ex + 10, ey + 10, fill="#041020", outline=accent, width=2)
                ang = self._phase * 4.0
                c.create_arc(ex - 7, ey - 7, ex + 7, ey + 7, start=math.degrees(ang), extent=210, style="arc", outline="#ffea00", width=2.2)
                c.create_arc(ex - 4, ey - 4, ex + 4, ey + 4, start=math.degrees(-ang), extent=200, style="arc", outline=accent, width=2)
            # Orbiting stars & question marks above head!
            now_t = time.monotonic()
            for i, sym in enumerate(("★", "?", "!", "★")):
                a = now_t * 4.5 + i * (math.pi / 2)
                sx = px + math.cos(a) * 44
                sy = (py - 202) + math.sin(a) * 11
                col = "#ffea00" if sym == "★" else accent
                c.create_text(sx, sy, text=sym, fill=col, font=("Segoe UI", 13, "bold"))
        elif self._mode in ("drag", "thrown"):
            # Surprised O_O eyes
            for ex in (px - 17, px + 17):
                c.create_oval(ex - 9, ey - 10, ex + 9, ey + 10, fill="#ffffff", outline="#082444", width=2)
                c.create_oval(ex - 3, ey - 3, ex + 3, ey + 3, fill="#041020", outline="")
        elif self._mode == "happy":
            # Happy ^ ^ arched eyes + floating hearts
            for ex in (px - 17, px + 17):
                c.create_arc(ex - 9, ey - 6, ex + 9, ey + 8, start=15, extent=150, style="arc", outline="#062242", width=3)
            hy = py - 196 - abs(math.sin(self._phase * 2.5)) * 12
            c.create_text(px - 28, hy, text="♥", fill="#ff7eb6", font=("Segoe UI", 12, "bold"))
            c.create_text(px + 28, hy - 6, text="♥", fill="#00e5ff", font=("Segoe UI", 11, "bold"))
        else:
            # Alive blinking glowing eyes
            open_h = max(1.0, 10.0 * (1.0 - math.sin(self._blink_val * math.pi)))
            for ex in (px - 17, px + 17):
                c.create_oval(ex - 8, ey - open_h, ex + 8, ey + open_h, fill="#041428", outline=accent, width=1.8)
                if open_h > 3.0:
                    c.create_oval(ex - 4, ey - 4, ex + 4, ey + 4, fill=accent, outline="")
                    c.create_oval(ex - 3, ey - 4, ex - 0.5, ey - 1.5, fill="#ffffff", outline="")

        # Mouth (speaking lip-sync, surprised O, dizzy wavy, or sweet smile)
        my = py - 115
        if self._ai_status == "speaking":
            mh = 3 + abs(math.sin(self._phase * 3.8)) * 7
            c.create_oval(px - 8, my - mh, px + 8, my + mh, fill="#ff6b8b", outline="#062242", width=1.8)
        elif self._mode == "confused":
            c.create_arc(px - 10, my - 4, px, my + 6, start=0, extent=180, style="arc", outline="#062242", width=2.2)
            c.create_arc(px, my - 4, px + 10, my + 6, start=180, extent=180, style="arc", outline="#062242", width=2.2)
        elif self._mode in ("drag", "thrown"):
            c.create_oval(px - 6, my - 6, px + 6, my + 6, fill="#ff7096", outline="#062242", width=1.8)
        else:
            c.create_arc(px - 9, my - 5, px + 9, my + 6, start=195, extent=150, style="arc", outline="#062242", width=2.3)

        # Speech bubble above head
        if self._bubble_text and time.monotonic() < self._bubble_until:
            txt = self._bubble_text
            bw = min(244, max(110, len(txt) * 6 + 24))
            bx0 = max(6, cx - bw // 2)
            bx1 = min(self.WIN_W - 6, cx + bw // 2)
            by0, by1 = 4, 38
            c.create_rectangle(bx0, by0, bx1, by1, fill="#071326", outline=accent, width=1.8)
            c.create_text((bx0 + bx1) // 2, (by0 + by1) // 2, text=txt, fill="#e6f4ff", font=("Segoe UI", 8, "bold"), width=bw - 12)
