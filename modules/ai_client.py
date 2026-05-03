import json
from datetime import datetime
from typing import Dict, List, Optional, Any
import re

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None

from .storage import (
    StorageManager,
    ScheduleItem,
    InspirationItem,
    VideoItem,
    TaskItem,
    ChatMessage,
    ItemType,
    ItemStatus
)
from .web_search import should_enable_search, get_search_options


SYSTEM_PROMPT = """你是一个智能桌面助手，帮助用户管理日程、灵感、视频和任务。

用户会通过自然语言和你交流，你需要理解用户的意图，并执行相应的操作。

你可以执行以下操作类型：
1. CREATE_SCHEDULE - 创建日程安排
2. CREATE_INSPIRATION - 记录灵感/想法
3. CREATE_VIDEO - 记录稍后观看的视频
4. CREATE_TASK - 创建任务
5. MARK_COMPLETED - 标记项目为已完成
6. QUERY_ITEMS - 查询项目列表
7. SEARCH_MEMORY - 搜索记忆
8. REMINDER_CHECK - 检查提醒

当解析用户输入时，你需要以JSON格式返回操作指令。格式如下：
{
    "action": "操作类型",
    "params": {
        "title": "标题",
        "description": "详细描述",
        "scheduled_time": "时间（ISO格式）",
        "tags": ["标签1", "标签2"],
        "url": "视频链接（如果是视频）",
        "deadline": "截止时间（如果是任务）",
        "priority": 1-5
    },
    "response": "给用户的自然语言回复"
}

注意：
- 如果用户只说了一句话，需要智能判断意图
- 时间需要解析为ISO格式，如"2024-01-15T14:30:00"
- priority是1-5的数字，5最高
- 如果用户只是问问题或查询，使用QUERY_ITEMS或SEARCH_MEMORY
- 如果用户说"完成了xxx"或"xxx做完了"，使用MARK_COMPLETED
- 请确保返回的是有效的JSON格式
"""


API_PROVIDERS = {
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-3.5-turbo",
        "description": "OpenAI API"
    },
    "bailian": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-turbo",
        "description": "阿里云百炼API"
    },
    "dashscope": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-turbo",
        "description": "阿里云DashScope API"
    },
    "anthropic": {
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-3-sonnet-20240229",
        "description": "Anthropic API"
    }
}


class AIClient:
    def __init__(self, config: Dict[str, Any], storage: StorageManager):
        self.config = config
        self.storage = storage
        self.client = None
        self._initialize_client()

    def _initialize_client(self):
        if OpenAI is None:
            print("警告: openai库未安装，AI功能将不可用")
            return

        api_config = self.config.get("ai_api", {})
        provider = api_config.get("provider", "openai").lower()
        api_key = api_config.get("api_key", "")

        if not api_key:
            print("警告: 未配置API密钥，AI功能将不可用")
            return

        provider_config = API_PROVIDERS.get(provider, API_PROVIDERS["openai"])
        base_url = api_config.get("base_url", provider_config["base_url"])
        model = api_config.get("model", provider_config["default_model"])

        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url
        )
        print(f"AI客户端已初始化: {provider_config['description']} (模型: {model})")

    def _get_context(self) -> str:
        context_parts = []

        upcoming = self.storage.get_upcoming_schedules(1440)
        if upcoming:
            context_parts.append("即将到来的日程:")
            for s in upcoming[:3]:
                context_parts.append(f"- {s.get('title')}: {s.get('scheduled_time')}")

        pending_tasks = self.storage.get_pending_items(ItemType.TASK)
        if pending_tasks:
            context_parts.append(f"\n待处理任务: {len(pending_tasks)}个")

        return "\n".join(context_parts)

    def chat(self, user_message: str) -> Dict[str, Any]:
        print(f"[DEBUG] 处理用户消息: {user_message}")

        try:
            user_msg = ChatMessage(
                id="",
                role="user",
                content=user_message,
                timestamp=datetime.now().isoformat()
            )
            self.storage.save_chat_message(user_msg)
            print("[DEBUG] 用户消息已保存")
        except Exception as e:
            print(f"[DEBUG] 保存用户消息失败: {e}")

        if self.client is None:
            print("[DEBUG] 客户端未初始化，使用fallback")
            return self._fallback_response(user_message)

        try:
            print("[DEBUG] 构建消息...")
            messages = self._build_messages(user_message)
            print(f"[DEBUG] 消息数: {len(messages)}")

            print("[DEBUG] 调用API...")
            api_config = self.config.get("ai_api", {})
            model = api_config.get("model", "gpt-3.5-turbo")
            print(f"[DEBUG] 模型: {model}")

            api_kwargs = {
                "model": model,
                "messages": messages,
                "temperature": 0.7,
                "max_tokens": 1000
            }

            enable_search = should_enable_search(user_message)
            if enable_search:
                search_options = get_search_options()
                api_kwargs["extra_body"] = {
                    "enable_search": True
                }
                print(f"[WebSearch] 已启用联网搜索: {user_message[:50]}...")

            response = self.client.chat.completions.create(**api_kwargs)

            print("[DEBUG] API调用成功")
            assistant_response = response.choices[0].message.content
            print(f"[DEBUG] AI回复: {assistant_response[:100] if assistant_response else '空'}...")

            result = self._parse_response(assistant_response)
            print(f"[DEBUG] 解析结果: action={result.get('action')}")

            try:
                assistant_msg = ChatMessage(
                    id="",
                    role="assistant",
                    content=result.get("response", assistant_response),
                    timestamp=datetime.now().isoformat()
                )
                self.storage.save_chat_message(assistant_msg)
                print("[DEBUG] 助手消息已保存")
            except Exception as e:
                print(f"[DEBUG] 保存助手消息失败: {e}")

            try:
                self._execute_action(result)
                print("[DEBUG] 操作执行成功")
            except Exception as e:
                print(f"[DEBUG] 执行操作失败，但不影响回复: {e}")

            return result

        except Exception as e:
            print(f"[DEBUG] AI调用错误: {e}")
            import traceback
            traceback.print_exc()
            return self._fallback_response(user_message)

    def _build_messages(self, user_message: str) -> List[Dict[str, str]]:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

        context = self._get_context()
        if context:
            messages.append({
                "role": "system",
                "content": f"当前上下文信息:\n{context}"
            })

        history = self.storage.get_chat_history(10)
        for msg in history:
            if msg.get("role") in ["user", "assistant"]:
                messages.append({
                    "role": msg["role"],
                    "content": msg["content"]
                })

        messages.append({"role": "user", "content": user_message})

        return messages

    def _parse_response(self, response: str) -> Dict[str, Any]:
        json_match = re.search(r'\{[\s\S]*\}', response)
        if json_match:
            try:
                parsed = json.loads(json_match.group())
                if "action" in parsed:
                    return parsed
            except json.JSONDecodeError:
                pass

        return {
            "action": "NONE",
            "params": {},
            "response": response
        }

    def _execute_action(self, result: Dict[str, Any]):
        action = result.get("action", "NONE")
        params = result.get("params", {})

        if action == "CREATE_SCHEDULE":
            self._create_schedule(params)
        elif action == "CREATE_INSPIRATION":
            self._create_inspiration(params)
        elif action == "CREATE_VIDEO":
            self._create_video(params)
        elif action == "CREATE_TASK":
            self._create_task(params)
        elif action == "MARK_COMPLETED":
            self._mark_completed(params)

    def _create_schedule(self, params: Dict[str, Any]):
        item = ScheduleItem(
            id="",
            type=ItemType.SCHEDULE.value,
            title=params.get("title", "未命名日程"),
            description=params.get("description", ""),
            created_at="",
            updated_at="",
            status=ItemStatus.PENDING.value,
            tags=params.get("tags", []),
            priority=params.get("priority", 3),
            scheduled_time=params.get("scheduled_time"),
            reminder_time=params.get("reminder_time"),
            is_recurring=False,
            reminder_sent=False
        )
        self.storage.save_item(item, ItemType.SCHEDULE)

    def _create_inspiration(self, params: Dict[str, Any]):
        item = InspirationItem(
            id="",
            type=ItemType.INSPIRATION.value,
            title=params.get("title", "未命名灵感"),
            description=params.get("description", ""),
            created_at="",
            updated_at="",
            status=ItemStatus.PENDING.value,
            tags=params.get("tags", []),
            priority=params.get("priority", 3),
            category=params.get("category", "general"),
            context=params.get("context", "")
        )
        self.storage.save_item(item, ItemType.INSPIRATION)

    def _create_video(self, params: Dict[str, Any]):
        item = VideoItem(
            id="",
            type=ItemType.VIDEO.value,
            title=params.get("title", "未命名视频"),
            description=params.get("description", ""),
            created_at="",
            updated_at="",
            status=ItemStatus.PENDING.value,
            tags=params.get("tags", []),
            priority=params.get("priority", 3),
            url=params.get("url", ""),
            platform=params.get("platform", ""),
            watched=False,
            watch_progress=0
        )
        self.storage.save_item(item, ItemType.VIDEO)

    def _create_task(self, params: Dict[str, Any]):
        item = TaskItem(
            id="",
            type=ItemType.TASK.value,
            title=params.get("title", "未命名任务"),
            description=params.get("description", ""),
            created_at="",
            updated_at="",
            status=ItemStatus.PENDING.value,
            tags=params.get("tags", []),
            priority=params.get("priority", 3),
            deadline=params.get("deadline"),
            estimated_time=params.get("estimated_time"),
            progress=0
        )
        self.storage.save_item(item, ItemType.TASK)

    def _mark_completed(self, params: Dict[str, Any]):
        title = params.get("title", "")
        item_type = params.get("type", "task")

        type_map = {
            "schedule": ItemType.SCHEDULE,
            "inspiration": ItemType.INSPIRATION,
            "video": ItemType.VIDEO,
            "task": ItemType.TASK
        }
        item_type_enum = type_map.get(item_type, ItemType.TASK)

        items = self.storage.get_pending_items(item_type_enum)
        for item in items:
            if title.lower() in item.get("title", "").lower():
                self.storage.update_item_status(item["id"], item_type_enum, ItemStatus.COMPLETED)
                break

    def _fallback_response(self, user_message: str) -> Dict[str, Any]:
        msg_lower = user_message.lower()

        if any(word in msg_lower for word in ["日程", "安排", "约会", "会议", "明天", "后天"]):
            return {
                "action": "CREATE_SCHEDULE",
                "params": {
                    "title": user_message,
                    "description": user_message,
                    "tags": ["手动添加"]
                },
                "response": f"好的，我已经帮你记录了日程：{user_message}。请告诉我具体时间，我可以为你设置提醒。"
            }

        if any(word in msg_lower for word in ["灵感", "想法", "创意"]):
            return {
                "action": "CREATE_INSPIRATION",
                "params": {
                    "title": user_message[:30] + "..." if len(user_message) > 30 else user_message,
                    "description": user_message,
                    "tags": ["灵感"]
                },
                "response": f"好的，我已经帮你记录了这个灵感！"
            }

        if any(word in msg_lower for word in ["视频", "看", "稍后"]):
            urls = re.findall(r'https?://[^\s]+', user_message)
            url = urls[0] if urls else ""
            return {
                "action": "CREATE_VIDEO",
                "params": {
                    "title": user_message[:30] + "..." if len(user_message) > 30 else user_message,
                    "description": user_message,
                    "url": url,
                    "tags": ["稍后观看"]
                },
                "response": f"好的，我已经帮你记录了这个视频，稍后可以提醒你观看！"
            }

        if any(word in msg_lower for word in ["任务", "待办", "完成", "做"]):
            return {
                "action": "CREATE_TASK",
                "params": {
                    "title": user_message[:30] + "..." if len(user_message) > 30 else user_message,
                    "description": user_message,
                    "tags": ["待办"]
                },
                "response": f"好的，我已经帮你添加到待办任务中了！"
            }

        if any(word in msg_lower for word in ["完成了", "做完了", "搞定了"]):
            return {
                "action": "MARK_COMPLETED",
                "params": {
                    "title": user_message
                },
                "response": "好的，我帮你标记为已完成！"
            }

        return {
            "action": "NONE",
            "params": {},
            "response": f"我收到了你的消息：'{user_message}'。你可以告诉我这是日程、灵感、视频还是任务，我会帮你记录并设置提醒。"
        }

    def is_available(self) -> bool:
        return self.client is not None

    def test_connection(self) -> Dict[str, Any]:
        if OpenAI is None:
            return {
                "success": False,
                "error": "openai库未安装",
                "details": "请运行: pip install openai"
            }

        if self.client is None:
            return {
                "success": False,
                "error": "客户端未初始化",
                "details": "请检查API Key是否已配置"
            }

        try:
            api_config = self.config.get("ai_api", {})
            model = api_config.get("model", "gpt-3.5-turbo")

            response = self.client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "user", "content": "Hello, please reply with 'API连接成功'"}
                ],
                max_tokens=20
            )

            reply = response.choices[0].message.content
            return {
                "success": True,
                "model": model,
                "reply": reply,
                "details": f"API连接成功！使用模型: {model}"
            }

        except Exception as e:
            error_msg = str(e)
            return {
                "success": False,
                "error": "API调用失败",
                "details": f"错误信息: {error_msg}\n\n请检查:\n1. API Key是否正确\n2. 网络连接是否正常\n3. API服务是否可用\n4. 账户余额是否充足"
            }
