import json
import os
import sys
import threading
import time
import shutil
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, filedialog
from datetime import datetime
from typing import Dict, Any, Optional, Callable, List

try:
    import customtkinter as ctk
except ImportError:
    ctk = None

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules import (
    StorageManager,
    AIClient,
    ReminderManager,
    InteractiveAssistant,
    SkillManager,
    SkillResult,
    ItemType,
    ItemStatus,
    ScheduleItem,
    InspirationItem,
    VideoItem,
    TaskItem
)


class AIAssistantApp:
    def __init__(self, root: tk.Tk, on_close_callback: Optional[Callable] = None):
        self.root = root
        self.root.title("AI桌面助手")
        self.root.geometry("900x700")
        self.root.minsize(800, 600)

        self.config = self._load_config()
        self.storage = StorageManager(self.config.get("storage", {}).get("data_dir", "./data"))
        self.ai_client = AIClient(self.config, self.storage)
        self.reminder_manager = ReminderManager(self.config, self.storage)
        self.interactive_assistant = InteractiveAssistant(self.config, self.storage, self.ai_client)
        self.skill_manager = SkillManager(self.storage)
        
        self.is_thinking = False
        self.thinking_animation_id = None
        self.thinking_dot_count = 0
        self.thinking_message_pos = None
        self.selected_skill_id: Optional[str] = None
        self.pending_image_paths: List[str] = []
        
        self._active_conversation: Optional[Dict[str, Any]] = None
        self._conversation_skill_id: Optional[str] = None
        self._conversation_partial_data: Optional[Dict[str, Any]] = None
        
        self._on_close_callback = on_close_callback
        self._floating_ball = None

        self.reminder_manager.add_callback(self._on_reminder)
        self.reminder_manager.start()

        self._setup_ui()
        self._start_initiative_check()

        if self._on_close_callback:
            self.root.protocol("WM_DELETE_WINDOW", self._on_close_callback)
        else:
            self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _load_config(self) -> Dict[str, Any]:
        config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
        if os.path.exists(config_path):
            with open(config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def _setup_ui(self):
        if ctk:
            ctk.set_appearance_mode("system")
            ctk.set_default_color_theme("blue")

        self.main_frame = ttk.Frame(self.root, padding="10")
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        self.notebook = ttk.Notebook(self.main_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self._create_chat_tab()
        self._create_schedule_tab()
        self._create_tasks_tab()
        self._create_inspirations_tab()
        self._create_videos_tab()
        self._create_skills_tab()
        self._create_settings_tab()

        self.status_bar = ttk.Label(
            self.root,
            text="AI助手已就绪 | 数据已保存到本地",
            relief=tk.SUNKEN,
            anchor=tk.W
        )
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    def _create_chat_tab(self):
        chat_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(chat_frame, text="💬 对话助手")

        chat_frame.columnconfigure(0, weight=1)
        chat_frame.rowconfigure(1, weight=1)

        skills_toolbar = ttk.LabelFrame(chat_frame, text="常用技能", padding="5")
        skills_toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))

        self.skill_buttons_frame = ttk.Frame(skills_toolbar)
        self.skill_buttons_frame.pack(fill=tk.X, padx=5, pady=5)

        self._refresh_skill_buttons()

        self.chat_history = scrolledtext.ScrolledText(
            chat_frame,
            wrap=tk.WORD,
            font=("微软雅黑", 10),
            state=tk.DISABLED
        )
        self.chat_history.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(0, 10))

        self.chat_history.tag_configure("user", foreground="#1e88e5", font=("微软雅黑", 10, "bold"))
        self.chat_history.tag_configure("assistant", foreground="#43a047", font=("微软雅黑", 10, "bold"))
        self.chat_history.tag_configure("system", foreground="#f57c00", font=("微软雅黑", 10, "italic"))
        self.chat_history.tag_configure("timestamp", foreground="#9e9e9e", font=("微软雅黑", 8))
        self.chat_history.tag_configure("skill_tag", background="#e3f2fd", foreground="#1565c0", font=("微软雅黑", 8))

        input_frame = ttk.Frame(chat_frame)
        input_frame.grid(row=2, column=0, sticky="nsew", padx=(0, 5))
        input_frame.columnconfigure(0, weight=1)
        input_frame.rowconfigure(0, weight=1)

        self.selected_skill_label = ttk.Label(
            input_frame,
            text="",
            font=("微软雅黑", 8),
            foreground="#1565c0"
        )
        self.selected_skill_label.grid(row=0, column=0, sticky=tk.W, pady=(0, 2))

        self.chat_input = scrolledtext.ScrolledText(
            input_frame,
            font=("微软雅黑", 11),
            wrap=tk.WORD,
            height=3
        )
        self.chat_input.grid(row=1, column=0, sticky="nsew")
        self.chat_input.bind("<Return>", self._on_input_return)
        self.chat_input.bind("<Shift-Return>", self._on_input_shift_return)

        self.image_preview_frame = ttk.Frame(input_frame)
        self.image_preview_frame.grid(row=2, column=0, sticky=tk.W, pady=(2, 0))
        
        self.attach_image_button = ttk.Button(
            self.image_preview_frame,
            text="📷 添加图片",
            command=self._attach_image,
            width=10
        )
        self.attach_image_button.pack(side=tk.LEFT, padx=(0, 10))
        
        self.selected_images_label = ttk.Label(
            self.image_preview_frame,
            text="",
            font=("微软雅黑", 8),
            foreground="green"
        )
        self.selected_images_label.pack(side=tk.LEFT)
        
        self.clear_images_button = ttk.Button(
            self.image_preview_frame,
            text="✕ 清除",
            command=self._clear_pending_images,
            width=6
        )
        self.clear_images_button.pack(side=tk.LEFT, padx=(10, 0))
        self.clear_images_button.pack_forget()

        input_hint = ttk.Label(
            input_frame,
            text="提示: Enter发送, Shift+Enter换行 | 可点击上方技能按钮快速选择",
            font=("微软雅黑", 8),
            foreground="gray"
        )
        input_hint.grid(row=3, column=0, sticky=tk.W, pady=(2, 0))

        send_button = ttk.Button(
            chat_frame,
            text="发送",
            command=self._send_message,
            width=10
        )
        send_button.grid(row=2, column=1, sticky=tk.N)

        self._append_message("系统", "你好！我是你的AI桌面助手。\n你可以告诉我你的日程安排、想法灵感、想看的视频或者待办任务，我会帮你记录并在合适的时候提醒你。\n\n试试说：\n- \"明天下午3点有个会议\"\n- \"我有一个想法...\"\n- \"这个视频稍后看\"\n- \"帮我添加一个任务...\"\n\n也可以点击上方的技能按钮来使用特定功能！", "system")

    def _refresh_skill_buttons(self):
        for widget in self.skill_buttons_frame.winfo_children():
            widget.destroy()

        skills = self.skill_manager.get_most_used_skills(5)
        if not skills:
            skills = self.skill_manager.get_all_skills()
            skills = [s for s in skills if s.get("is_enabled", False)]

        if not skills:
            no_skill_label = ttk.Label(
                self.skill_buttons_frame,
                text="暂无可用技能",
                font=("微软雅黑", 9),
                foreground="gray"
            )
            no_skill_label.pack(side=tk.LEFT, padx=10)
            return

        ttk.Button(
            self.skill_buttons_frame,
            text="🔄 自动检测",
            command=lambda: self._select_skill(None),
            width=12
        ).pack(side=tk.LEFT, padx=3)

        for skill in skills:
            skill_id = skill.get("skill_id", "")
            skill_name = skill.get("name", "未知技能")
            usage_count = skill.get("usage_count", 0)
            
            btn_text = f"{skill_name}"
            if usage_count > 0:
                btn_text += f" ({usage_count})"

            def make_skill_callback(sid=skill_id, sname=skill_name):
                return lambda: self._select_skill(sid, sname)

            btn = ttk.Button(
                self.skill_buttons_frame,
                text=btn_text,
                command=make_skill_callback(),
                width=12
            )
            btn.pack(side=tk.LEFT, padx=3)

    def _select_skill(self, skill_id: Optional[str], skill_name: str = ""):
        if skill_id is None:
            self.selected_skill_id = None
            self.selected_skill_label.config(text="")
            self.status_bar.config(text="已切换到自动检测模式")
        else:
            self.selected_skill_id = skill_id
            self.selected_skill_label.config(text=f"当前技能: {skill_name} (点击其他技能或自动检测切换)")
            self.status_bar.config(text=f"已选择技能: {skill_name}")

    def _start_thinking_animation(self):
        self.is_thinking = True
        self.thinking_dot_count = 0
        self._append_thinking_message()
        self._update_thinking_animation()

    def _append_thinking_message(self):
        self.chat_history.configure(state=tk.NORMAL)
        
        timestamp = datetime.now().strftime("%H:%M")
        self.thinking_message_pos = self.chat_history.index(tk.END)
        self.chat_history.insert(tk.END, f"[{timestamp}] ", "timestamp")
        self.chat_history.insert(tk.END, "助手: ", "assistant")
        self.chat_history.insert(tk.END, "正在思考.\n\n")
        
        self.chat_history.see(tk.END)
        self.chat_history.configure(state=tk.DISABLED)

    def _update_thinking_animation(self):
        if not self.is_thinking:
            return
        
        self.thinking_dot_count = (self.thinking_dot_count + 1) % 4
        dots = "." * self.thinking_dot_count
        spaces = " " * (3 - self.thinking_dot_count)
        
        self.chat_history.configure(state=tk.NORMAL)
        current_pos = self.chat_history.index(tk.END)
        
        lines = self.chat_history.get("1.0", tk.END).split('\n')
        for i, line in enumerate(reversed(lines)):
            if "正在思考" in line:
                line_idx = len(lines) - i
                start_idx = f"{line_idx}.0"
                end_idx = f"{line_idx}.end"
                
                line_content = self.chat_history.get(start_idx, end_idx)
                if "正在思考" in line_content:
                    new_content = line_content.replace("正在思考" + "." * (line_content.count(".") - line_content.count("正在思考")), 
                                                       "正在思考" + dots)
                    self.chat_history.delete(start_idx, end_idx)
                    self.chat_history.insert(start_idx, f"正在思考{dots}")
                break
        
        self.chat_history.see(tk.END)
        self.chat_history.configure(state=tk.DISABLED)
        
        self.thinking_animation_id = self.root.after(300, self._update_thinking_animation)

    def _stop_thinking_animation(self):
        self.is_thinking = False
        if self.thinking_animation_id:
            self.root.after_cancel(self.thinking_animation_id)
            self.thinking_animation_id = None
        
        if self.thinking_message_pos:
            self.chat_history.configure(state=tk.NORMAL)
            lines = self.chat_history.get("1.0", tk.END).split('\n')
            for i, line in enumerate(reversed(lines)):
                if "正在思考" in line:
                    line_idx = len(lines) - i
                    start_idx = f"{line_idx-1}.0"
                    end_idx = f"{line_idx+1}.end"
                    try:
                        self.chat_history.delete(start_idx, end_idx)
                    except:
                        pass
                    break
            self.chat_history.configure(state=tk.DISABLED)
            self.thinking_message_pos = None

    def _send_message(self):
        message = self.chat_input.get("1.0", tk.END).strip()
        if not message and not self.pending_image_paths:
            return

        self.chat_input.delete("1.0", tk.END)
        
        user_message = message
        if self.pending_image_paths:
            image_count = len(self.pending_image_paths)
            user_message = message + f" [附带{image_count}张图片]"
        
        self._append_message("你", user_message, "user")

        skill_result = self._try_execute_skill(message)
        if skill_result is not None:
            self._refresh_skill_buttons()
            return

        if self.ai_client.is_available():
            self.status_bar.config(text="正在处理中...")
            self._start_thinking_animation()

            def process_and_respond():
                try:
                    response = self.interactive_assistant.process_message(message)
                    def update_ui():
                        self._stop_thinking_animation()
                        self._append_message("助手", response, "assistant")
                        self.status_bar.config(text="AI助手已就绪 | 数据已保存到本地")
                    self.root.after(0, update_ui)
                except Exception as e:
                    error_msg = f"处理出错: {str(e)}"
                    print(error_msg)
                    def update_ui_error():
                        self._stop_thinking_animation()
                        self._append_message("系统", f"❌ 处理出错: {str(e)}\n\n请检查：\n1. API Key是否正确\n2. 网络连接是否正常\n3. API服务是否可用", "system")
                        self.status_bar.config(text="处理出错，请检查设置")
                    self.root.after(0, update_ui_error)

            thread = threading.Thread(target=process_and_respond, daemon=True)
            thread.start()
        else:
            try:
                self.status_bar.config(text="正在处理中...")
                self._start_thinking_animation()
                import time
                time.sleep(0.5)
                response = self.interactive_assistant.process_message(message)
                self._stop_thinking_animation()
                self._append_message("助手", response, "assistant")
                self.status_bar.config(text="基础模式已就绪 | 数据已保存到本地")
            except Exception as e:
                error_msg = f"处理出错: {str(e)}"
                print(error_msg)
                self._stop_thinking_animation()
                self._append_message("系统", f"❌ 处理出错: {str(e)}", "system")
                self.status_bar.config(text="处理出错")

    def _try_execute_skill(self, message: str) -> Optional[SkillResult]:
        saved_image_paths = []
        if self.pending_image_paths:
            saved_image_paths = self._save_images_to_data_dir(self.pending_image_paths)
        
        skill_context = {
            "storage": self.storage,
            "ai_client": self.ai_client,
            "config": self.config,
            "image_paths": saved_image_paths
        }

        def get_item_type_for_skill(skill_id: str) -> Optional[ItemType]:
            type_map = {
                "schedule": ItemType.SCHEDULE,
                "inspiration": ItemType.INSPIRATION,
                "video_link": ItemType.VIDEO,
                "video_info": ItemType.VIDEO
            }
            return type_map.get(skill_id)

        def refresh_by_skill(skill_id: str):
            item_type = get_item_type_for_skill(skill_id)
            if item_type:
                if item_type == ItemType.SCHEDULE:
                    self._refresh_schedules()
                else:
                    self._refresh_items(item_type)

        def clear_images():
            if self.pending_image_paths:
                self._clear_pending_images()

        def is_cancel_command(msg: str) -> bool:
            cancel_keywords = ["取消", "结束", "停止", "不弄了", "算了", "不用了", "取消吧", "结束吧"]
            msg_lower = msg.lower().strip()
            for kw in cancel_keywords:
                if kw in msg_lower:
                    return True
            return False

        def clear_conversation():
            self._active_conversation = None
            self._conversation_skill_id = None
            self._conversation_partial_data = None
            if self.selected_skill_id:
                self._select_skill(None)
            self.status_bar.config(text="已取消当前对话")

        if self._conversation_skill_id:
            if is_cancel_command(message):
                clear_conversation()
                self._append_message("系统", "已取消当前对话。", "system")
                return SkillResult(True, "已取消对话")

            skill_context["is_continuation"] = True
            skill_context["partial_data"] = self._conversation_partial_data or {}
            
            current_skill_id = self._conversation_skill_id
            current_skill = self.skill_manager.get_skill(current_skill_id)
            skill_name = current_skill.name if current_skill else "当前技能"
            
            self.status_bar.config(text=f"继续{skill_name}对话...")
            self._start_thinking_animation()

            def execute_continued_skill():
                try:
                    result = self.skill_manager.execute_skill(
                        current_skill_id, 
                        message, 
                        skill_context
                    )
                    def update_ui():
                        self._stop_thinking_animation()
                        clear_images()
                        
                        if result.success:
                            self._append_message("助手", result.message, "assistant")
                            self.status_bar.config(text="技能执行成功 | 数据已保存到本地")
                            refresh_by_skill(current_skill_id)
                            clear_conversation()
                        else:
                            needs_more = result.data.get("needs_more_info", False)
                            missing = result.data.get("missing_fields", [])
                            partial = result.data.get("partial_info", {})
                            
                            if needs_more:
                                self._conversation_partial_data = {
                                    **(self._conversation_partial_data or {}),
                                    **partial,
                                    "last_response": message
                                }
                                self._append_message("助手", result.message, "assistant")
                                self.status_bar.config(text=f"继续{skill_name}对话... (输入'取消'或'结束'来取消)")
                            else:
                                self._append_message("系统", f"⚠️ 技能执行失败: {result.message}", "system")
                                self.status_bar.config(text="技能执行失败")
                                clear_conversation()
                    self.root.after(0, update_ui)
                    return result
                except Exception as e:
                    def update_ui_error():
                        self._stop_thinking_animation()
                        self._append_message("系统", f"❌ 技能执行出错: {str(e)}", "system")
                        self.status_bar.config(text="技能执行出错")
                        clear_conversation()
                    self.root.after(0, update_ui_error)
                    return SkillResult(False, str(e))

            thread = threading.Thread(target=execute_continued_skill, daemon=True)
            thread.start()
            return SkillResult(True, "对话继续中...")

        if self.selected_skill_id:
            self.status_bar.config(text=f"正在执行技能...")
            self._start_thinking_animation()

            def execute_selected_skill():
                try:
                    result = self.skill_manager.execute_skill(
                        self.selected_skill_id, 
                        message, 
                        skill_context
                    )
                    def update_ui():
                        self._stop_thinking_animation()
                        clear_images()
                        
                        if result.success:
                            self._append_message("助手", result.message, "assistant")
                            self.status_bar.config(text="技能执行成功 | 数据已保存到本地")
                            refresh_by_skill(self.selected_skill_id)
                        else:
                            needs_more = result.data.get("needs_more_info", False)
                            missing = result.data.get("missing_fields", [])
                            partial = result.data.get("partial_info", {})
                            
                            if needs_more:
                                self._conversation_skill_id = self.selected_skill_id
                                self._conversation_partial_data = partial
                                self._active_conversation = {
                                    "skill_id": self.selected_skill_id,
                                    "start_time": datetime.now().isoformat()
                                }
                                self._append_message("助手", result.message, "assistant")
                                self.status_bar.config(text=f"继续对话中... (输入'取消'或'结束'来取消)")
                            else:
                                self._append_message("系统", f"⚠️ 技能执行失败: {result.message}", "system")
                                self.status_bar.config(text="技能执行失败")
                    self.root.after(0, update_ui)
                    return result
                except Exception as e:
                    def update_ui_error():
                        self._stop_thinking_animation()
                        self._append_message("系统", f"❌ 技能执行出错: {str(e)}", "system")
                        self.status_bar.config(text="技能执行出错")
                    self.root.after(0, update_ui_error)
                    return SkillResult(False, str(e))

            thread = threading.Thread(target=execute_selected_skill, daemon=True)
            thread.start()
            return SkillResult(True, "技能执行中...")

        matching_skill = self.skill_manager.find_matching_skill(message)
        if matching_skill:
            self.status_bar.config(text=f"检测到匹配技能: {matching_skill.name}...")
            self._start_thinking_animation()

            def execute_matching_skill():
                try:
                    result = self.skill_manager.execute_skill(
                        matching_skill.skill_id, 
                        message, 
                        skill_context
                    )
                    def update_ui():
                        self._stop_thinking_animation()
                        clear_images()
                        
                        if result.success:
                            self._append_message("助手", f"[自动使用技能: {matching_skill.name}]\n\n{result.message}", "assistant")
                            self.status_bar.config(text="技能执行成功 | 数据已保存到本地")
                            refresh_by_skill(matching_skill.skill_id)
                            self._refresh_skill_buttons()
                        else:
                            needs_more = result.data.get("needs_more_info", False)
                            partial = result.data.get("partial_info", {})
                            
                            if needs_more:
                                self._conversation_skill_id = matching_skill.skill_id
                                self._conversation_partial_data = partial
                                self._active_conversation = {
                                    "skill_id": matching_skill.skill_id,
                                    "start_time": datetime.now().isoformat()
                                }
                                self._append_message("助手", f"[自动使用技能: {matching_skill.name}]\n\n{result.message}", "assistant")
                                self.status_bar.config(text=f"继续对话中... (输入'取消'或'结束'来取消)")
                            else:
                                self._append_message("系统", f"⚠️ 技能执行失败: {result.message}", "system")
                                self.status_bar.config(text="技能执行失败")
                    self.root.after(0, update_ui)
                except Exception as e:
                    def update_ui_error():
                        self._stop_thinking_animation()
                        self._append_message("系统", f"❌ 技能执行出错: {str(e)}", "system")
                        self.status_bar.config(text="技能执行出错")
                    self.root.after(0, update_ui_error)

            thread = threading.Thread(target=execute_matching_skill, daemon=True)
            thread.start()
            return SkillResult(True, "技能执行中...")

        return None

    def _on_input_return(self, event):
        if event.state & 0x0001:
            return
        self._send_message()
        return "break"

    def _on_input_shift_return(self, event):
        self.chat_input.insert(tk.INSERT, "\n")
        return "break"

    def _append_message(self, sender: str, message: str, tag: str):
        self.chat_history.configure(state=tk.NORMAL)

        timestamp = datetime.now().strftime("%H:%M")
        self.chat_history.insert(tk.END, f"[{timestamp}] ", "timestamp")
        self.chat_history.insert(tk.END, f"{sender}: ", tag)
        self.chat_history.insert(tk.END, f"{message}\n\n")

        self.chat_history.see(tk.END)
        self.chat_history.configure(state=tk.DISABLED)

    def _attach_image(self):
        filetypes = [
            ("图片文件", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"),
            ("所有文件", "*.*")
        ]
        
        filenames = filedialog.askopenfilenames(
            title="选择图片",
            filetypes=filetypes
        )
        
        if filenames:
            for filename in filenames:
                if filename not in self.pending_image_paths:
                    self.pending_image_paths.append(filename)
            
            self._update_image_preview()
            self.status_bar.config(text=f"已选择 {len(self.pending_image_paths)} 张图片")

    def _update_image_preview(self):
        if self.pending_image_paths:
            image_names = [os.path.basename(p) for p in self.pending_image_paths]
            preview_text = f"已选图片: {', '.join(image_names[:3])}"
            if len(image_names) > 3:
                preview_text += f" 等共{len(image_names)}张"
            self.selected_images_label.config(text=preview_text)
            self.clear_images_button.pack(side=tk.LEFT, padx=(10, 0))
        else:
            self.selected_images_label.config(text="")
            self.clear_images_button.pack_forget()

    def _clear_pending_images(self):
        self.pending_image_paths = []
        self._update_image_preview()
        self.status_bar.config(text="已清除选择的图片")

    def _save_images_to_data_dir(self, image_paths: List[str]) -> List[str]:
        data_dir = self.config.get("storage", {}).get("data_dir", "./data")
        images_dir = os.path.join(data_dir, "inspiration_images")
        
        if not os.path.exists(images_dir):
            os.makedirs(images_dir)
        
        saved_paths = []
        for src_path in image_paths:
            if not os.path.exists(src_path):
                continue
            
            filename = os.path.basename(src_path)
            name, ext = os.path.splitext(filename)
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            new_filename = f"{name}_{timestamp}{ext}"
            dest_path = os.path.join(images_dir, new_filename)
            
            try:
                shutil.copy2(src_path, dest_path)
                saved_paths.append(dest_path)
                print(f"[Image] Saved image to: {dest_path}")
            except Exception as e:
                print(f"[Image] Error saving image: {e}")
        
        return saved_paths

    def _create_schedule_tab(self):
        schedule_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(schedule_frame, text="📅 日程安排")

        schedule_frame.columnconfigure(0, weight=1)
        schedule_frame.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(schedule_frame)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ttk.Button(toolbar, text="➕ 添加日程", command=self._add_schedule_dialog).pack(side=tk.LEFT, padx=5)
        ttk.Button(toolbar, text="🔄 刷新", command=self._refresh_schedules).pack(side=tk.LEFT, padx=5)

        columns = ("time", "title", "description", "status")
        self.schedule_tree = ttk.Treeview(schedule_frame, columns=columns, show="headings", height=15)

        self.schedule_tree.heading("time", text="时间")
        self.schedule_tree.heading("title", text="标题")
        self.schedule_tree.heading("description", text="描述")
        self.schedule_tree.heading("status", text="状态")

        self.schedule_tree.column("time", width=150)
        self.schedule_tree.column("title", width=200)
        self.schedule_tree.column("description", width=350)
        self.schedule_tree.column("status", width=100)

        self.schedule_tree.grid(row=1, column=0, sticky="nsew")

        scrollbar = ttk.Scrollbar(schedule_frame, orient=tk.VERTICAL, command=self.schedule_tree.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.schedule_tree.configure(yscrollcommand=scrollbar.set)

        self.schedule_tree.bind("<Double-1>", self._on_schedule_double_click)
        self._refresh_schedules()

    def _refresh_schedules(self):
        for item in self.schedule_tree.get_children():
            self.schedule_tree.delete(item)

        schedules = self.storage.get_all_items(ItemType.SCHEDULE)
        schedules.sort(key=lambda x: x.get("scheduled_time", ""), reverse=True)

        for s in schedules:
            time_str = s.get("scheduled_time", "")
            if time_str:
                try:
                    dt = datetime.fromisoformat(time_str)
                    time_str = dt.strftime("%Y-%m-%d %H:%M")
                except:
                    pass

            status_display = {
                "pending": "⏳ 待处理",
                "completed": "✅ 已完成",
                "cancelled": "❌ 已取消"
            }.get(s.get("status", "pending"), s.get("status"))

            self.schedule_tree.insert("", tk.END, iid=s["id"], values=(
                time_str,
                s.get("title", ""),
                s.get("description", "")[:50],
                status_display
            ))

    def _add_schedule_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("添加日程")
        dialog.geometry("500x400")
        dialog.transient(self.root)
        dialog.grab_set()

        ttk.Label(dialog, text="标题:", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(20, 5))
        title_entry = ttk.Entry(dialog, font=("微软雅黑", 10), width=50)
        title_entry.pack(padx=20, pady=(0, 10))

        ttk.Label(dialog, text="描述:", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(10, 5))
        desc_text = scrolledtext.ScrolledText(dialog, font=("微软雅黑", 10), width=50, height=5)
        desc_text.pack(padx=20, pady=(0, 10))

        ttk.Label(dialog, text="时间 (格式: 2024-01-15 14:30):", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(10, 5))
        time_entry = ttk.Entry(dialog, font=("微软雅黑", 10), width=50)
        time_entry.insert(0, datetime.now().strftime("%Y-%m-%d %H:%M"))
        time_entry.pack(padx=20, pady=(0, 10))

        ttk.Label(dialog, text="标签 (用逗号分隔):", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(10, 5))
        tags_entry = ttk.Entry(dialog, font=("微软雅黑", 10), width=50)
        tags_entry.pack(padx=20, pady=(0, 20))

        def save():
            title = title_entry.get().strip()
            if not title:
                messagebox.showwarning("警告", "请输入标题")
                return

            time_str = time_entry.get().strip()
            scheduled_time = None
            if time_str:
                try:
                    dt = datetime.strptime(time_str, "%Y-%m-%d %H:%M")
                    scheduled_time = dt.isoformat()
                except ValueError:
                    try:
                        dt = datetime.strptime(time_str, "%Y-%m-%d")
                        scheduled_time = dt.isoformat()
                    except ValueError:
                        messagebox.showwarning("警告", "时间格式不正确，请使用 2024-01-15 14:30 格式")
                        return

            tags = [t.strip() for t in tags_entry.get().split(",") if t.strip()]

            item = ScheduleItem(
                id="",
                type=ItemType.SCHEDULE.value,
                title=title,
                description=desc_text.get("1.0", tk.END).strip(),
                created_at="",
                updated_at="",
                status=ItemStatus.PENDING.value,
                tags=tags,
                priority=3,
                scheduled_time=scheduled_time,
                reminder_time=scheduled_time,
                is_recurring=False,
                reminder_sent=False
            )

            self.storage.save_item(item, ItemType.SCHEDULE)
            self._refresh_schedules()
            dialog.destroy()
            self.status_bar.config(text=f"日程已添加: {title}")

        ttk.Button(dialog, text="保存", command=save).pack(pady=10)

    def _on_schedule_double_click(self, event):
        selected = self.schedule_tree.selection()
        if not selected:
            return

        item_id = selected[0]
        self._show_item_actions_dialog(item_id, ItemType.SCHEDULE)

    def _create_tasks_tab(self):
        tasks_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(tasks_frame, text="📋 待办任务")

        tasks_frame.columnconfigure(0, weight=1)
        tasks_frame.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(tasks_frame)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ttk.Button(toolbar, text="➕ 添加任务", command=lambda: self._add_item_dialog(ItemType.TASK)).pack(side=tk.LEFT, padx=5)
        ttk.Button(toolbar, text="🔄 刷新", command=lambda: self._refresh_items(ItemType.TASK)).pack(side=tk.LEFT, padx=5)

        columns = ("title", "description", "deadline", "status", "progress")
        self.tasks_tree = ttk.Treeview(tasks_frame, columns=columns, show="headings", height=15)

        self.tasks_tree.heading("title", text="标题")
        self.tasks_tree.heading("description", text="描述")
        self.tasks_tree.heading("deadline", text="截止时间")
        self.tasks_tree.heading("status", text="状态")
        self.tasks_tree.heading("progress", text="进度")

        self.tasks_tree.column("title", width=200)
        self.tasks_tree.column("description", width=300)
        self.tasks_tree.column("deadline", width=150)
        self.tasks_tree.column("status", width=100)
        self.tasks_tree.column("progress", width=80)

        self.tasks_tree.grid(row=1, column=0, sticky="nsew")
        self.tasks_tree.bind("<Double-1>", lambda e: self._on_item_double_click(e, ItemType.TASK))

        self._refresh_items(ItemType.TASK)

    def _create_inspirations_tab(self):
        insp_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(insp_frame, text="💡 灵感记录")

        insp_frame.columnconfigure(0, weight=1)
        insp_frame.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(insp_frame)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ttk.Button(toolbar, text="➕ 添加灵感", command=lambda: self._add_item_dialog(ItemType.INSPIRATION)).pack(side=tk.LEFT, padx=5)
        ttk.Button(toolbar, text="🔄 刷新", command=lambda: self._refresh_items(ItemType.INSPIRATION)).pack(side=tk.LEFT, padx=5)

        columns = ("title", "description", "category", "created_at")
        self.inspirations_tree = ttk.Treeview(insp_frame, columns=columns, show="headings", height=15)

        self.inspirations_tree.heading("title", text="标题")
        self.inspirations_tree.heading("description", text="描述")
        self.inspirations_tree.heading("category", text="分类")
        self.inspirations_tree.heading("created_at", text="创建时间")

        self.inspirations_tree.column("title", width=200)
        self.inspirations_tree.column("description", width=350)
        self.inspirations_tree.column("category", width=100)
        self.inspirations_tree.column("created_at", width=150)

        self.inspirations_tree.grid(row=1, column=0, sticky="nsew")
        self.inspirations_tree.bind("<Double-1>", lambda e: self._on_item_double_click(e, ItemType.INSPIRATION))

        self._refresh_items(ItemType.INSPIRATION)

    def _create_videos_tab(self):
        videos_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(videos_frame, text="🎬 稍后观看")

        videos_frame.columnconfigure(0, weight=1)
        videos_frame.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(videos_frame)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ttk.Button(toolbar, text="➕ 添加视频", command=lambda: self._add_video_dialog()).pack(side=tk.LEFT, padx=5)
        ttk.Button(toolbar, text="🔄 刷新", command=lambda: self._refresh_items(ItemType.VIDEO)).pack(side=tk.LEFT, padx=5)

        columns = ("title", "url", "platform", "status")
        self.videos_tree = ttk.Treeview(videos_frame, columns=columns, show="headings", height=15)

        self.videos_tree.heading("title", text="标题")
        self.videos_tree.heading("url", text="链接")
        self.videos_tree.heading("platform", text="平台")
        self.videos_tree.heading("status", text="状态")

        self.videos_tree.column("title", width=250)
        self.videos_tree.column("url", width=350)
        self.videos_tree.column("platform", width=100)
        self.videos_tree.column("status", width=100)

        self.videos_tree.grid(row=1, column=0, sticky="nsew")
        self.videos_tree.bind("<Double-1>", lambda e: self._on_item_double_click(e, ItemType.VIDEO))

        self._refresh_items(ItemType.VIDEO)

    def _add_video_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("添加视频")
        dialog.geometry("500x350")
        dialog.transient(self.root)
        dialog.grab_set()

        ttk.Label(dialog, text="标题:", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(20, 5))
        title_entry = ttk.Entry(dialog, font=("微软雅黑", 10), width=50)
        title_entry.pack(padx=20, pady=(0, 10))

        ttk.Label(dialog, text="视频链接:", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(10, 5))
        url_entry = ttk.Entry(dialog, font=("微软雅黑", 10), width=50)
        url_entry.pack(padx=20, pady=(0, 10))

        ttk.Label(dialog, text="描述:", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(10, 5))
        desc_entry = ttk.Entry(dialog, font=("微软雅黑", 10), width=50)
        desc_entry.pack(padx=20, pady=(0, 20))

        def save():
            title = title_entry.get().strip()
            url = url_entry.get().strip()

            if not title and not url:
                messagebox.showwarning("警告", "请输入标题或链接")
                return

            platform = ""
            if "bilibili.com" in url or "b23.tv" in url:
                platform = "哔哩哔哩"
            elif "youtube.com" in url or "youtu.be" in url:
                platform = "YouTube"
            elif "douyin.com" in url:
                platform = "抖音"

            if not title:
                title = f"视频 ({platform or '未知'})"

            item = VideoItem(
                id="",
                type=ItemType.VIDEO.value,
                title=title,
                description=desc_entry.get().strip(),
                created_at="",
                updated_at="",
                status=ItemStatus.PENDING.value,
                tags=["视频"],
                priority=3,
                url=url,
                platform=platform,
                watched=False,
                watch_progress=0
            )

            self.storage.save_item(item, ItemType.VIDEO)
            self._refresh_items(ItemType.VIDEO)
            dialog.destroy()
            self.status_bar.config(text=f"视频已添加: {title}")

        ttk.Button(dialog, text="保存", command=save).pack(pady=10)

    def _refresh_items(self, item_type: ItemType):
        tree = None
        if item_type == ItemType.TASK and hasattr(self, 'tasks_tree'):
            tree = self.tasks_tree
        elif item_type == ItemType.INSPIRATION and hasattr(self, 'inspirations_tree'):
            tree = self.inspirations_tree
        elif item_type == ItemType.VIDEO and hasattr(self, 'videos_tree'):
            tree = self.videos_tree

        if tree is None:
            return

        for item in tree.get_children():
            tree.delete(item)

        items = self.storage.get_all_items(item_type)
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)

        for item in items:
            status_display = {
                "pending": "⏳ 待处理",
                "completed": "✅ 已完成",
                "cancelled": "❌ 已取消"
            }.get(item.get("status", "pending"), item.get("status"))

            if item_type == ItemType.TASK:
                deadline = item.get("deadline", "")
                if deadline:
                    try:
                        dt = datetime.fromisoformat(deadline)
                        deadline = dt.strftime("%Y-%m-%d %H:%M")
                    except:
                        pass
                tree.insert("", tk.END, iid=item["id"], values=(
                    item.get("title", ""),
                    item.get("description", "")[:40],
                    deadline,
                    status_display,
                    f"{item.get('progress', 0)}%"
                ))

            elif item_type == ItemType.INSPIRATION:
                created_at = item.get("created_at", "")
                if created_at:
                    try:
                        dt = datetime.fromisoformat(created_at)
                        created_at = dt.strftime("%Y-%m-%d %H:%M")
                    except:
                        pass
                
                title_display = item.get("title", "")
                image_paths = item.get("image_paths", [])
                if image_paths and len(image_paths) > 0:
                    title_display = f"📷 {title_display}"
                
                tree.insert("", tk.END, iid=item["id"], values=(
                    title_display,
                    item.get("description", "")[:50],
                    item.get("category", "general"),
                    created_at
                ))

            elif item_type == ItemType.VIDEO:
                tree.insert("", tk.END, iid=item["id"], values=(
                    item.get("title", ""),
                    item.get("url", "")[:50],
                    item.get("platform", ""),
                    status_display
                ))

    def _add_item_dialog(self, item_type: ItemType):
        type_names = {
            ItemType.TASK: "任务",
            ItemType.INSPIRATION: "灵感"
        }

        dialog = tk.Toplevel(self.root)
        dialog.title(f"添加{type_names.get(item_type, '项目')}")
        dialog.geometry("500x400")
        dialog.transient(self.root)
        dialog.grab_set()

        ttk.Label(dialog, text="标题:", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(20, 5))
        title_entry = ttk.Entry(dialog, font=("微软雅黑", 10), width=50)
        title_entry.pack(padx=20, pady=(0, 10))

        ttk.Label(dialog, text="描述:", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(10, 5))
        desc_text = scrolledtext.ScrolledText(dialog, font=("微软雅黑", 10), width=50, height=6)
        desc_text.pack(padx=20, pady=(0, 10))

        if item_type == ItemType.TASK:
            ttk.Label(dialog, text="截止时间 (可选, 格式: 2024-01-15 14:30):", font=("微软雅黑", 10)).pack(anchor=tk.W, padx=20, pady=(10, 5))
            deadline_entry = ttk.Entry(dialog, font=("微软雅黑", 10), width=50)
            deadline_entry.pack(padx=20, pady=(0, 10))
        else:
            deadline_entry = None

        def save():
            title = title_entry.get().strip()
            if not title:
                messagebox.showwarning("警告", "请输入标题")
                return

            description = desc_text.get("1.0", tk.END).strip()

            if item_type == ItemType.TASK:
                deadline = None
                if deadline_entry:
                    deadline_str = deadline_entry.get().strip()
                    if deadline_str:
                        try:
                            dt = datetime.strptime(deadline_str, "%Y-%m-%d %H:%M")
                            deadline = dt.isoformat()
                        except ValueError:
                            try:
                                dt = datetime.strptime(deadline_str, "%Y-%m-%d")
                                deadline = dt.isoformat()
                            except ValueError:
                                messagebox.showwarning("警告", "时间格式不正确")
                                return

                item = TaskItem(
                    id="",
                    type=ItemType.TASK.value,
                    title=title,
                    description=description,
                    created_at="",
                    updated_at="",
                    status=ItemStatus.PENDING.value,
                    tags=["任务"],
                    priority=3,
                    deadline=deadline,
                    progress=0
                )
                self.storage.save_item(item, ItemType.TASK)

            else:
                item = InspirationItem(
                    id="",
                    type=ItemType.INSPIRATION.value,
                    title=title,
                    description=description,
                    created_at="",
                    updated_at="",
                    status=ItemStatus.PENDING.value,
                    tags=["灵感"],
                    priority=3,
                    category="general"
                )
                self.storage.save_item(item, ItemType.INSPIRATION)

            self._refresh_items(item_type)
            dialog.destroy()
            self.status_bar.config(text=f"已添加: {title}")

        ttk.Button(dialog, text="保存", command=save).pack(pady=10)

    def _on_item_double_click(self, event, item_type: ItemType):
        tree = None
        if item_type == ItemType.TASK and hasattr(self, 'tasks_tree'):
            tree = self.tasks_tree
        elif item_type == ItemType.INSPIRATION and hasattr(self, 'inspirations_tree'):
            tree = self.inspirations_tree
        elif item_type == ItemType.VIDEO and hasattr(self, 'videos_tree'):
            tree = self.videos_tree

        if tree is None:
            return

        selected = tree.selection()
        if not selected:
            return

        item_id = selected[0]
        self._show_item_actions_dialog(item_id, item_type)

    def _show_item_actions_dialog(self, item_id: str, item_type: ItemType):
        item = self.storage.get_item(item_id, item_type)
        if not item:
            return

        type_names = {
            ItemType.SCHEDULE: "日程",
            ItemType.TASK: "任务",
            ItemType.INSPIRATION: "灵感",
            ItemType.VIDEO: "视频"
        }

        dialog = tk.Toplevel(self.root)
        dialog.title(f"{type_names.get(item_type, '项目')}详情")
        dialog.geometry("500x450")
        dialog.transient(self.root)
        dialog.grab_set()

        info_frame = ttk.LabelFrame(dialog, text="详情", padding="10")
        info_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

        ttk.Label(info_frame, text=f"标题: {item.get('title', '')}", font=("微软雅黑", 11, "bold")).pack(anchor=tk.W, pady=5)

        ttk.Label(info_frame, text=f"状态: {item.get('status', 'pending')}", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=5)

        if item.get("description"):
            ttk.Label(info_frame, text="描述:", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=(10, 5))
            desc_text = scrolledtext.ScrolledText(info_frame, font=("微软雅黑", 10), width=50, height=5)
            desc_text.insert(tk.END, item.get("description", ""))
            desc_text.configure(state=tk.DISABLED)
            desc_text.pack(anchor=tk.W)

        if item.get("url"):
            ttk.Label(info_frame, text=f"链接: {item.get('url', '')}", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=5)

        if item_type == ItemType.INSPIRATION and item.get("image_paths"):
            image_paths = item.get("image_paths", [])
            if image_paths:
                ttk.Label(info_frame, text=f"📷 附带图片: {len(image_paths)}张", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=5)
                
                for i, img_path in enumerate(image_paths, 1):
                    img_name = os.path.basename(img_path)
                    ttk.Label(info_frame, text=f"   {i}. {img_name}", font=("微软雅黑", 9), foreground="gray").pack(anchor=tk.W)

        button_frame = ttk.Frame(dialog)
        button_frame.pack(fill=tk.X, padx=20, pady=(0, 20))

        def mark_completed():
            self.storage.update_item_status(item_id, item_type, ItemStatus.COMPLETED)
            if item_type == ItemType.SCHEDULE:
                self._refresh_schedules()
            else:
                self._refresh_items(item_type)
            dialog.destroy()
            self.status_bar.config(text=f"已标记为完成: {item.get('title', '')}")

        def delete_item():
            if messagebox.askyesno("确认", "确定要删除这个项目吗？"):
                self.storage.delete_item(item_id, item_type)
                if item_type == ItemType.SCHEDULE:
                    self._refresh_schedules()
                else:
                    self._refresh_items(item_type)
                dialog.destroy()
                self.status_bar.config(text="已删除")

        if item.get("status") != "completed":
            ttk.Button(button_frame, text="✅ 标记完成", command=mark_completed).pack(side=tk.LEFT, padx=5)

        ttk.Button(button_frame, text="🗑️ 删除", command=delete_item).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="关闭", command=dialog.destroy).pack(side=tk.RIGHT, padx=5)

    def _create_skills_tab(self):
        skills_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(skills_frame, text="🔧 技能管理")

        skills_frame.columnconfigure(0, weight=1)
        skills_frame.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(skills_frame)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ttk.Button(toolbar, text="🔄 刷新技能", command=self._refresh_skills_list).pack(side=tk.LEFT, padx=5)
        ttk.Button(toolbar, text="ℹ️ 关于技能", command=self._show_skills_help).pack(side=tk.LEFT, padx=5)

        columns = ("name", "description", "status", "usage_count", "last_used")
        self.skills_tree = ttk.Treeview(skills_frame, columns=columns, show="headings", height=15)

        self.skills_tree.heading("name", text="技能名称")
        self.skills_tree.heading("description", text="描述")
        self.skills_tree.heading("status", text="状态")
        self.skills_tree.heading("usage_count", text="使用次数")
        self.skills_tree.heading("last_used", text="最后使用")

        self.skills_tree.column("name", width=150)
        self.skills_tree.column("description", width=350)
        self.skills_tree.column("status", width=80)
        self.skills_tree.column("usage_count", width=80)
        self.skills_tree.column("last_used", width=150)

        self.skills_tree.grid(row=1, column=0, sticky="nsew")

        scrollbar = ttk.Scrollbar(skills_frame, orient=tk.VERTICAL, command=self.skills_tree.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.skills_tree.configure(yscrollcommand=scrollbar.set)

        self.skills_tree.bind("<Double-1>", self._on_skill_double_click)

        self._refresh_skills_list()

    def _refresh_skills_list(self):
        for item in self.skills_tree.get_children():
            self.skills_tree.delete(item)

        skills = self.skill_manager.get_all_skills()
        skills_data = self.storage.get_all_skills()

        skill_data_map = {s.get("id"): s for s in skills_data}

        for skill in skills:
            skill_id = skill.get("skill_id", "")
            skill_data = skill_data_map.get(skill_id, {})

            status_text = "✅ 启用" if skill.get("is_enabled", False) else "❌ 禁用"
            usage_count = skill_data.get("usage_count", 0)
            last_used = skill_data.get("last_used_at", "")
            
            if last_used:
                try:
                    from datetime import datetime
                    dt = datetime.fromisoformat(last_used)
                    last_used = dt.strftime("%Y-%m-%d %H:%M")
                except:
                    pass

            self.skills_tree.insert("", tk.END, iid=skill_id, values=(
                skill.get("name", "未知技能"),
                skill.get("description", "")[:50],
                status_text,
                usage_count,
                last_used or "从未使用"
            ))

    def _on_skill_double_click(self, event):
        selected = self.skills_tree.selection()
        if not selected:
            return

        skill_id = selected[0]
        self._show_skill_actions_dialog(skill_id)

    def _show_skill_actions_dialog(self, skill_id: str):
        skill = self.skill_manager.get_skill(skill_id)
        skill_data = self.storage.get_skill_by_id(skill_id)
        
        if not skill and not skill_data:
            return

        skill_name = skill.name if skill else skill_data.get("title", "未知技能")
        skill_description = skill.description if skill else skill_data.get("description", "")
        is_enabled = skill.is_enabled if skill else skill_data.get("is_enabled", True)

        dialog = tk.Toplevel(self.root)
        dialog.title(f"技能管理: {skill_name}")
        dialog.geometry("500x450")
        dialog.transient(self.root)
        dialog.grab_set()

        info_frame = ttk.LabelFrame(dialog, text="技能信息", padding="10")
        info_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

        ttk.Label(info_frame, text=f"名称: {skill_name}", font=("微软雅黑", 11, "bold")).pack(anchor=tk.W, pady=5)
        ttk.Label(info_frame, text=f"状态: {'✅ 已启用' if is_enabled else '❌ 已禁用'}", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=5)

        ttk.Label(info_frame, text="描述 (可编辑):", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=(10, 5))
        desc_text = scrolledtext.ScrolledText(info_frame, font=("微软雅黑", 10), width=50, height=5)
        desc_text.insert(tk.END, skill_description)
        desc_text.pack(anchor=tk.W, fill=tk.X, expand=True)

        if skill_data:
            usage_count = skill_data.get("usage_count", 0)
            ttk.Label(info_frame, text=f"使用次数: {usage_count}", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=5)

        button_frame = ttk.Frame(dialog)
        button_frame.pack(fill=tk.X, padx=20, pady=(0, 20))

        def save_description():
            new_description = desc_text.get("1.0", tk.END).strip()
            
            skills = self.storage.get_all_skills()
            for s in skills:
                if s.get("id") == skill_id:
                    s["description"] = new_description
                    s["updated_at"] = datetime.now().isoformat()
                    self.storage._write_json("skills.json", skills)
                    break
            
            if skill:
                skill.description = new_description
            
            self._refresh_skills_list()
            messagebox.showinfo("成功", "技能描述已保存")
            self.status_bar.config(text=f"技能描述已更新: {skill_name}")

        def toggle_skill():
            new_status = self.skill_manager.toggle_skill(skill_id)
            if new_status is not None:
                self._refresh_skills_list()
                dialog.destroy()
                self.status_bar.config(text=f"技能已{'启用' if new_status else '禁用'}: {skill_name}")

        def reset_usage():
            if messagebox.askyesno("确认", "确定要重置使用次数吗？"):
                skills = self.storage.get_all_skills()
                for s in skills:
                    if s.get("id") == skill_id:
                        s["usage_count"] = 0
                        s["last_used_at"] = None
                        s["updated_at"] = datetime.now().isoformat()
                        self.storage._write_json("skills.json", skills)
                        break
                self._refresh_skills_list()
                dialog.destroy()
                self.status_bar.config(text=f"使用次数已重置: {skill_name}")

        ttk.Button(button_frame, text="💾 保存描述", command=save_description).pack(side=tk.LEFT, padx=5)
        
        if skill:
            status_btn_text = "❌ 禁用技能" if is_enabled else "✅ 启用技能"
            ttk.Button(button_frame, text=status_btn_text, command=toggle_skill).pack(side=tk.LEFT, padx=5)
        
        ttk.Button(button_frame, text="🔄 重置次数", command=reset_usage).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="关闭", command=dialog.destroy).pack(side=tk.RIGHT, padx=5)

    def _show_skills_help(self):
        help_text = """
🔧 技能系统说明

技能是AI桌面助手的扩展功能模块，可以自动识别用户输入并执行特定操作。

📌 内置技能:
  • 视频链接处理 - 自动识别哔哩哔哩、YouTube、抖音等视频链接，
    并将视频信息保存到「稍后观看」列表中。

🎯 如何使用技能:
  1. 自动模式: 发送消息时，系统会自动检测是否有匹配的技能，
     如果有则自动执行。
  
  2. 手动选择: 点击对话页面上方的「常用技能」按钮，
     选择特定技能后发送消息，将强制使用该技能处理。

⚙️ 技能管理:
  • 双击技能列表项可以查看详情并启用/禁用技能
  • 禁用的技能不会被自动触发
  • 使用次数统计可以帮助你了解哪些技能最常用

💡 提示:
  视频链接处理技能支持以下平台:
  • 哔哩哔哩 (bilibili.com, b23.tv)
  • YouTube (youtube.com, youtu.be)
  • 抖音 (douyin.com)
"""
        messagebox.showinfo("技能系统帮助", help_text)

    def _create_settings_tab(self):
        settings_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(settings_frame, text="⚙️ 设置")

        api_frame = ttk.LabelFrame(settings_frame, text="AI API 设置", padding="10")
        api_frame.pack(fill=tk.X, padx=10, pady=10)

        provider_defaults = {
            "openai": {
                "base_url": "https://api.openai.com/v1",
                "model": "gpt-3.5-turbo",
                "description": "OpenAI API"
            },
            "bailian": {
                "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "model": "qwen-turbo",
                "description": "阿里云百炼API"
            },
            "dashscope": {
                "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "model": "qwen-turbo",
                "description": "阿里云DashScope API"
            },
            "anthropic": {
                "base_url": "https://api.anthropic.com/v1",
                "model": "claude-3-sonnet-20240229",
                "description": "Anthropic Claude API"
            }
        }

        ttk.Label(api_frame, text="API Provider:", font=("微软雅黑", 10)).grid(row=0, column=0, sticky=tk.W, pady=5)
        provider_var = tk.StringVar(value=self.config.get("ai_api", {}).get("provider", "openai"))
        provider_combo = ttk.Combobox(api_frame, textvariable=provider_var, values=["openai", "bailian", "dashscope", "anthropic"], width=30)
        provider_combo.grid(row=0, column=1, sticky=tk.W, padx=10, pady=5)

        ttk.Label(api_frame, text="API Key:", font=("微软雅黑", 10)).grid(row=1, column=0, sticky=tk.W, pady=5)
        api_key_var = tk.StringVar(value=self.config.get("ai_api", {}).get("api_key", ""))
        api_key_entry = ttk.Entry(api_frame, textvariable=api_key_var, width=50, show="*")
        api_key_entry.grid(row=1, column=1, sticky=tk.W, padx=10, pady=5)

        ttk.Label(api_frame, text="Model:", font=("微软雅黑", 10)).grid(row=2, column=0, sticky=tk.W, pady=5)
        model_var = tk.StringVar(value=self.config.get("ai_api", {}).get("model", "gpt-3.5-turbo"))
        model_entry = ttk.Entry(api_frame, textvariable=model_var, width=30)
        model_entry.grid(row=2, column=1, sticky=tk.W, padx=10, pady=5)

        ttk.Label(api_frame, text="Base URL:", font=("微软雅黑", 10)).grid(row=3, column=0, sticky=tk.W, pady=5)
        base_url_var = tk.StringVar(value=self.config.get("ai_api", {}).get("base_url", "https://api.openai.com/v1"))
        base_url_entry = ttk.Entry(api_frame, textvariable=base_url_var, width=50)
        base_url_entry.grid(row=3, column=1, sticky=tk.W, padx=10, pady=5)

        def on_provider_changed(event=None):
            provider = provider_var.get().lower()
            if provider in provider_defaults:
                defaults = provider_defaults[provider]
                current_base_url = base_url_var.get()
                current_model = model_var.get()

                if not current_base_url or current_base_url in [v["base_url"] for k, v in provider_defaults.items()]:
                    base_url_var.set(defaults["base_url"])

                if not current_model or current_model in [v["model"] for k, v in provider_defaults.items()]:
                    model_var.set(defaults["model"])

        provider_combo.bind("<<ComboboxSelected>>", on_provider_changed)

        info_label = ttk.Label(api_frame, text="提示: 选择Provider后会自动填充默认的Base URL和Model", font=("微软雅黑", 9), foreground="gray")
        info_label.grid(row=4, column=0, columnspan=2, sticky=tk.W, padx=5, pady=5)

        def save_api_settings():
            self.config["ai_api"] = {
                "provider": provider_var.get(),
                "api_key": api_key_var.get(),
                "model": model_var.get(),
                "base_url": base_url_var.get()
            }

            config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)

            self.ai_client = AIClient(self.config, self.storage)
            self.interactive_assistant = InteractiveAssistant(self.config, self.storage, self.ai_client)

            messagebox.showinfo("成功", "设置已保存")
            self.status_bar.config(text="API设置已更新")

        ttk.Button(api_frame, text="保存设置", command=save_api_settings).grid(row=5, column=0, padx=5, pady=10)

        def test_api():
            self.status_bar.config(text="正在测试API连接...")

            def run_test():
                try:
                    result = self.ai_client.test_connection()

                    def show_result():
                        if result.get("success"):
                            messagebox.showinfo(
                                "测试成功",
                                f"✅ API连接成功！\n\n"
                                f"模型: {result.get('model', '未知')}\n"
                                f"回复: {result.get('reply', '无')}\n\n"
                                f"{result.get('details', '')}"
                            )
                            self.status_bar.config(text="API测试成功！")
                        else:
                            messagebox.showerror(
                                "测试失败",
                                f"❌ {result.get('error', '未知错误')}\n\n"
                                f"{result.get('details', '')}"
                            )
                            self.status_bar.config(text="API测试失败")

                    self.root.after(0, show_result)
                except Exception as e:
                    def show_error():
                        messagebox.showerror("测试错误", f"测试过程中出错: {str(e)}")
                        self.status_bar.config(text="API测试出错")
                    self.root.after(0, show_error)

            thread = threading.Thread(target=run_test, daemon=True)
            thread.start()

        ttk.Button(api_frame, text="测试API连接", command=test_api).grid(row=5, column=1, padx=5, pady=10)

        status_frame = ttk.LabelFrame(settings_frame, text="状态", padding="10")
        status_frame.pack(fill=tk.X, padx=10, pady=10)

        ai_status = "✅ AI API 已配置" if self.ai_client.is_available() else "⚠️ AI API 未配置"
        ttk.Label(status_frame, text=f"AI 状态: {ai_status}", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=5)

        data_path = os.path.abspath(self.config.get("storage", {}).get("data_dir", "./data"))
        ttk.Label(status_frame, text=f"数据存储位置: {data_path}", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=5)

        stats_frame = ttk.LabelFrame(settings_frame, text="数据统计", padding="10")
        stats_frame.pack(fill=tk.X, padx=10, pady=10)

        def update_stats():
            schedules_count = len(self.storage.get_all_items(ItemType.SCHEDULE))
            tasks_count = len(self.storage.get_all_items(ItemType.TASK))
            inspirations_count = len(self.storage.get_all_items(ItemType.INSPIRATION))
            videos_count = len(self.storage.get_all_items(ItemType.VIDEO))
            chat_count = len(self.storage.get_chat_history())

            for widget in stats_frame.winfo_children():
                widget.destroy()

            ttk.Label(stats_frame, text=f"📅 日程: {schedules_count} 条", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=2)
            ttk.Label(stats_frame, text=f"📋 任务: {tasks_count} 条", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=2)
            ttk.Label(stats_frame, text=f"💡 灵感: {inspirations_count} 条", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=2)
            ttk.Label(stats_frame, text=f"🎬 视频: {videos_count} 条", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=2)
            ttk.Label(stats_frame, text=f"💬 对话: {chat_count} 条", font=("微软雅黑", 10)).pack(anchor=tk.W, pady=2)

        update_stats()
        ttk.Button(stats_frame, text="刷新统计", command=update_stats).pack(pady=10)

        floating_ball_frame = ttk.LabelFrame(settings_frame, text="🔵 悬浮球设置", padding="10")
        floating_ball_frame.pack(fill=tk.X, padx=10, pady=10)

        ttk.Label(
            floating_ball_frame, 
            text="悬浮球功能：关闭主窗口时显示悬浮球，点击悬浮球可重新打开主窗口",
            font=("微软雅黑", 9),
            foreground="gray"
        ).pack(anchor=tk.W, pady=5)

        floating_ball_buttons_frame = ttk.Frame(floating_ball_frame)
        floating_ball_buttons_frame.pack(fill=tk.X, pady=5)

        def show_floating_ball():
            try:
                from modules import FloatingBall
                if self._floating_ball is None:
                    self._floating_ball = FloatingBall(
                        on_click=lambda: self._toggle_floating_ball(),
                        size=60,
                        opacity=0.9,
                        idle_opacity=0.3,
                        idle_timeout=3000
                    )
                    self._floating_ball.create_window(self.root)
                self._floating_ball.show()
                self.status_bar.config(text="悬浮球已显示")
            except Exception as e:
                messagebox.showerror("错误", f"显示悬浮球失败: {str(e)}")

        def hide_floating_ball():
            if self._floating_ball:
                self._floating_ball.hide()
                self.status_bar.config(text="悬浮球已隐藏")

        def test_floating_ball():
            try:
                from modules import FloatingBall
                if self._floating_ball:
                    self._floating_ball.destroy()
                    self._floating_ball = None
                
                self._floating_ball = FloatingBall(
                    on_click=lambda: self._toggle_floating_ball(),
                    size=60,
                    opacity=0.9,
                    idle_opacity=0.3,
                    idle_timeout=3000
                )
                self._floating_ball.create_window(self.root)
                self._floating_ball.show()
                
                messagebox.showinfo(
                    "悬浮球测试",
                    "✅ 悬浮球已创建并显示！\n\n"
                    "请检查屏幕右侧是否有一个蓝色圆形悬浮球。\n\n"
                    "功能说明：\n"
                    "• 拖动悬浮球可以移动位置\n"
                    "• 3秒无操作后会自动变成半透明\n"
                    "• 点击悬浮球会隐藏它并显示此提示\n\n"
                    "点击确定后，点击悬浮球测试点击功能。"
                )
                self.status_bar.config(text="悬浮球测试模式已启动")
            except Exception as e:
                import traceback
                traceback.print_exc()
                messagebox.showerror("错误", f"创建悬浮球失败: {str(e)}")

        def destroy_floating_ball():
            if self._floating_ball:
                self._floating_ball.destroy()
                self._floating_ball = None
                self.status_bar.config(text="悬浮球已销毁")

        ttk.Button(
            floating_ball_buttons_frame, 
            text="🔵 测试悬浮球",
            command=test_floating_ball,
            width=15
        ).pack(side=tk.LEFT, padx=5)

        ttk.Button(
            floating_ball_buttons_frame, 
            text="显示悬浮球",
            command=show_floating_ball,
            width=12
        ).pack(side=tk.LEFT, padx=5)

        ttk.Button(
            floating_ball_buttons_frame, 
            text="隐藏悬浮球",
            command=hide_floating_ball,
            width=12
        ).pack(side=tk.LEFT, padx=5)

        ttk.Button(
            floating_ball_buttons_frame, 
            text="销毁悬浮球",
            command=destroy_floating_ball,
            width=12
        ).pack(side=tk.LEFT, padx=5)

        ttk.Label(
            floating_ball_frame, 
            text="提示：正常使用时，关闭主窗口会自动显示悬浮球，点击悬浮球会重新打开主窗口",
            font=("微软雅黑", 8),
            foreground="gray"
        ).pack(anchor=tk.W, pady=5)

    def _toggle_floating_ball(self):
        if self._floating_ball:
            if self._floating_ball.is_visible():
                self._floating_ball.hide()
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
                self.status_bar.config(text="主窗口已显示")
            else:
                self._floating_ball.show()
                self.root.withdraw()
                self.status_bar.config(text="悬浮球已显示")

    def _on_reminder(self, reminder):
        def show_reminder():
            messagebox.showinfo(
                "🔔 提醒",
                f"{reminder.title}\n\n{reminder.message}"
            )
            self._append_message("系统", f"提醒: {reminder.title}", "system")

        self.root.after(0, show_reminder)

    def _start_initiative_check(self):
        def check():
            while True:
                try:
                    if self.interactive_assistant.should_initiate_interaction():
                        message = self.interactive_assistant.get_initiative_message()
                        self.root.after(0, lambda: self._append_message("助手", message, "assistant"))
                except Exception as e:
                    print(f"主动交互检查错误: {e}")

                time.sleep(300)

        thread = threading.Thread(target=check, daemon=True)
        thread.start()

    def _on_close(self):
        self.reminder_manager.stop()
        self.root.destroy()


def main():
    root = tk.Tk()

    style = ttk.Style()
    style.theme_use("clam")

    app = AIAssistantApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
