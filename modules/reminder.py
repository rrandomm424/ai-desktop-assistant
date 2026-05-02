import threading
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass

from .storage import StorageManager, ItemType, ItemStatus


@dataclass
class Reminder:
    id: str
    item_id: str
    item_type: str
    title: str
    message: str
    reminder_time: str
    is_recurring: bool
    triggered: bool = False


class ReminderManager:
    def __init__(self, config: Dict[str, Any], storage: StorageManager):
        self.config = config
        self.storage = storage
        self.reminders: List[Reminder] = []
        self.callbacks: List[Callable] = []
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.check_interval = config.get("reminder", {}).get("check_interval", 60)

    def add_callback(self, callback: Callable[[Reminder], None]):
        self.callbacks.append(callback)

    def _trigger_reminder(self, reminder: Reminder):
        for callback in self.callbacks:
            try:
                callback(reminder)
            except Exception as e:
                print(f"提醒回调执行错误: {e}")

    def _check_reminders(self):
        now = datetime.now()

        upcoming = self.storage.get_upcoming_schedules(
            minutes_ahead=self.config.get("reminder", {}).get("default_reminder_minutes", 15)
        )

        for schedule in upcoming:
            try:
                scheduled_time = datetime.fromisoformat(schedule.get("scheduled_time", ""))
                time_diff = scheduled_time - now

                if timedelta(0) <= time_diff <= timedelta(minutes=5):
                    reminder = Reminder(
                        id=f"reminder_{schedule['id']}",
                        item_id=schedule["id"],
                        item_type="schedule",
                        title=schedule.get("title", "提醒"),
                        message=f"你有一个日程即将开始：\n{schedule.get('description', schedule.get('title', ''))}",
                        reminder_time=schedule.get("scheduled_time", ""),
                        is_recurring=schedule.get("is_recurring", False)
                    )

                    self._trigger_reminder(reminder)
                    self.storage.mark_reminder_sent(schedule["id"])

            except (ValueError, TypeError) as e:
                print(f"解析时间错误: {e}")
                continue

        pending_tasks = self.storage.get_pending_items(ItemType.TASK)
        for task in pending_tasks:
            deadline = task.get("deadline")
            if not deadline:
                continue

            try:
                deadline_dt = datetime.fromisoformat(deadline)
                time_diff = deadline_dt - now

                if timedelta(hours=1) <= time_diff <= timedelta(hours=2):
                    if not task.get("deadline_reminder_sent", False):
                        reminder = Reminder(
                            id=f"deadline_{task['id']}",
                            item_id=task["id"],
                            item_type="task",
                            title=f"任务截止提醒: {task.get('title', '任务')}",
                            message=f"任务将在约{int(time_diff.total_seconds()/3600)}小时后截止：\n{task.get('description', '')}",
                            reminder_time=deadline,
                            is_recurring=False
                        )
                        self._trigger_reminder(reminder)
            except (ValueError, TypeError):
                continue

    def _run_loop(self):
        while self.running:
            try:
                self._check_reminders()
            except Exception as e:
                print(f"提醒检查错误: {e}")

            time.sleep(self.check_interval)

    def start(self):
        if self.running:
            return

        self.running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()
        print("提醒管理器已启动")

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        print("提醒管理器已停止")

    def get_today_schedule(self) -> List[Dict[str, Any]]:
        schedules = self.storage.get_all_items(ItemType.SCHEDULE)
        today = datetime.now().date()
        today_schedules = []

        for schedule in schedules:
            scheduled_time = schedule.get("scheduled_time")
            if not scheduled_time:
                continue

            try:
                schedule_date = datetime.fromisoformat(scheduled_time).date()
                if schedule_date == today:
                    today_schedules.append(schedule)
            except (ValueError, TypeError):
                continue

        today_schedules.sort(key=lambda x: x.get("scheduled_time", ""))
        return today_schedules

    def get_today_summary(self) -> str:
        schedules = self.get_today_schedule()
        pending_tasks = self.storage.get_pending_items(ItemType.TASK)
        pending_videos = self.storage.get_pending_items(ItemType.VIDEO)
        recent_inspirations = self.storage.get_all_items(ItemType.INSPIRATION)[:5]

        summary_parts = []

        if schedules:
            summary_parts.append(f"📅 今日日程 ({len(schedules)}项):")
            for s in schedules:
                time_str = s.get("scheduled_time", "")
                if time_str:
                    try:
                        dt = datetime.fromisoformat(time_str)
                        time_str = dt.strftime("%H:%M")
                    except:
                        pass
                summary_parts.append(f"  - {time_str} {s.get('title', '')}")

        if pending_tasks:
            summary_parts.append(f"\n📋 待办任务 ({len(pending_tasks)}项):")
            for t in pending_tasks[:5]:
                summary_parts.append(f"  - [ ] {t.get('title', '')}")

        if pending_videos:
            summary_parts.append(f"\n🎬 稍后观看 ({len(pending_videos)}个):")
            for v in pending_videos[:3]:
                summary_parts.append(f"  - {v.get('title', '')}")

        if recent_inspirations:
            summary_parts.append(f"\n💡 最近灵感:")
            for i in recent_inspirations[:3]:
                summary_parts.append(f"  - {i.get('title', '')}")

        if not summary_parts:
            return "今天没有安排的日程和任务，享受轻松的一天吧！"

        return "\n".join(summary_parts)

    def get_overdue_items(self) -> Dict[str, List[Dict[str, Any]]]:
        overdue = {
            "schedules": [],
            "tasks": []
        }

        now = datetime.now()

        schedules = self.storage.get_pending_items(ItemType.SCHEDULE)
        for schedule in schedules:
            scheduled_time = schedule.get("scheduled_time")
            if not scheduled_time:
                continue

            try:
                schedule_dt = datetime.fromisoformat(scheduled_time)
                if schedule_dt < now:
                    overdue["schedules"].append(schedule)
            except (ValueError, TypeError):
                continue

        tasks = self.storage.get_pending_items(ItemType.TASK)
        for task in tasks:
            deadline = task.get("deadline")
            if not deadline:
                continue

            try:
                deadline_dt = datetime.fromisoformat(deadline)
                if deadline_dt < now:
                    overdue["tasks"].append(task)
            except (ValueError, TypeError):
                continue

        return overdue


class InteractiveAssistant:
    def __init__(self, config: Dict[str, Any], storage: StorageManager, ai_client):
        self.config = config
        self.storage = storage
        self.ai_client = ai_client
        self.last_interaction = datetime.now()

    def process_message(self, message: str) -> str:
        self.last_interaction = datetime.now()

        if self.ai_client and self.ai_client.is_available():
            result = self.ai_client.chat(message)
            return result.get("response", "好的，我已经收到了。")
        else:
            return self._simple_process(message)

    def _simple_process(self, message: str) -> str:
        msg_lower = message.lower()

        if any(word in msg_lower for word in ["今天", "日程", "安排", "summary"]):
            return self._get_summary()

        if any(word in msg_lower for word in ["待办", "任务", "task"]):
            tasks = self.storage.get_pending_items(ItemType.TASK)
            if not tasks:
                return "没有待办任务，太棒了！"

            result = "📋 待办任务列表:\n"
            for i, task in enumerate(tasks, 1):
                result += f"{i}. {task.get('title', '')}"
                if task.get('deadline'):
                    try:
                        dt = datetime.fromisoformat(task.get('deadline', ''))
                        result += f" (截止: {dt.strftime('%m-%d %H:%M')})"
                    except:
                        pass
                result += "\n"
            return result

        if any(word in msg_lower for word in ["灵感", "inspiration"]):
            inspirations = self.storage.get_all_items(ItemType.INSPIRATION)
            if not inspirations:
                return "还没有记录灵感，随时告诉我你的想法！"

            result = "💡 最近灵感:\n"
            for i, insp in enumerate(inspirations[-5:], 1):
                result += f"{i}. {insp.get('title', '')}\n"
                if insp.get('description'):
                    result += f"   {insp.get('description', '')[:100]}\n"
            return result

        if any(word in msg_lower for word in ["视频", "稍后看", "video"]):
            videos = self.storage.get_pending_items(ItemType.VIDEO)
            if not videos:
                return "没有待观看的视频。"

            result = "🎬 稍后观看列表:\n"
            for i, video in enumerate(videos, 1):
                result += f"{i}. {video.get('title', '')}"
                if video.get('url'):
                    result += f"\n   {video.get('url')}"
                result += "\n"
            return result

        return f"我收到了你的消息：'{message}'。\n\n你可以尝试以下指令：\n- '今天有什么安排？' - 查看今日日程\n- '查看待办任务' - 查看任务列表\n- '有什么灵感？' - 查看灵感记录\n- '稍后看的视频' - 查看视频列表"

    def _get_summary(self) -> str:
        now = datetime.now()
        greeting = self._get_greeting()

        summary = f"{greeting}！现在是 {now.strftime('%Y年%m月%d日 %H:%M')}\n\n"

        schedules = self.storage.get_pending_items(ItemType.SCHEDULE)
        tasks = self.storage.get_pending_items(ItemType.TASK)
        videos = self.storage.get_pending_items(ItemType.VIDEO)

        today_schedules = []
        for s in schedules:
            st = s.get("scheduled_time")
            if st:
                try:
                    dt = datetime.fromisoformat(st)
                    if dt.date() == now.date():
                        today_schedules.append(s)
                except:
                    pass

        if today_schedules:
            summary += f"📅 今日还有 {len(today_schedules)} 个日程:\n"
            for s in today_schedules:
                st = s.get("scheduled_time")
                try:
                    dt = datetime.fromisoformat(st)
                    time_str = dt.strftime("%H:%M")
                except:
                    time_str = "待定"
                summary += f"  - {time_str} {s.get('title', '')}\n"

        if tasks:
            summary += f"\n📋 还有 {len(tasks)} 个待办任务\n"

        if videos:
            summary += f"\n🎬 还有 {len(videos)} 个视频稍后观看\n"

        if not today_schedules and not tasks and not videos:
            summary += "今天没有安排，享受轻松的时光吧！"

        return summary

    def _get_greeting(self) -> str:
        hour = datetime.now().hour
        if hour < 6:
            return "夜深了"
        elif hour < 9:
            return "早上好"
        elif hour < 12:
            return "上午好"
        elif hour < 14:
            return "中午好"
        elif hour < 17:
            return "下午好"
        elif hour < 19:
            return "傍晚好"
        else:
            return "晚上好"

    def should_initiate_interaction(self) -> bool:
        now = datetime.now()
        hour = now.hour

        if 7 <= hour <= 9 or 12 <= hour <= 13 or 18 <= hour <= 20:
            time_since_last = now - self.last_interaction
            if time_since_last.total_seconds() > 3600:
                return True

        return False

    def get_initiative_message(self) -> str:
        now = datetime.now()
        hour = now.hour

        if 7 <= hour <= 9:
            return self._get_morning_message()
        elif 12 <= hour <= 13:
            return self._get_noon_message()
        elif 18 <= hour <= 20:
            return self._get_evening_message()

        return self._get_summary()

    def _get_morning_message(self) -> str:
        summary = self._get_summary()
        return f"☀️ 早上好！新的一天开始了！\n\n{summary}\n\n有什么需要我帮你记录的吗？"

    def _get_noon_message(self) -> str:
        return "🌤️ 中午了，休息一下吧！\n\n上午过得怎么样？有什么新的想法或者需要调整的安排吗？"

    def _get_evening_message(self) -> str:
        tasks = self.storage.get_pending_items(ItemType.TASK)
        completed_tasks = self.storage.get_completed_items(ItemType.TASK)

        summary = "🌙 晚上好！回顾一下今天：\n\n"

        if completed_tasks:
            summary += f"✅ 已完成 {len(completed_tasks)} 个任务，做得很好！\n"

        if tasks:
            summary += f"📋 还有 {len(tasks)} 个任务待完成\n"

        summary += "\n有什么今天的收获或明天的计划想告诉我吗？"
        return summary
