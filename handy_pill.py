"""Floating Python (tkinter) pill popup overlay for Handy offline dictation."""

from __future__ import annotations

import math
import queue
import threading
import time
from typing import Callable

_TRANSPARENT_KEY = "#010203"
_PILL_BG = "#0b111a"
_PILL_BORDER = "#26384d"


class HandyPillController:
    """Thread-safe controller for a floating pill-shaped dictation overlay."""

    def __init__(self, on_click_record: Callable[[], None] | None = None, dock_mode: bool = False) -> None:
        self._queue: queue.Queue[tuple[str, str, str, int]] = queue.Queue()
        self._on_click_record = on_click_record
        self._dock_mode = dock_mode
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._start_thread()

    def _start_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._ui_loop, daemon=True, name="handy-pill-ui")
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def show(self, message: str = "Listening...", mode: str = "rec") -> None:
        self._start_thread()
        self._queue.put(("show", message, mode, 0))

    def update(self, message: str, mode: str = "proc") -> None:
        self._queue.put(("update", message, mode, 0))

    def finish(self, message: str, mode: str = "ok", auto_hide_ms: int = 1800) -> None:
        self._queue.put(("finish", message, mode, auto_hide_ms))

    def hide(self) -> None:
        self._queue.put(("hide", "", "idle", 0))

    def _ui_loop(self) -> None:
        import tkinter as tk

        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        try:
            root.attributes("-transparentcolor", _TRANSPARENT_KEY)
        except Exception:
            pass
        root.configure(bg=_TRANSPARENT_KEY)

        w, h = 340, 56
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        pos = {"x": (sw - w) // 2, "y": sh - 116}
        root.geometry(f"{w}x{h}+{pos['x']}+{pos['y']}")

        canvas = tk.Canvas(root, width=w, height=h, bg=_TRANSPARENT_KEY, highlightthickness=0)
        canvas.pack(fill="both", expand=True)

        # Draw rounded pill shape
        r = h // 2 - 2
        pad = 2
        x0, y0, x1, y1 = pad, pad, w - pad, h - pad

        def _pill_poly(lx0: int, ly0: int, lx1: int, ly1: int, rad: int) -> list[int]:
            pts: list[int] = []
            for deg in range(90, 271, 15):
                a = math.radians(deg)
                pts.extend([lx0 + rad + rad * math.cos(a), (ly0 + ly1) / 2 - rad * math.sin(a)])
            for deg in range(-90, 91, 15):
                a = math.radians(deg)
                pts.extend([lx1 - rad + rad * math.cos(a), (ly0 + ly1) / 2 - rad * math.sin(a)])
            return pts

        bg_poly = canvas.create_polygon(_pill_poly(x0, y0, x1, y1, r), fill=_PILL_BG, outline=_PILL_BORDER, width=2, smooth=True)
        dot_id = canvas.create_oval(18, h // 2 - 7, 32, h // 2 + 7, fill="#38bdf8", outline="")

        # Animated mini waveform bars on right
        bars: list[int] = []
        bar_base_x = w - 66
        for i in range(5):
            bx = bar_base_x + i * 7
            bars.append(canvas.create_line(bx, h // 2 - 4, bx, h // 2 + 4, fill="#38bdf8", width=3, capstyle="round"))

        label_id = canvas.create_text(
            44,
            h // 2,
            anchor="w",
            text="Handy · Ready",
            fill="#e2e8f0",
            font=("Segoe UI Semibold", 10),
        )
        close_id = canvas.create_text(w - 18, h // 2, text="×", fill="#64748b", font=("Segoe UI Bold", 12))

        state = {"mode": "idle", "visible": self._dock_mode, "hide_after_id": None, "tick": 0}
        if not self._dock_mode:
            root.withdraw()

        # Drag support
        drag = {"dx": 0, "dy": 0}

        def _on_press(e) -> None:
            if e.x >= w - 32:
                if self._dock_mode:
                    root.destroy()
                else:
                    state["visible"] = False
                    root.withdraw()
                return
            if self._dock_mode and self._on_click_record and e.x <= 40:
                self._on_click_record()
                return
            drag["dx"] = e.x
            drag["dy"] = e.y

        def _on_drag(e) -> None:
            nx = root.winfo_x() + e.x - drag["dx"]
            ny = root.winfo_y() + e.y - drag["dy"]
            root.geometry(f"{w}x{h}+{nx}+{ny}")

        canvas.bind("<ButtonPress-1>", _on_press)
        canvas.bind("<B1-Motion>", _on_drag)
        canvas.tag_bind(close_id, "<Enter>", lambda _: canvas.itemconfig(close_id, fill="#f87171"))
        canvas.tag_bind(close_id, "<Leave>", lambda _: canvas.itemconfig(close_id, fill="#64748b"))

        colors = {
            "rec": ("#fb7185", "#f43f5e"),
            "proc": ("#38bdf8", "#0ea5e9"),
            "ok": ("#34d399", "#10b981"),
            "idle": ("#38bdf8", _PILL_BORDER),
        }

        def _apply(msg: str, mode: str) -> None:
            state["mode"] = mode
            fg, border = colors.get(mode, colors["idle"])
            canvas.itemconfig(dot_id, fill=fg)
            canvas.itemconfig(bg_poly, outline=border)
            for b in bars:
                canvas.itemconfig(b, fill=fg)
            short = msg if len(msg) <= 28 else msg[:26] + "..."
            canvas.itemconfig(label_id, text=short)

        def _poll() -> None:
            try:
                while True:
                    action, msg, mode, hide_ms = self._queue.get_nowait()
                    if state["hide_after_id"] is not None:
                        root.after_cancel(state["hide_after_id"])
                        state["hide_after_id"] = None
                    if action == "hide":
                        if self._dock_mode:
                            _apply("Handy · Ready", "idle")
                        else:
                            state["visible"] = False
                            root.withdraw()
                    elif action in ("show", "update", "finish"):
                        if not state["visible"]:
                            state["visible"] = True
                            root.deiconify()
                            root.lift()
                        _apply(msg, mode)
                        if action == "finish" and hide_ms > 0:
                            def _auto_hide() -> None:
                                if self._dock_mode:
                                    _apply("Handy · Ready", "idle")
                                else:
                                    state["visible"] = False
                                    root.withdraw()
                            state["hide_after_id"] = root.after(hide_ms, _auto_hide)
            except queue.Empty:
                pass

            # Animate waveform bars
            state["tick"] += 1
            if state["visible"]:
                t = state["tick"] * 0.45
                for i, b in enumerate(bars):
                    bx = bar_base_x + i * 7
                    if state["mode"] == "rec":
                        amp = 4 + int(8 * abs(math.sin(t + i * 0.8)))
                    elif state["mode"] == "proc":
                        amp = 3 + int(5 * abs(math.cos(t * 0.7 + i * 0.6)))
                    else:
                        amp = 3
                    canvas.coords(b, bx, h // 2 - amp, bx, h // 2 + amp)

            root.after(60, _poll)

        self._ready.set()
        root.after(60, _poll)
        root.mainloop()


_shared_pill: HandyPillController | None = None


def get_handy_pill() -> HandyPillController:
    """Return the shared floating Handy pill overlay controller."""
    global _shared_pill
    if _shared_pill is None:
        _shared_pill = HandyPillController()
    return _shared_pill


def main() -> None:
    """Run Handy as a standalone floating desktop pill widget."""
    from handy_web import run_handy_dictation

    pill: HandyPillController | None = None

    def _trigger() -> None:
        assert pill is not None
        pill.show("Handy · Listening...", mode="rec")
        try:
            text = run_handy_dictation(duration=5.0, polish=False, auto_paste=True)
            if text:
                pill.finish(f"Pasted: {text}", mode="ok", auto_hide_ms=2200)
            else:
                pill.finish("No speech detected", mode="idle", auto_hide_ms=1400)
        except Exception as exc:
            pill.finish(f"Err: {exc}", mode="rec", auto_hide_ms=2200)

    pill = HandyPillController(
        on_click_record=lambda: threading.Thread(target=_trigger, daemon=True).start(),
        dock_mode=True,
    )
    print("Handy Floating Pill active (click the orb on the pill to dictate).")
    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
