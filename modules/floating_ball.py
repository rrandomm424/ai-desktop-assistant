import tkinter as tk
from typing import Optional, Callable
import time


class FloatingBall:
    def __init__(
        self,
        on_click: Optional[Callable] = None,
        size: int = 60,
        opacity: float = 0.9,
        idle_opacity: float = 0.3,
        idle_timeout: int = 3000
    ):
        self.on_click = on_click
        self.size = size
        self.opacity = opacity
        self.idle_opacity = idle_opacity
        self.idle_timeout = idle_timeout
        
        self.window: Optional[tk.Toplevel] = None
        self._drag_data = {"x": 0, "y": 0, "dragging": False}
        self._last_interaction = time.time()
        self._opacity_check_id = None
        self._is_visible = False

    def create_window(self, root: tk.Tk):
        if self.window is not None:
            return
        
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", self.opacity)
        
        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        
        x = screen_width - self.size - 20
        y = screen_height // 2 - self.size // 2
        
        self.window.geometry(f"{self.size}x{self.size}+{x}+{y}")
        
        self._create_ball_ui()
        
        self.window.bind("<Button-1>", self._on_click)
        self.window.bind("<B1-Motion>", self._on_drag)
        self.window.bind("<ButtonRelease-1>", self._on_release)
        self.window.bind("<Enter>", self._on_enter)
        self.window.bind("<Leave>", self._on_leave)
        
        self._start_opacity_check()
        self._is_visible = True

    def _create_ball_ui(self):
        self.canvas = tk.Canvas(
            self.window,
            width=self.size,
            height=self.size,
            bg="#4285f4",
            highlightthickness=0,
            cursor="hand2"
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        
        center = self.size // 2
        radius = self.size // 2 - 2
        
        self.canvas.create_oval(
            2, 2, self.size - 2, self.size - 2,
            fill="#4285f4",
            outline="#3367d6",
            width=2
        )
        
        self.canvas.create_text(
            center, center,
            text="AI",
            fill="white",
            font=("Arial", 16, "bold")
        )

    def _on_click(self, event):
        self._last_interaction = time.time()
        self._set_opacity(self.opacity)
        
        if self.on_click:
            self.on_click()

    def _on_drag(self, event):
        self._drag_data["dragging"] = True
        self._last_interaction = time.time()
        self._set_opacity(self.opacity)
        
        x = self.window.winfo_x() + event.x - self._drag_data["x"]
        y = self.window.winfo_y() + event.y - self._drag_data["y"]
        
        self.window.geometry(f"+{x}+{y}")

    def _on_release(self, event):
        self._drag_data["dragging"] = False
        self._snap_to_edge()

    def _on_enter(self, event):
        self._drag_data["x"] = event.x
        self._drag_data["y"] = event.y
        self._last_interaction = time.time()
        self._set_opacity(self.opacity)

    def _on_leave(self, event):
        self._last_interaction = time.time()

    def _snap_to_edge(self):
        if not self.window:
            return
        
        x = self.window.winfo_x()
        y = self.window.winfo_y()
        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        
        center_x = x + self.size // 2
        screen_center = screen_width // 2
        
        if center_x < screen_center:
            new_x = 0
        else:
            new_x = screen_width - self.size
        
        if y < 0:
            y = 0
        elif y > screen_height - self.size:
            y = screen_height - self.size
        
        self.window.geometry(f"+{new_x}+{y}")

    def _set_opacity(self, opacity: float):
        if self.window:
            try:
                self.window.attributes("-alpha", opacity)
            except tk.TclError:
                pass

    def _start_opacity_check(self):
        self._check_opacity()

    def _check_opacity(self):
        if not self.window or not self._is_visible:
            return
        
        elapsed = (time.time() - self._last_interaction) * 1000
        
        if elapsed > self.idle_timeout:
            self._set_opacity(self.idle_opacity)
        else:
            self._set_opacity(self.opacity)
        
        self._opacity_check_id = self.window.after(500, self._check_opacity)

    def show(self):
        if self.window:
            self.window.deiconify()
            self._is_visible = True
            self._last_interaction = time.time()
            self._set_opacity(self.opacity)

    def hide(self):
        if self.window:
            self.window.withdraw()
            self._is_visible = False

    def destroy(self):
        if self._opacity_check_id and self.window:
            try:
                self.window.after_cancel(self._opacity_check_id)
            except tk.TclError:
                pass
        
        if self.window:
            try:
                self.window.destroy()
            except tk.TclError:
                pass
            self.window = None
        
        self._is_visible = False

    def is_visible(self) -> bool:
        return self._is_visible
