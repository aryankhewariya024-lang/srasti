"""Interactive 200px animated Floral-Cap Pikachu desktop companion for SRASTI (drag, throw, dizzy/confused, talk)."""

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

from PIL import Image, ImageDraw, ImageTk


_POKE_LINES = [
    "पीका-सृष्टि हाज़िर है जान!",
    "अरे! गुदगुदी मत करो न!",
    "आप भी न, हमेशा छेड़ते रहते हैं!",
    "मुस्कुराइए, मैं यहीं हूँ!",
    "पीका-पीका! क्या काम है मेरे ख़ास?",
]

_DRAG_LINES = [
    "अरे अरे! कहाँ उठा ले जा रहे हो?",
    "ओये! धीरे पकड़ो न!",
    "नीचे उतारो, मेरी टोपी गिर जाएगी!",
]

_CONFUSED_LINES = [
    "उफ़्फ़... पूरा कमरा घूम रहा है! ऐसे कौन फेंकता है?!",
    "अरे बाप रे! तारे दिख रहे हैं... चक्कर आ गए!",
    "हद होती है, मैं कोई पोकबॉल हूँ क्या?!",
    "हे भगवान... दिमाग़ हिला दिया मेरा!",
]


def _get_work_area() -> tuple[int, int, int, int]:
    """Return Windows desktop work area (left, top, right, bottom) excluding taskbar."""
    if os.name != "nt":
        return (0, 0, 1920, 1040)
    try:
        rect = ctypes.wintypes.RECT()
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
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


def _draw_flower(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, petal_col: tuple[int, int, int, int], center_col: tuple[int, int, int, int]) -> None:
    """Draw a crisp 5-petal tropical hibiscus flower."""
    for i in range(5):
        ang = i * (2 * math.pi / 5) - math.pi / 2
        px = cx + math.cos(ang) * (r * 0.58)
        py = cy + math.sin(ang) * (r * 0.58)
        pr = r * 0.48
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=petal_col)
    cr = r * 0.28
    draw.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=center_col)


def _render_pikachu_sprite(
    *,
    eye_mode: str = "open",      # open | blink | happy | surprised | dizzy
    mouth_mode: str = "smile",   # smile | laugh | open_o | talk_open | wavy
    walk_phase: int = 0,         # 0 | 1 | 2
    arms_up: bool = False,
    tail_tilt: float = 0.0,
    ear_tilt: float = 0.0,
    dizzy_phase: float = 0.0,
    accent_hex: str = "#00e5ff",
) -> Image.Image:
    """Render a 2x-supersampled, anti-aliased 260x260 sprite (~200px tall floral-cap Pikachu)."""
    S = 2  # 2x supersampling for silky curves
    W, H = 260 * S, 260 * S
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Coordinate origin: character stands on y = 248 (leaving top ~48px for speech bubble / dizzy stars)
    cx = 130.0 * S
    base_y = 246.0 * S

    y_main = (255, 222, 68, 255)
    y_shade = (236, 178, 28, 255)
    y_hi = (255, 244, 150, 255)
    outline = (65, 42, 18, 255)
    ear_tip = (24, 24, 34, 255)
    cheek_red = (229, 28, 42, 255)
    cheek_hi = (255, 110, 120, 255)

    # 1. Zigzag Lightning Bolt Tail (right/back side)
    tw = tail_tilt * S
    tail_pts = [
        (cx + 22 * S, base_y - 36 * S),
        (cx + 46 * S + tw, base_y - 54 * S),
        (cx + 38 * S + tw, base_y - 68 * S),
        (cx + 66 * S + tw * 1.3, base_y - 88 * S),
        (cx + 54 * S + tw * 1.3, base_y - 102 * S),
        (cx + 86 * S + tw * 1.6, base_y - 134 * S),
        (cx + 62 * S + tw * 1.4, base_y - 134 * S),
        (cx + 44 * S + tw, base_y - 104 * S),
        (cx + 50 * S + tw, base_y - 90 * S),
        (cx + 28 * S + tw, base_y - 70 * S),
        (cx + 32 * S, base_y - 56 * S),
        (cx + 16 * S, base_y - 42 * S),
    ]
    d.polygon(tail_pts, fill=y_main, outline=outline)
    # Brown base of tail
    d.polygon(
        [
            (cx + 22 * S, base_y - 36 * S),
            (cx + 46 * S + tw, base_y - 54 * S),
            (cx + 38 * S + tw, base_y - 68 * S),
            (cx + 28 * S + tw, base_y - 70 * S),
            (cx + 32 * S, base_y - 56 * S),
            (cx + 16 * S, base_y - 42 * S),
        ],
        fill=(132, 54, 18, 255),
        outline=outline,
    )

    # 2. Chubby Lower Legs & Feet
    step_l = -7 * S if walk_phase == 1 else (5 * S if walk_phase == 2 else 0)
    step_r = 5 * S if walk_phase == 1 else (-7 * S if walk_phase == 2 else 0)
    # Left leg & foot
    d.ellipse((cx - 34 * S, base_y - 46 * S + step_l, cx - 6 * S, base_y - 10 * S + step_l), fill=y_shade, outline=outline, width=2 * S)
    d.ellipse((cx - 38 * S, base_y - 16 * S + step_l, cx - 10 * S, base_y - 2 * S + step_l), fill=y_main, outline=outline, width=2 * S)
    # Right leg & foot
    d.ellipse((cx + 6 * S, base_y - 46 * S + step_r, cx + 34 * S, base_y - 10 * S + step_r), fill=y_shade, outline=outline, width=2 * S)
    d.ellipse((cx + 10 * S, base_y - 16 * S + step_r, cx + 38 * S, base_y - 2 * S + step_r), fill=y_main, outline=outline, width=2 * S)

    # 3. Torso + Floral Hawaiian Shirt
    # Base chubby body
    d.ellipse((cx - 38 * S, base_y - 98 * S, cx + 38 * S, base_y - 24 * S), fill=y_main, outline=outline, width=2 * S)
    # Hawaiian shirt jacket panels (sky-periwinkle with floral print & open V-neck)
    shirt_bg = (96, 146, 232, 255)
    shirt_edge = (54, 88, 170, 255)
    d.chord((cx - 40 * S, base_y - 98 * S, cx + 40 * S, base_y - 30 * S), start=345, end=195, fill=shirt_bg, outline=shirt_edge, width=2 * S)
    # Left & right sleeves
    d.polygon(
        [(cx - 36 * S, base_y - 92 * S), (cx - 54 * S, base_y - 78 * S), (cx - 44 * S, base_y - 58 * S), (cx - 28 * S, base_y - 68 * S)],
        fill=shirt_bg, outline=shirt_edge,
    )
    d.polygon(
        [(cx + 36 * S, base_y - 92 * S), (cx + 54 * S, base_y - 78 * S), (cx + 44 * S, base_y - 58 * S), (cx + 28 * S, base_y - 68 * S)],
        fill=shirt_bg, outline=shirt_edge,
    )
    # Open V-neck showing yellow chest
    d.polygon(
        [(cx - 14 * S, base_y - 96 * S), (cx + 14 * S, base_y - 96 * S), (cx, base_y - 68 * S)],
        fill=y_main,
    )
    # Collar flaps
    d.polygon([(cx - 15 * S, base_y - 96 * S), (cx - 24 * S, base_y - 82 * S), (cx - 4 * S, base_y - 78 * S)], fill=(244, 246, 255, 255), outline=shirt_edge)
    d.polygon([(cx + 15 * S, base_y - 96 * S), (cx + 24 * S, base_y - 82 * S), (cx + 4 * S, base_y - 78 * S)], fill=(244, 246, 255, 255), outline=shirt_edge)

    # Tropical hibiscus flowers on the Hawaiian shirt!
    _draw_flower(d, cx - 22 * S, base_y - 68 * S, 9 * S, (238, 66, 152, 255), (255, 215, 64, 255))
    _draw_flower(d, cx + 22 * S, base_y - 64 * S, 9 * S, (255, 112, 67, 255), (255, 235, 90, 255))
    _draw_flower(d, cx - 10 * S, base_y - 46 * S, 8 * S, (255, 245, 250, 255), (238, 66, 152, 255))
    _draw_flower(d, cx + 14 * S, base_y - 44 * S, 7.5 * S, (238, 66, 152, 255), (255, 235, 90, 255))
    _draw_flower(d, cx - 42 * S, base_y - 74 * S, 6.5 * S, (255, 138, 101, 255), (255, 245, 160, 255))
    _draw_flower(d, cx + 42 * S, base_y - 74 * S, 6.5 * S, (240, 98, 146, 255), (255, 245, 160, 255))

    # 4. Cute Yellow Arms peeking from sleeves
    if arms_up:
        # Raised cheering/waving arms (like in the uploaded photo!)
        d.ellipse((cx - 58 * S, base_y - 106 * S, cx - 36 * S, base_y - 74 * S), fill=y_main, outline=outline, width=2 * S)
        d.ellipse((cx + 36 * S, base_y - 106 * S, cx + 58 * S, base_y - 74 * S), fill=y_main, outline=outline, width=2 * S)
    else:
        d.ellipse((cx - 54 * S, base_y - 74 * S, cx - 34 * S, base_y - 48 * S), fill=y_main, outline=outline, width=2 * S)
        d.ellipse((cx + 34 * S, base_y - 74 * S, cx + 54 * S, base_y - 48 * S), fill=y_main, outline=outline, width=2 * S)

    # 5. Tall Pointed Pikachu Ears with Black Tips
    ew = ear_tilt * S
    # Left ear (pointed tip)
    l_ear = [
        (cx - 32 * S, base_y - 154 * S),
        (cx - 54 * S - ew, base_y - 214 * S),
        (cx - 12 * S, base_y - 166 * S),
    ]
    d.polygon(l_ear, fill=y_main, outline=outline)
    d.polygon(
        [
            (cx - 47 * S - ew * 0.7, base_y - 195 * S),
            (cx - 54 * S - ew, base_y - 214 * S),
            (cx - 34 * S - ew * 0.5, base_y - 191 * S),
        ],
        fill=ear_tip,
    )
    # Right ear (pointed tip)
    r_ear = [
        (cx + 32 * S, base_y - 154 * S),
        (cx + 56 * S + ew, base_y - 208 * S),
        (cx + 12 * S, base_y - 166 * S),
    ]
    d.polygon(r_ear, fill=y_main, outline=outline)
    d.polygon(
        [
            (cx + 48 * S + ew * 0.7, base_y - 191 * S),
            (cx + 56 * S + ew, base_y - 208 * S),
            (cx + 35 * S + ew * 0.5, base_y - 187 * S),
        ],
        fill=ear_tip,
    )

    # 6. Chubby Pikachu Head
    d.ellipse((cx - 46 * S, base_y - 172 * S, cx + 46 * S, base_y - 88 * S), fill=y_main, outline=outline, width=2 * S)
    # Soft upper-face highlight
    d.ellipse((cx - 32 * S, base_y - 162 * S, cx + 32 * S, base_y - 122 * S), fill=y_hi)

    # 7. White & Pink Floral Baseball Cap!
    cap_white = (248, 250, 255, 255)
    cap_pink_brim = (244, 132, 168, 255)
    cap_outline = (160, 140, 165, 255)
    # Cap dome
    d.chord((cx - 40 * S, base_y - 190 * S, cx + 40 * S, base_y - 134 * S), start=180, end=360, fill=cap_white, outline=cap_outline, width=2 * S)
    # Top button
    d.ellipse((cx - 4 * S, base_y - 193 * S, cx + 4 * S, base_y - 187 * S), fill=cap_pink_brim, outline=cap_outline)
    # Hibiscus flowers on cap
    _draw_flower(d, cx - 8 * S, base_y - 171 * S, 11 * S, (255, 94, 58, 255), (255, 224, 66, 255))
    _draw_flower(d, cx + 18 * S, base_y - 168 * S, 8.5 * S, (240, 82, 154, 255), (255, 240, 120, 255))
    _draw_flower(d, cx - 26 * S, base_y - 166 * S, 7 * S, (77, 208, 225, 255), (255, 230, 90, 255))
    # Curved pink visor/brim
    d.chord((cx - 46 * S, base_y - 166 * S, cx + 36 * S, base_y - 144 * S), start=170, end=370, fill=cap_pink_brim, outline=(195, 78, 120, 255), width=2 * S)

    # 8. Bright Red Cheeks
    for chx in (cx - 31 * S, cx + 31 * S):
        d.ellipse((chx - 10 * S, base_y - 126 * S, chx + 10 * S, base_y - 106 * S), fill=cheek_red, outline=(170, 15, 25, 255), width=1 * S)
        d.ellipse((chx - 5 * S, base_y - 122 * S, chx + 1 * S, base_y - 116 * S), fill=cheek_hi)

    # 9. Tiny Cute Nose
    d.polygon([(cx - 3 * S, base_y - 127 * S), (cx + 3 * S, base_y - 127 * S), (cx, base_y - 123 * S)], fill=(35, 25, 20, 255))

    # 10. Expressive Animated Eyes
    ey = base_y - 134 * S
    for side, ex in ((-1, cx - 18 * S), (1, cx + 18 * S)):
        if eye_mode == "happy":
            # Joyful ^ ^ arched eyes just like the photo!
            d.arc((ex - 10 * S, ey - 8 * S, ex + 10 * S, ey + 10 * S), start=190, end=350, fill=(28, 20, 18, 255), width=4 * S)
        elif eye_mode == "blink":
            d.line((ex - 9 * S, ey, ex + 9 * S, ey), fill=(28, 20, 18, 255), width=3 * S)
        elif eye_mode == "surprised":
            d.ellipse((ex - 9 * S, ey - 9 * S, ex + 9 * S, ey + 9 * S), fill=(255, 255, 255, 255), outline=(28, 20, 18, 255), width=2 * S)
            d.ellipse((ex - 3.5 * S, ey - 3.5 * S, ex + 3.5 * S, ey + 3.5 * S), fill=(20, 18, 24, 255))
        elif eye_mode == "dizzy":
            # Spinning @_@ spiral eyes!
            d.ellipse((ex - 10 * S, ey - 10 * S, ex + 10 * S, ey + 10 * S), fill=(255, 252, 230, 255), outline=(28, 20, 18, 255), width=2 * S)
            deg = int(math.degrees(dizzy_phase)) % 360
            d.arc((ex - 7 * S, ey - 7 * S, ex + 7 * S, ey + 7 * S), start=deg, end=deg + 220, fill=(220, 40, 40, 255), width=3 * S)
            d.arc((ex - 3.5 * S, ey - 3.5 * S, ex + 3.5 * S, ey + 3.5 * S), start=-deg, end=-deg + 210, fill=(28, 20, 18, 255), width=2 * S)
        else:
            # Shiny dark anime eyes with bright white catchlights
            d.ellipse((ex - 8 * S, ey - 9 * S, ex + 8 * S, ey + 9 * S), fill=(22, 18, 22, 255))
            d.ellipse((ex - 4 * S, ey - 6 * S, ex + 2 * S, ey), fill=(255, 255, 255, 255))
            d.ellipse((ex + 1 * S, ey + 2 * S, ex + 4 * S, ey + 5 * S), fill=(255, 255, 255, 220))

    # 11. Expressive Animated Mouth
    my = base_y - 115 * S
    if mouth_mode == "laugh" or mouth_mode == "talk_open":
        mh = (11 if mouth_mode == "laugh" else 8) * S
        d.chord((cx - 11 * S, my - 4 * S, cx + 11 * S, my + mh * 1.6), start=0, end=180, fill=(135, 24, 48, 255), outline=(45, 20, 20, 255), width=2 * S)
        # Pink tongue
        d.chord((cx - 7 * S, my + 2 * S, cx + 7 * S, my + mh * 1.5), start=0, end=180, fill=(255, 118, 152, 255))
    elif mouth_mode == "open_o":
        d.ellipse((cx - 6 * S, my - 2 * S, cx + 6 * S, my + 10 * S), fill=(155, 32, 58, 255), outline=(45, 20, 20, 255), width=2 * S)
    elif mouth_mode == "wavy":
        d.arc((cx - 10 * S, my - 2 * S, cx, my + 7 * S), start=180, end=360, fill=(45, 20, 20, 255), width=3 * S)
        d.arc((cx, my - 2 * S, cx + 10 * S, my + 7 * S), start=0, end=180, fill=(45, 20, 20, 255), width=3 * S)
    else:
        # Cute Pikachu 'w' smile!
        d.arc((cx - 9 * S, my - 3 * S, cx, my + 6 * S), start=10, end=170, fill=(45, 20, 20, 255), width=2 * S)
        d.arc((cx, my - 3 * S, cx + 9 * S, my + 6 * S), start=10, end=170, fill=(45, 20, 20, 255), width=2 * S)

    # Downsample 2x -> 1x smoothly with LANCZOS and crisp transparent-key matte (#010203)
    resized = img.resize((260, 260), Image.Resampling.LANCZOS)
    matte = Image.new("RGBA", (260, 260), (1, 2, 3, 255))
    r_px = resized.load()
    m_px = matte.load()
    for py in range(260):
        for px in range(260):
            rr, gg, bb, aa = r_px[px, py]
            if aa >= 115:
                m_px[px, py] = (rr, gg, bb, 255)
    return matte


class MiniSrastiPet:
    """Floating ~200px tall interactive Floral-Cap Pikachu desktop companion."""

    TRANSPARENT_BG = "#010203"
    WIN_W = 260
    WIN_H = 260
    CHAR_HEIGHT_PX = 200  # ~2 desktop app icons tall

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

        # Physics & interaction state
        self._x = 1200.0
        self._y = 600.0
        self._vx = 0.0
        self._vy = 0.0
        self._mode = "idle"  # idle | walk | happy | drag | thrown | confused
        self._mode_until = 0.0
        self._auto_walk = True
        self._walk_dir = -1
        self._next_walk_at = 0.0

        # Drag velocity & shake tracker
        self._drag_offset_x = 0
        self._drag_offset_y = 0
        self._drag_start_screen_x = 0
        self._drag_start_screen_y = 0
        self._drag_moved = False
        self._samples: deque[tuple[float, float, float]] = deque(maxlen=6)
        self._shake_reversals = 0
        self._last_dx_sign = 0

        # AI sync
        self._ai_status = "idle"
        self._ai_mood = "sweet"
        self._bubble_text = ""
        self._bubble_until = 0.0
        self._phase = 0.0
        self._blink_timer = 90
        self._sprite_cache: dict[tuple[Any, ...], ImageTk.PhotoImage] = {}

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

    def _get_tk_sprite(self, root: Any, **kwargs: Any) -> ImageTk.PhotoImage:
        key = (
            kwargs["eye_mode"],
            kwargs["mouth_mode"],
            kwargs["walk_phase"],
            kwargs["arms_up"],
            round(kwargs["tail_tilt"], 1),
            round(kwargs["ear_tilt"], 1),
            round(kwargs["dizzy_phase"], 1),
        )
        cached = self._sprite_cache.get(key)
        if cached is not None:
            return cached
        pil_img = _render_pikachu_sprite(**kwargs)
        photo = ImageTk.PhotoImage(pil_img, master=root)
        if len(self._sprite_cache) > 120:
            self._sprite_cache.clear()
        self._sprite_cache[key] = photo
        return photo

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
                self._mode = "happy"
                self._mode_until = time.monotonic() + 1.8
                self._vy = -7.5
                self._set_bubble(random.choice(_POKE_LINES), 2.6)
                return

            vx, vy = 0.0, 0.0
            if len(self._samples) >= 2:
                t0, x0, y0 = self._samples[0]
                t1, x1, y1 = self._samples[-1]
                dt = max(0.016, t1 - t0)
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
                    self._set_bubble("पीकाआआ!! उड़ रहा हूँ!", 1.8)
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
        self._set_bubble("हाय जान! पीका-सृष्टि आ गई!", 3.2)

        def tick() -> None:
            if self._stop_event.is_set():
                root.destroy()
                return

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
                self._render_frame(root, canvas)

            root.after(34, tick)

        root.after(34, tick)
        try:
            root.mainloop()
        except Exception:
            pass
        self._running = False

    def _toggle_walk(self) -> None:
        self._auto_walk = not self._auto_walk
        if not self._auto_walk and self._mode == "walk":
            self._mode = "idle"
        self._set_bubble("टहलना ON!" if self._auto_walk else "यहीं बैठा हूँ!", 2.0)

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
        self._phase += 0.14 if self._mode in ("confused", "thrown") else 0.09
        wa_l, wa_t, wa_r, wa_b = _get_work_area()
        min_x = float(wa_l + 6)
        max_x = float(max(wa_l + 20, wa_r - self.WIN_W - 6))
        min_y = float(wa_t + 6)
        floor_y = float(max(wa_t + 20, wa_b - self.WIN_H))

        self._blink_timer -= 1
        if self._blink_timer <= 0:
            self._blink_timer = random.randint(70, 140)

        if self._mode == "drag":
            return

        if self._mode == "thrown":
            self._vy += 1.45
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

        else:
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

    def _render_frame(self, root: Any, c: Any) -> None:
        c.delete("all")
        cx = self.WIN_W // 2

        eye_mode = "open"
        mouth_mode = "smile"
        arms_up = False
        walk_phase = 0
        dizzy_phase = 0.0

        if self._mode == "confused":
            eye_mode = "dizzy"
            mouth_mode = "wavy"
            dizzy_phase = (self._phase * 2.2) % (2 * math.pi)
        elif self._mode in ("drag", "thrown"):
            eye_mode = "surprised"
            mouth_mode = "open_o"
            arms_up = True
            walk_phase = 1 if int(self._phase * 3) % 2 == 0 else 2
        elif self._mode == "happy":
            eye_mode = "happy"
            mouth_mode = "laugh"
            arms_up = True
        else:
            if self._blink_timer <= 4:
                eye_mode = "blink"
            elif self._ai_mood == "playful" and int(self._phase * 0.5) % 4 == 0:
                eye_mode = "happy"
                mouth_mode = "laugh"
                arms_up = True
            if self._mode == "walk":
                walk_phase = 1 if int(self._phase * 2) % 2 == 0 else 2

        if self._ai_status == "speaking" and self._mode not in ("confused", "drag", "thrown"):
            mouth_mode = "talk_open" if int(self._phase * 4) % 2 == 0 else "smile"

        tail_tilt = math.sin(self._phase * 1.4) * 5.0
        ear_tilt = math.sin(self._phase * 2.0) * 4.0 if self._mode in ("happy", "drag", "thrown", "walk") else math.sin(self._phase) * 1.5

        bob_y = math.sin(self._phase) * 2.5 if self._mode == "idle" else 0.0
        wobble_x = math.sin(self._phase * 4.0) * 5.0 if self._mode == "confused" else 0.0

        sprite = self._get_tk_sprite(
            root,
            eye_mode=eye_mode,
            mouth_mode=mouth_mode,
            walk_phase=walk_phase,
            arms_up=arms_up,
            tail_tilt=round(tail_tilt, 1),
            ear_tilt=round(ear_tilt, 1),
            dizzy_phase=round(dizzy_phase, 1),
        )
        c.create_image(cx + wobble_x, self.WIN_H // 2 + bob_y, image=sprite)
        c._current_sprite = sprite

        # Extra overlay animations (dizzy stars / hearts / speech bubble)
        if self._mode == "confused":
            now_t = time.monotonic()
            for i, sym in enumerate(("★", "?", "!", "★")):
                a = now_t * 4.5 + i * (math.pi / 2)
                sx = cx + wobble_x + math.cos(a) * 44
                sy = 46 + math.sin(a) * 10
                col = "#ffea00" if sym == "★" else "#00e5ff"
                c.create_text(sx, sy, text=sym, fill=col, font=("Segoe UI", 13, "bold"))
        elif self._mode == "happy":
            hy = 48 - abs(math.sin(self._phase * 2.5)) * 10
            c.create_text(cx - 32, hy, text="♥", fill="#ff7eb6", font=("Segoe UI", 13, "bold"))
            c.create_text(cx + 32, hy - 5, text="♥", fill="#00e5ff", font=("Segoe UI", 12, "bold"))

        if self._bubble_text and time.monotonic() < self._bubble_until:
            txt = self._bubble_text
            bw = min(244, max(115, len(txt) * 6 + 24))
            bx0 = max(6, cx - bw // 2)
            bx1 = min(self.WIN_W - 6, cx + bw // 2)
            by0, by1 = 4, 38
            c.create_rectangle(bx0, by0, bx1, by1, fill="#071326", outline="#00e5ff", width=1.8)
            c.create_text((bx0 + bx1) // 2, (by0 + by1) // 2, text=txt, fill="#e6f4ff", font=("Segoe UI", 8, "bold"), width=bw - 12)
