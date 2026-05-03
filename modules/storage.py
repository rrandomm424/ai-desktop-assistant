import json
import os
from datetime import datetime
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
from enum import Enum


class ItemType(Enum):
    SCHEDULE = "schedule"
    INSPIRATION = "inspiration"
    VIDEO = "video"
    TASK = "task"
    NOTE = "note"
    SKILL = "skill"


class ItemStatus(Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass
class BaseItem:
    id: str
    type: str
    title: str
    description: str
    created_at: str
    updated_at: str
    status: str
    tags: List[str]
    priority: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BaseItem":
        return cls(**data)


@dataclass
class ScheduleItem(BaseItem):
    scheduled_time: Optional[str] = None
    reminder_time: Optional[str] = None
    is_recurring: bool = False
    recurring_pattern: Optional[str] = None
    reminder_sent: bool = False


@dataclass
class InspirationItem(BaseItem):
    category: str = "general"
    context: str = ""
    related_items: List[str] = None
    image_paths: List[str] = None


@dataclass
class VideoItem(BaseItem):
    url: str = ""
    duration: str = ""
    platform: str = ""
    watched: bool = False
    watch_progress: int = 0


@dataclass
class TaskItem(BaseItem):
    deadline: Optional[str] = None
    estimated_time: Optional[str] = None
    actual_time: Optional[str] = None
    dependencies: List[str] = None
    progress: int = 0


@dataclass
class SkillItem(BaseItem):
    file_path: str = ""
    version: str = "1.0.0"
    author: str = ""
    is_enabled: bool = True
    usage_count: int = 0
    last_used_at: Optional[str] = None
    skill_type: str = "general"
    trigger_keywords: List[str] = None


@dataclass
class ChatMessage:
    id: str
    role: str
    content: str
    timestamp: str
    items_related: List[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class StorageManager:
    def __init__(self, data_dir: str = "./data"):
        self.data_dir = data_dir
        self._ensure_directories()
        self._initialize_files()

    def _ensure_directories(self):
        if not os.path.exists(self.data_dir):
            os.makedirs(self.data_dir)

    def _initialize_files(self):
        files = {
            "schedules.json": [],
            "inspirations.json": [],
            "videos.json": [],
            "tasks.json": [],
            "notes.json": [],
            "skills.json": [],
            "chat_history.json": [],
            "memories.json": []
        }

        for filename, default_data in files.items():
            filepath = os.path.join(self.data_dir, filename)
            if not os.path.exists(filepath):
                with open(filepath, "w", encoding="utf-8") as f:
                    json.dump(default_data, f, ensure_ascii=False, indent=2)

    def _read_json(self, filename: str) -> List[Dict[str, Any]]:
        filepath = os.path.join(self.data_dir, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _write_json(self, filename: str, data: List[Dict[str, Any]]):
        filepath = os.path.join(self.data_dir, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _generate_id(self) -> str:
        return datetime.now().strftime("%Y%m%d%H%M%S%f")

    def _get_filename_by_type(self, item_type: ItemType) -> str:
        type_map = {
            ItemType.SCHEDULE: "schedules.json",
            ItemType.INSPIRATION: "inspirations.json",
            ItemType.VIDEO: "videos.json",
            ItemType.TASK: "tasks.json",
            ItemType.SKILL: "skills.json",
        }
        return type_map.get(item_type, "notes.json")

    def save_item(self, item: BaseItem, item_type: ItemType) -> str:
        filename = self._get_filename_by_type(item_type)
        items = self._read_json(filename)

        if not item.id:
            item.id = self._generate_id()

        now = datetime.now().isoformat()
        if not item.created_at:
            item.created_at = now
        item.updated_at = now

        existing_index = next((i for i, x in enumerate(items) if x.get("id") == item.id), None)

        if existing_index is not None:
            items[existing_index] = item.to_dict()
        else:
            items.append(item.to_dict())

        self._write_json(filename, items)
        return item.id

    def get_item(self, item_id: str, item_type: ItemType) -> Optional[Dict[str, Any]]:
        filename = self._get_filename_by_type(item_type)
        items = self._read_json(filename)
        return next((x for x in items if x.get("id") == item_id), None)

    def get_all_items(self, item_type: ItemType) -> List[Dict[str, Any]]:
        filename = self._get_filename_by_type(item_type)
        return self._read_json(filename)

    def get_pending_items(self, item_type: ItemType) -> List[Dict[str, Any]]:
        items = self.get_all_items(item_type)
        return [x for x in items if x.get("status") == ItemStatus.PENDING.value]

    def get_completed_items(self, item_type: ItemType) -> List[Dict[str, Any]]:
        items = self.get_all_items(item_type)
        return [x for x in items if x.get("status") == ItemStatus.COMPLETED.value]

    def update_item_status(self, item_id: str, item_type: ItemType, status: ItemStatus) -> bool:
        filename = self._get_filename_by_type(item_type)
        items = self._read_json(filename)

        for item in items:
            if item.get("id") == item_id:
                item["status"] = status.value
                item["updated_at"] = datetime.now().isoformat()
                self._write_json(filename, items)
                return True
        return False

    def delete_item(self, item_id: str, item_type: ItemType) -> bool:
        filename = self._get_filename_by_type(item_type)
        items = self._read_json(filename)

        original_len = len(items)
        items = [x for x in items if x.get("id") != item_id]

        if len(items) < original_len:
            self._write_json(filename, items)
            return True
        return False

    def save_chat_message(self, message: ChatMessage) -> str:
        messages = self._read_json("chat_history.json")

        if not message.id:
            message.id = self._generate_id()

        messages.append(message.to_dict())
        self._write_json("chat_history.json", messages)
        return message.id

    def get_chat_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        messages = self._read_json("chat_history.json")
        return messages[-limit:] if limit else messages

    def save_memory(self, memory: Dict[str, Any]) -> str:
        memories = self._read_json("memories.json")

        if "id" not in memory:
            memory["id"] = self._generate_id()
        if "created_at" not in memory:
            memory["created_at"] = datetime.now().isoformat()

        memories.append(memory)
        self._write_json("memories.json", memories)
        return memory["id"]

    def search_memories(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        memories = self._read_json("memories.json")
        results = []

        query_lower = query.lower()
        for memory in memories:
            content = str(memory.get("content", "")).lower()
            title = str(memory.get("title", "")).lower()
            if query_lower in content or query_lower in title:
                results.append(memory)

        return results[:limit]

    def get_items_by_tag(self, tag: str) -> Dict[ItemType, List[Dict[str, Any]]]:
        results = {}

        for item_type in [ItemType.SCHEDULE, ItemType.INSPIRATION, ItemType.VIDEO, ItemType.TASK]:
            items = self.get_all_items(item_type)
            filtered = [x for x in items if tag in x.get("tags", [])]
            if filtered:
                results[item_type] = filtered

        return results

    def get_upcoming_schedules(self, minutes_ahead: int = 60) -> List[Dict[str, Any]]:
        from datetime import timedelta

        schedules = self.get_pending_items(ItemType.SCHEDULE)
        now = datetime.now()
        upcoming = []

        for schedule in schedules:
            scheduled_time = schedule.get("scheduled_time")
            if not scheduled_time:
                continue

            try:
                schedule_dt = datetime.fromisoformat(scheduled_time)
                time_diff = schedule_dt - now

                if timedelta(0) <= time_diff <= timedelta(minutes=minutes_ahead):
                    if not schedule.get("reminder_sent", False):
                        upcoming.append(schedule)
            except (ValueError, TypeError):
                continue

        return upcoming

    def mark_reminder_sent(self, schedule_id: str) -> bool:
        filename = self._get_filename_by_type(ItemType.SCHEDULE)
        schedules = self._read_json(filename)

        for schedule in schedules:
            if schedule.get("id") == schedule_id:
                schedule["reminder_sent"] = True
                schedule["updated_at"] = datetime.now().isoformat()
                self._write_json(filename, schedules)
                return True
        return False

    def get_all_skills(self) -> List[Dict[str, Any]]:
        return self.get_all_items(ItemType.SKILL)

    def get_enabled_skills(self) -> List[Dict[str, Any]]:
        skills = self.get_all_skills()
        return [s for s in skills if s.get("is_enabled", False)]

    def get_skill_by_id(self, skill_id: str) -> Optional[Dict[str, Any]]:
        return self.get_item(skill_id, ItemType.SKILL)

    def save_skill(self, skill: SkillItem) -> str:
        return self.save_item(skill, ItemType.SKILL)

    def toggle_skill(self, skill_id: str) -> Optional[bool]:
        skills = self.get_all_skills()
        for skill in skills:
            if skill.get("id") == skill_id:
                skill["is_enabled"] = not skill.get("is_enabled", True)
                skill["updated_at"] = datetime.now().isoformat()
                self._write_json("skills.json", skills)
                return skill["is_enabled"]
        return None

    def update_skill_usage(self, skill_id: str) -> bool:
        skills = self.get_all_skills()
        for skill in skills:
            if skill.get("id") == skill_id:
                skill["usage_count"] = skill.get("usage_count", 0) + 1
                skill["last_used_at"] = datetime.now().isoformat()
                skill["updated_at"] = datetime.now().isoformat()
                self._write_json("skills.json", skills)
                return True
        return False

    def delete_skill(self, skill_id: str) -> bool:
        return self.delete_item(skill_id, ItemType.SKILL)

    def get_most_used_skills(self, limit: int = 5) -> List[Dict[str, Any]]:
        skills = self.get_enabled_skills()
        skills.sort(key=lambda x: x.get("usage_count", 0), reverse=True)
        return skills[:limit]
