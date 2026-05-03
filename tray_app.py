import os
import sys
import threading
import tkinter as tk
from tkinter import messagebox
from typing import Optional, Callable
from datetime import datetime

try:
    from PIL import Image
    import pystray
    from pystray import MenuItem as item
except ImportError:
    Image = None
    pystray = None

try:
    from pynput import keyboard
    from pynput.keyboard import Key, KeyCode, HotKey, GlobalHotKeys
except ImportError:
    keyboard = None
    Key = None
    KeyCode = None
    HotKey = None
    GlobalHotKeys = None

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules import (
    StorageManager,
    AIClient,
    ReminderManager,
    InteractiveAssistant,
    ItemType,
    ItemStatus,
    FloatingBall
)


class SystemTrayApp:
    def __init__(self):
        self.root: Optional[tk.Tk] = None
        self.tray_icon: Optional[pystray.Icon] = None
        self.is_visible = True
        self.floating_ball: Optional[FloatingBall] = None
        self.config = self._load_config()
        self.storage = StorageManager(self.config.get("storage", {}).get("data_dir", "./data"))
        self.ai_client = AIClient(self.config, self.storage)
        self.reminder_manager = ReminderManager(self.config, self.storage)
        self.interactive_assistant = InteractiveAssistant(self.config, self.storage, self.ai_client)
        
        self.hotkey_listener = None
        self.hotkey_cooldown = False
        self.pressed_keys = set()

        self.reminder_manager.add_callback(self._on_reminder)

    def _load_config(self):
        config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
        if os.path.exists(config_path):
            import json
            with open(config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def _create_icon_image(self):
        if Image is None:
            return None

        try:
            icon_path = os.path.join(os.path.dirname(__file__), "assets", "icon.png")
            if os.path.exists(icon_path):
                return Image.open(icon_path)

            img = Image.new('RGB', (64, 64), color=(66, 133, 244))
            from PIL import ImageDraw, ImageFont
            draw = ImageDraw.Draw(img)

            try:
                font = ImageFont.truetype("arial.ttf", 40)
            except:
                font = ImageFont.load_default()

            draw.text((18, 10), "AI", fill=(255, 255, 255), font=font)
            return img
        except Exception as e:
            print(f"创建图标错误: {e}")
            return None

    def _setup_tray(self):
        if pystray is None or Image is None:
            print("警告: pystray或Pillow未安装，系统托盘功能不可用")
            return

        icon_image = self._create_icon_image()
        if icon_image is None:
            return

        menu = (
            item('显示/隐藏', self._toggle_window, default=True),
            item('今日概览', self._show_today_summary),
            item('待办任务', self._show_pending_tasks),
            item('退出', self._quit_app)
        )

        self.tray_icon = pystray.Icon(
            "AI桌面助手",
            icon_image,
            "AI桌面助手",
            menu
        )

    def _toggle_window(self):
        if self.root:
            if self.is_visible:
                print("[悬浮球] 隐藏主窗口，显示悬浮球")
                self.root.withdraw()
                self.is_visible = False
                if self.floating_ball:
                    self.floating_ball.show()
                    print("[悬浮球] 悬浮球已显示")
            else:
                print("[悬浮球] 显示主窗口，隐藏悬浮球")
                self.root.deiconify()
                self.is_visible = True
                self.root.lift()
                self.root.focus_force()
                if self.floating_ball:
                    self.floating_ball.hide()
                    print("[悬浮球] 悬浮球已隐藏")

    def _show_today_summary(self):
        summary = self.interactive_assistant._get_summary()
        if self.root:
            self.root.after(0, lambda: messagebox.showinfo("今日概览", summary))
        else:
            print(summary)

    def _show_pending_tasks(self):
        tasks = self.storage.get_pending_items(ItemType.TASK)
        if not tasks:
            message = "没有待办任务，太棒了！"
        else:
            message = "📋 待办任务列表:\n\n"
            for i, task in enumerate(tasks, 1):
                message += f"{i}. {task.get('title', '')}"
                if task.get('deadline'):
                    try:
                        from datetime import datetime
                        dt = datetime.fromisoformat(task.get('deadline', ''))
                        message += f" (截止: {dt.strftime('%m-%d %H:%M')})"
                    except:
                        pass
                message += "\n"

        if self.root:
            self.root.after(0, lambda: messagebox.showinfo("待办任务", message))

    def _on_reminder(self, reminder):
        if self.root:
            def show():
                if not self.is_visible:
                    self.root.deiconify()
                    self.is_visible = True
                self.root.lift()
                messagebox.showinfo(
                    "🔔 提醒",
                    f"{reminder.title}\n\n{reminder.message}"
                )
            self.root.after(0, show)

    def _quit_app(self):
        self.reminder_manager.stop()
        if self.floating_ball:
            self.floating_ball.destroy()
        if self.tray_icon:
            self.tray_icon.stop()
        if self.root:
            self.root.quit()
        sys.exit(0)

    def _trigger_hotkey(self):
        if self.hotkey_cooldown:
            return

        self.hotkey_cooldown = True
        print("[热键] 触发快捷键: Ctrl+Alt+Z")
        
        if self.root:
            self.root.after(0, self._toggle_window)
        
        def reset_cooldown():
            import time
            time.sleep(0.3)
            self.hotkey_cooldown = False
        
        thread = threading.Thread(target=reset_cooldown, daemon=True)
        thread.start()

    def _setup_hotkey_listener(self):
        if keyboard is None:
            print("[警告] pynput未安装，全局热键功能不可用")
            print("[提示] 请运行: pip install pynput")
            return

        try:
            self.pressed_keys = set()
            
            def on_press(key):
                try:
                    if key == Key.ctrl_l or key == Key.ctrl_r:
                        self.pressed_keys.add('ctrl')
                    elif key == Key.alt_l or key == Key.alt_r:
                        self.pressed_keys.add('alt')
                    elif hasattr(key, 'char') and key.char:
                        char = key.char.lower()
                        if char == 'z':
                            self.pressed_keys.add('z')
                except:
                    pass

                self._check_hotkey()

            def on_release(key):
                try:
                    if key == Key.ctrl_l or key == Key.ctrl_r:
                        self.pressed_keys.discard('ctrl')
                    elif key == Key.alt_l or key == Key.alt_r:
                        self.pressed_keys.discard('alt')
                    elif hasattr(key, 'char') and key.char:
                        char = key.char.lower()
                        if char == 'z':
                            self.pressed_keys.discard('z')
                except:
                    pass

            self.hotkey_listener = keyboard.Listener(
                on_press=on_press,
                on_release=on_release
            )
            self.hotkey_listener.start()
            
            print("[热键] 全局热键监听已启动")
            print("[热键] 快捷键: Ctrl + Alt + Z (显示/隐藏窗口)")
            print("[热键] 提示: 如果热键无响应，请检查是否被其他软件占用")
            
        except Exception as e:
            print(f"[错误] 启动全局热键监听失败: {e}")
            import traceback
            traceback.print_exc()

    def _check_hotkey(self):
        if self.hotkey_cooldown:
            return

        required_keys = {'ctrl', 'alt', 'z'}
        if required_keys.issubset(self.pressed_keys):
            self._trigger_hotkey()

    def _run_tray(self):
        if self.tray_icon:
            self.tray_icon.run()

    def start(self):
        self._setup_tray()
        self._setup_hotkey_listener()

        if self.tray_icon:
            tray_thread = threading.Thread(target=self._run_tray, daemon=True)
            tray_thread.start()

        self.reminder_manager.start()

        from main import AIAssistantApp

        self.root = tk.Tk()

        style = None
        try:
            from tkinter import ttk
            style = ttk.Style()
            style.theme_use("clam")
        except:
            pass

        self.floating_ball = FloatingBall(
            on_click=self._toggle_window,
            size=60,
            opacity=0.9,
            idle_opacity=0.3,
            idle_timeout=3000
        )
        self.floating_ball.create_window(self.root)
        self.floating_ball.hide()

        def on_minimize(event=None):
            print("[悬浮球] 主窗口关闭，显示悬浮球")
            self.root.withdraw()
            self.is_visible = False
            if self.floating_ball:
                self.floating_ball.show()
                print("[悬浮球] 悬浮球已显示")

        app = AIAssistantApp(self.root, on_close_callback=on_minimize)

        self.root.mainloop()


def main():
    app = SystemTrayApp()
    app.start()


if __name__ == "__main__":
    main()
