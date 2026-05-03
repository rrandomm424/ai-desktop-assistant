import os
import json
import importlib.util
import re
from typing import Dict, List, Optional, Any, Callable
from datetime import datetime

from .storage import (
    StorageManager,
    SkillItem,
    ItemType,
    ItemStatus,
    VideoItem,
    ScheduleItem,
    InspirationItem
)
from .video_fetcher import VideoFetcher, VideoInfo, detect_video_platform


class BaseSkill:
    def __init__(self, skill_id: str, name: str, description: str):
        self.skill_id = skill_id
        self.name = name
        self.description = description
        self.trigger_keywords: List[str] = []
        self.is_enabled = True

    def can_handle(self, message: str) -> bool:
        if not self.trigger_keywords:
            return False
        message_lower = message.lower()
        for keyword in self.trigger_keywords:
            if keyword.lower() in message_lower:
                return True
        return False

    def execute(self, message: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        raise NotImplementedError("Skill must implement execute method")

    def get_info(self) -> Dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "description": self.description,
            "trigger_keywords": self.trigger_keywords,
            "is_enabled": self.is_enabled
        }


class SkillResult:
    def __init__(self, success: bool, message: str = "", data: Dict[str, Any] = None):
        self.success = success
        self.message = message
        self.data = data or {}
        self.timestamp = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "message": self.message,
            "data": self.data,
            "timestamp": self.timestamp
        }


VIDEO_FETCH_PROMPT = """你是一个视频信息分析助手。用户提供了视频链接，请分析并提取视频的关键信息。

视频链接: {url}
视频平台: {platform}

请以JSON格式返回以下信息：
{{
    "title": "视频标题",
    "description": "视频简介或描述",
    "author": "作者/UP主名称（如可识别）",
    "estimated_duration": "预估时长（如可识别）",
    "category": "视频分类/主题"
}}

注意：
1. 从URL和平台信息推断视频标题和内容
2. 对于B站视频，BV号或av号可以帮助识别
3. 对于YouTube视频，视频ID可以帮助识别
4. 如果无法确定具体信息，请给出合理的默认值
5. 确保返回的是有效的JSON格式"""


class VideoLinkSkill(BaseSkill):
    def __init__(self, skill_id: str, name: str, description: str):
        super().__init__(skill_id, name, description)
        self.trigger_keywords = [
            "视频", "看视频", "稍后看", "保存视频", "bilibili", "b站", 
            "youtube", "油管", "抖音", "douyin", "http", "https", "www"
        ]
        self.video_fetcher = VideoFetcher()
        self._url_pattern = re.compile(
            r'https?://[^\s<>\"\'\,\)\]]+|www\.[^\s<>\"\'\,\)\]]+|b23\.tv/[a-zA-Z0-9]+|youtu\.be/[a-zA-Z0-9_-]+',
            re.IGNORECASE
        )
        self._video_platforms = {
            "bilibili": [r"bilibili\.com", r"b23\.tv", r"b站", r"哔哩哔哩"],
            "youtube": [r"youtube\.com", r"youtu\.be", r"youtube", r"油管"],
            "douyin": [r"douyin\.com", r"iesdouyin\.com", r"抖音"]
        }

    def can_handle(self, message: str) -> bool:
        urls = self._extract_urls(message)
        if urls:
            for url in urls:
                platform = self._detect_platform(url)
                if platform != "未知":
                    return True
        
        for keyword in self.trigger_keywords:
            if keyword.lower() in message.lower():
                return True
        
        return False

    def _extract_urls(self, message: str) -> List[str]:
        print(f"[VideoLinkSkill] Extracting URLs from message: {message}")
        
        urls = self._url_pattern.findall(message)
        print(f"[VideoLinkSkill] Found URLs with regex: {urls}")
        
        result = []
        for url in urls:
            url = url.strip().rstrip('.,;:!?)("\'')
            if not url.startswith("http"):
                if url.startswith("www."):
                    url = "https://" + url
                elif "b23.tv" in url or "youtu.be" in url:
                    url = "https://" + url
            
            if url.startswith("http"):
                result.append(url)
        
        print(f"[VideoLinkSkill] Processed URLs: {result}")
        return result

    def _detect_platform(self, url: str) -> str:
        url_lower = url.lower()
        
        if "bilibili.com" in url_lower or "b23.tv" in url_lower:
            return "哔哩哔哩"
        elif "youtube.com" in url_lower or "youtu.be" in url_lower:
            return "YouTube"
        elif "douyin.com" in url_lower or "iesdouyin.com" in url_lower:
            return "抖音"
        else:
            return "未知"

    def _get_video_info_from_web(self, url: str) -> Optional[Dict[str, Any]]:
        try:
            from .web_extractor import extract_video_info, web_extractor
            
            print(f"[VideoLinkSkill] Extracting video info from web: {url}")
            video_data = extract_video_info(url)
            
            if video_data.get("success"):
                print(f"[VideoLinkSkill] Web extraction successful: {video_data.get('title')}")
                return {
                    "title": video_data.get("title", ""),
                    "description": video_data.get("description", ""),
                    "author": video_data.get("author", ""),
                    "platform": video_data.get("platform", ""),
                    "source": "web"
                }
            else:
                print("[VideoLinkSkill] Web extraction returned success=False, but checking for usable data...")
                title = video_data.get("title", "")
                if title and len(title) > 3:
                    print(f"[VideoLinkSkill] Using partial data with title: {title}")
                    return {
                        "title": title,
                        "description": video_data.get("description", ""),
                        "author": video_data.get("author", ""),
                        "platform": video_data.get("platform", ""),
                        "source": "web"
                    }
                return None
                
        except ImportError as e:
            print(f"[VideoLinkSkill] web_extractor not available: {e}")
            return None
        except Exception as e:
            print(f"[VideoLinkSkill] Error getting video info from web: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _get_video_info_from_ai(self, url: str, platform: str, ai_client, config: Dict[str, Any]) -> Dict[str, Any]:
        if ai_client is None or not ai_client.is_available():
            print("[VideoLinkSkill] AI client not available")
            return self._get_default_video_info(url, platform)

        try:
            print(f"[VideoLinkSkill] Getting video info from AI: {url}")
            prompt = VIDEO_FETCH_PROMPT.format(url=url, platform=platform)
            
            api_config = config.get("ai_api", {})
            model = api_config.get("model", "gpt-3.5-turbo")
            
            messages = [
                {"role": "system", "content": "你是一个专业的视频信息分析助手。请根据用户提供的视频链接和平台信息，分析并提取视频的关键信息。以JSON格式返回结果。"},
                {"role": "user", "content": prompt}
            ]
            
            response = ai_client.client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.3,
                max_tokens=500
            )
            
            assistant_response = response.choices[0].message.content
            print(f"[VideoLinkSkill] AI response: {assistant_response[:200] if assistant_response else 'None'}...")
            
            json_match = re.search(r'\{[\s\S]*\}', assistant_response)
            if json_match:
                try:
                    parsed = json.loads(json_match.group())
                    return {
                        "title": parsed.get("title", f"{platform}视频"),
                        "description": parsed.get("description", f"来自{platform}的视频: {url}"),
                        "author": parsed.get("author", ""),
                        "category": parsed.get("category", "视频"),
                        "source": "ai"
                    }
                except json.JSONDecodeError:
                    pass
            
            return self._get_default_video_info(url, platform)
            
        except Exception as e:
            print(f"[VideoLinkSkill] AI获取视频信息失败: {e}")
            return self._get_default_video_info(url, platform)

    def _get_default_video_info(self, url: str, platform: str) -> Dict[str, Any]:
        print(f"[VideoLinkSkill] Using default video info for: {url}")
        video_info = self.video_fetcher.fetch_video_info(url)
        
        return {
            "title": video_info.title if video_info else f"{platform}视频",
            "description": video_info.description if video_info else f"来自{platform}的视频链接: {url}",
            "author": video_info.author if video_info else "",
            "category": "视频",
            "source": "default"
        }

    def _merge_video_info(self, info1: Optional[Dict], info2: Dict) -> Dict:
        if not info1:
            return info2
        
        result = info2.copy()
        
        if info1.get("title") and len(info1["title"]) > len(result.get("title", "")):
            result["title"] = info1["title"]
        
        if info1.get("description") and len(info1["description"]) > len(result.get("description", "")):
            result["description"] = info1["description"]
        
        if info1.get("author") and not result.get("author"):
            result["author"] = info1["author"]
        
        return result

    def execute(self, message: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        print(f"[VideoLinkSkill] execute called with message: {message}")
        context = context or {}
        urls = self._extract_urls(message)
        
        if not urls:
            return {
                "message": "未检测到视频链接，请提供有效的视频链接。支持的平台：哔哩哔哩、YouTube、抖音。",
                "data": {"success": False}
            }

        saved_videos = []
        storage = context.get("storage")
        ai_client = context.get("ai_client")
        config = context.get("config", {})
        
        for url in urls:
            print(f"[VideoLinkSkill] Processing URL: {url}")
            platform = self._detect_platform(url)
            print(f"[VideoLinkSkill] Detected platform: {platform}")
            
            if platform == "未知":
                print(f"[VideoLinkSkill] Unknown platform for URL: {url}")
                continue
            
            video_data = self._get_default_video_info(url, platform)
            print(f"[VideoLinkSkill] Default info: title={video_data.get('title')}")
            
            web_info = self._get_video_info_from_web(url)
            if web_info:
                video_data = self._merge_video_info(web_info, video_data)
                print(f"[VideoLinkSkill] After web merge: title={video_data.get('title')}")
            
            if video_data.get("source") != "web" or not video_data.get("title") or len(video_data.get("title", "")) < 5:
                ai_info = self._get_video_info_from_ai(url, platform, ai_client, config)
                video_data = self._merge_video_info(ai_info, video_data)
                print(f"[VideoLinkSkill] After AI merge: title={video_data.get('title')}")
            
            title = video_data.get("title", f"{platform}视频")
            description = video_data.get("description", f"来自{platform}的视频链接: {url}")
            author = video_data.get("author", "")
            category = video_data.get("category", "视频")
            
            tags = ["视频", "稍后观看", platform]
            if category and category != "视频":
                tags.append(category)
            if author:
                tags.append(author)
            
            print(f"[VideoLinkSkill] Final video data: title={title}, author={author}")
            
            if storage:
                video_item = VideoItem(
                    id="",
                    type=ItemType.VIDEO.value,
                    title=title,
                    description=description,
                    created_at="",
                    updated_at="",
                    status=ItemStatus.PENDING.value,
                    tags=tags,
                    priority=3,
                    url=url,
                    platform=platform,
                    watched=False,
                    watch_progress=0
                )
                storage.save_item(video_item, ItemType.VIDEO)
                print(f"[VideoLinkSkill] Video saved to storage")
            
            saved_videos.append({
                "title": title,
                "url": url,
                "platform": platform,
                "description": description,
                "author": author,
                "category": category
            })

        if not saved_videos:
            return {
                "message": "未识别到支持的视频平台链接。目前支持：哔哩哔哩、YouTube、抖音。",
                "data": {"success": False}
            }

        videos_list = "\n".join([
            f"- {v['platform']}: {v['title']}" + 
            (f" (作者: {v['author']})" if v.get('author') else "")
            for v in saved_videos
        ])
        
        return {
            "message": f"已成功将以下视频添加到稍后观看列表：\n\n{videos_list}\n\n你可以在「🎬 稍后观看」页面查看和管理这些视频。",
            "data": {
                "success": True,
                "videos": saved_videos,
                "count": len(saved_videos)
            }
        }


SCHEDULE_PROMPT = """你是一个日程安排助手。用户提供了日程信息，请分析并提取关键信息。

用户输入: {message}

请以JSON格式返回以下信息：
{{
    "title": "日程标题",
    "description": "详细描述",
    "scheduled_time": "时间（ISO格式，如2024-01-15T14:30:00）",
    "needs_more_info": true/false,
    "missing_fields": ["需要询问的字段列表，如 '时间'、'地点' 等"],
    "follow_up_question": "如果需要更多信息，提出具体的问题"
}}

注意：
1. 尝试从用户输入中提取所有可能的信息
2. 如果时间不明确，设置 needs_more_info 为 true
3. 如果用户说"明天下午"、"后天"等相对时间，请转换为具体的ISO格式
4. 今天是 {today_date}，当前时间是 {current_time}
5. 如果时间信息完整，设置 needs_more_info 为 false"""


class ScheduleSkill(BaseSkill):
    def __init__(self, skill_id: str, name: str, description: str):
        super().__init__(skill_id, name, description)
        self.trigger_keywords = [
            "日程", "安排", "约会", "会议", "明天", "后天", "下周",
            "提醒", "记得", "不要忘记", "时间", "几点", "schedule"
        ]

    def can_handle(self, message: str) -> bool:
        for keyword in self.trigger_keywords:
            if keyword.lower() in message.lower():
                return True
        return False

    def execute(self, message: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        print(f"[ScheduleSkill] execute called with message: {message}")
        context = context or {}
        storage = context.get("storage")
        ai_client = context.get("ai_client")
        config = context.get("config", {})
        is_continuation = context.get("is_continuation", False)
        partial_data = context.get("partial_data", {})

        today_date = datetime.now().strftime("%Y-%m-%d")
        current_time = datetime.now().strftime("%H:%M:%S")

        if is_continuation and partial_data:
            previous_title = partial_data.get("title", "")
            previous_description = partial_data.get("description", "")
            
            print(f"[ScheduleSkill] Continuation: prev_title={previous_title}, prev_desc={previous_description}")
            
            time_parsed = self._parse_time_from_message(message, today_date)
            if time_parsed.get("scheduled_time"):
                title = previous_title or "未命名日程"
                if not title or len(title.strip()) == 0:
                    title = "未命名日程"
                
                description = previous_description or ""
                scheduled_time = time_parsed.get("scheduled_time")
                
                if storage:
                    schedule_item = ScheduleItem(
                        id="",
                        type=ItemType.SCHEDULE.value,
                        title=title,
                        description=description,
                        created_at="",
                        updated_at="",
                        status=ItemStatus.PENDING.value,
                        tags=["日程"],
                        priority=3,
                        scheduled_time=scheduled_time,
                        reminder_time=scheduled_time,
                        is_recurring=False,
                        reminder_sent=False
                    )
                    storage.save_item(schedule_item, ItemType.SCHEDULE)
                    print(f"[ScheduleSkill] Schedule saved (from continuation): {title}")

                time_display = ""
                if scheduled_time:
                    try:
                        dt = datetime.fromisoformat(scheduled_time)
                        time_display = dt.strftime("%Y-%m-%d %H:%M")
                    except:
                        time_display = scheduled_time

                result_message = f"已成功添加日程：\n\n📌 标题: {title}"
                if description:
                    result_message += f"\n📝 描述: {description}"
                if time_display:
                    result_message += f"\n⏰ 时间: {time_display}"
                result_message += "\n\n你可以在「📅 日程安排」页面查看和管理这个日程。"

                return {
                    "message": result_message,
                    "data": {
                        "success": True,
                        "schedule": {
                            "title": title,
                            "description": description,
                            "scheduled_time": scheduled_time
                        }
                    }
                }
            else:
                return {
                    "message": "我没能理解你说的时间，请用更清晰的方式告诉我，比如：\n- \"明天下午3点\"\n- \"下周一上午10点\"\n- \"3月15日 14:30\"\n\n或者输入'取消'来取消当前操作。",
                    "data": {
                        "success": False,
                        "needs_more_info": True,
                        "missing_fields": ["时间"],
                        "partial_info": {
                            "title": previous_title,
                            "description": previous_description
                        }
                    }
                }

        if ai_client and ai_client.is_available():
            parsed_info = self._parse_with_ai(message, ai_client, config, today_date, current_time)
        else:
            parsed_info = self._parse_simple(message, today_date)

        if parsed_info.get("needs_more_info", False):
            return {
                "message": parsed_info.get("follow_up_question", "请告诉我更多信息，比如具体时间？"),
                "data": {
                    "success": False,
                    "needs_more_info": True,
                    "missing_fields": parsed_info.get("missing_fields", []),
                    "partial_info": {
                        "title": parsed_info.get("title", ""),
                        "description": parsed_info.get("description", "")
                    }
                }
            }

        title = parsed_info.get("title", "未命名日程")
        description = parsed_info.get("description", message)
        scheduled_time = parsed_info.get("scheduled_time")

        if not title or len(title.strip()) == 0:
            title = message[:30] + "..." if len(message) > 30 else message

        if storage:
            schedule_item = ScheduleItem(
                id="",
                type=ItemType.SCHEDULE.value,
                title=title,
                description=description,
                created_at="",
                updated_at="",
                status=ItemStatus.PENDING.value,
                tags=["日程"],
                priority=3,
                scheduled_time=scheduled_time,
                reminder_time=scheduled_time,
                is_recurring=False,
                reminder_sent=False
            )
            storage.save_item(schedule_item, ItemType.SCHEDULE)
            print(f"[ScheduleSkill] Schedule saved: {title}")

        time_display = ""
        if scheduled_time:
            try:
                dt = datetime.fromisoformat(scheduled_time)
                time_display = dt.strftime("%Y-%m-%d %H:%M")
            except:
                time_display = scheduled_time

        result_message = f"已成功添加日程：\n\n📌 标题: {title}"
        if description and description != message:
            result_message += f"\n📝 描述: {description}"
        if time_display:
            result_message += f"\n⏰ 时间: {time_display}"
        result_message += "\n\n你可以在「📅 日程安排」页面查看和管理这个日程。"

        return {
            "message": result_message,
            "data": {
                "success": True,
                "schedule": {
                    "title": title,
                    "description": description,
                    "scheduled_time": scheduled_time
                }
            }
        }

    def _parse_time_from_message(self, message: str, today_date: str) -> Dict[str, Any]:
        print(f"[ScheduleSkill] Parsing time from message: {message}")
        
        msg_lower = message.lower()
        scheduled_time = None

        now = datetime.now()
        current_year = now.year
        
        time_patterns = [
            (r'明天\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})', "tomorrow"),
            (r'明天\s*(\d{1,2})\s*点', "tomorrow_hour"),
            (r'明天\s*上午\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})', "tomorrow_morning"),
            (r'明天\s*上午\s*(\d{1,2})\s*点', "tomorrow_morning_hour"),
            (r'明天\s*下午\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})', "tomorrow_afternoon"),
            (r'明天\s*下午\s*(\d{1,2})\s*点', "tomorrow_afternoon_hour"),
            (r'后天\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})', "day_after"),
            (r'后天\s*(\d{1,2})\s*点', "day_after_hour"),
            (r'(\d{1,2})月\s*(\d{1,2})日?\s*(\d{1,2})[点:：]\s*(\d{1,2})', "date"),
            (r'(\d{1,2})月\s*(\d{1,2})日?\s*(\d{1,2})点', "date_hour"),
            (r'今天\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})', "today"),
            (r'今天\s*(\d{1,2})\s*点', "today_hour"),
            (r'下午\s*(\d{1,2})[点:：]?\s*(\d{1,2})?', "afternoon"),
            (r'上午\s*(\d{1,2})[点:：]?\s*(\d{1,2})?', "morning"),
            (r'(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{1,2})', "iso_full"),
            (r'(\d{4})-(\d{1,2})-(\d{1,2})', "iso_date"),
        ]

        for pattern, pattern_type in time_patterns:
            match = re.search(pattern, message)
            if match:
                print(f"[ScheduleSkill] Matched pattern: {pattern_type}")
                try:
                    if pattern_type == "tomorrow":
                        hour = int(match.group(1))
                        minute = int(match.group(2))
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        dt += timedelta(days=1)
                        scheduled_time = dt.isoformat()
                        break
                    elif pattern_type == "tomorrow_hour":
                        hour = int(match.group(1))
                        dt = now.replace(hour=hour, minute=0, second=0)
                        dt += timedelta(days=1)
                        scheduled_time = dt.isoformat()
                        break
                    elif pattern_type == "tomorrow_morning":
                        hour = int(match.group(1))
                        minute = int(match.group(2))
                        if hour > 12:
                            hour = hour
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        dt += timedelta(days=1)
                        scheduled_time = dt.isoformat()
                        break
                    elif pattern_type == "tomorrow_morning_hour":
                        hour = int(match.group(1))
                        if hour > 12:
                            hour = hour
                        dt = now.replace(hour=hour, minute=0, second=0)
                        dt += timedelta(days=1)
                        scheduled_time = dt.isoformat()
                        break
                    elif pattern_type == "tomorrow_afternoon":
                        hour = int(match.group(1))
                        minute = int(match.group(2))
                        if hour < 12:
                            hour += 12
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        dt += timedelta(days=1)
                        scheduled_time = dt.isoformat()
                        break
                    elif pattern_type == "tomorrow_afternoon_hour":
                        hour = int(match.group(1))
                        if hour < 12:
                            hour += 12
                        dt = now.replace(hour=hour, minute=0, second=0)
                        dt += timedelta(days=1)
                        scheduled_time = dt.isoformat()
                        break
                    elif pattern_type == "day_after":
                        hour = int(match.group(1))
                        minute = int(match.group(2))
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        dt += timedelta(days=2)
                        scheduled_time = dt.isoformat()
                        break
                    elif pattern_type == "day_after_hour":
                        hour = int(match.group(1))
                        dt = now.replace(hour=hour, minute=0, second=0)
                        dt += timedelta(days=2)
                        scheduled_time = dt.isoformat()
                        break
                    elif pattern_type == "date":
                        month = int(match.group(1))
                        day = int(match.group(2))
                        hour = int(match.group(3))
                        minute = int(match.group(4))
                        scheduled_time = datetime(current_year, month, day, hour, minute).isoformat()
                        break
                    elif pattern_type == "date_hour":
                        month = int(match.group(1))
                        day = int(match.group(2))
                        hour = int(match.group(3))
                        scheduled_time = datetime(current_year, month, day, hour, 0).isoformat()
                        break
                    elif pattern_type == "today":
                        hour = int(match.group(1))
                        minute = int(match.group(2))
                        scheduled_time = now.replace(hour=hour, minute=minute, second=0).isoformat()
                        break
                    elif pattern_type == "today_hour":
                        hour = int(match.group(1))
                        scheduled_time = now.replace(hour=hour, minute=0, second=0).isoformat()
                        break
                    elif pattern_type == "afternoon":
                        hour = int(match.group(1))
                        minute = int(match.group(2)) if match.lastindex >= 2 and match.group(2) else 0
                        if hour < 12:
                            hour += 12
                        scheduled_time = now.replace(hour=hour, minute=minute, second=0).isoformat()
                        break
                    elif pattern_type == "morning":
                        hour = int(match.group(1))
                        minute = int(match.group(2)) if match.lastindex >= 2 and match.group(2) else 0
                        if hour >= 12:
                            hour = hour - 12
                        scheduled_time = now.replace(hour=hour, minute=minute, second=0).isoformat()
                        break
                    elif pattern_type == "iso_full":
                        year = int(match.group(1))
                        month = int(match.group(2))
                        day = int(match.group(3))
                        hour = int(match.group(4))
                        minute = int(match.group(5))
                        scheduled_time = datetime(year, month, day, hour, minute).isoformat()
                        break
                    elif pattern_type == "iso_date":
                        year = int(match.group(1))
                        month = int(match.group(2))
                        day = int(match.group(3))
                        scheduled_time = datetime(year, month, day, 9, 0).isoformat()
                        break
                except Exception as e:
                    print(f"[ScheduleSkill] Error parsing pattern {pattern_type}: {e}")
                    continue

        if not scheduled_time:
            simple_time_match = re.search(r'(\d{1,2})\s*[点:：]\s*(\d{0,2})', message)
            if simple_time_match:
                hour = int(simple_time_match.group(1))
                minute_str = simple_time_match.group(2) if simple_time_match.lastindex >= 2 else ""
                minute = int(minute_str) if minute_str else 0
                
                if '下午' in msg_lower or '晚上' in msg_lower:
                    if hour < 12:
                        hour += 12
                elif '上午' in msg_lower:
                    if hour >= 12:
                        hour = hour - 12
                
                scheduled_time = now.replace(hour=hour, minute=minute, second=0).isoformat()
                print(f"[ScheduleSkill] Parsed simple time: {scheduled_time}")

        print(f"[ScheduleSkill] Final scheduled_time: {scheduled_time}")
        return {
            "scheduled_time": scheduled_time
        }

    def _parse_with_ai(self, message: str, ai_client, config: Dict, today_date: str, current_time: str) -> Dict[str, Any]:
        try:
            print(f"[ScheduleSkill] Parsing with AI: {message}")
            prompt = SCHEDULE_PROMPT.format(
                message=message,
                today_date=today_date,
                current_time=current_time
            )

            api_config = config.get("ai_api", {})
            model = api_config.get("model", "gpt-3.5-turbo")

            messages = [
                {"role": "system", "content": "你是一个专业的日程安排助手。请根据用户输入提取日程信息，以JSON格式返回结果。"},
                {"role": "user", "content": prompt}
            ]

            response = ai_client.client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.3,
                max_tokens=500
            )

            assistant_response = response.choices[0].message.content
            print(f"[ScheduleSkill] AI response: {assistant_response[:200] if assistant_response else 'None'}...")

            json_match = re.search(r'\{[\s\S]*\}', assistant_response)
            if json_match:
                try:
                    parsed = json.loads(json_match.group())
                    return {
                        "title": parsed.get("title", message[:30] if len(message) > 30 else message),
                        "description": parsed.get("description", message),
                        "scheduled_time": parsed.get("scheduled_time"),
                        "needs_more_info": parsed.get("needs_more_info", False),
                        "missing_fields": parsed.get("missing_fields", []),
                        "follow_up_question": parsed.get("follow_up_question", "请告诉我具体时间？")
                    }
                except json.JSONDecodeError:
                    pass

            return self._parse_simple(message, today_date)

        except Exception as e:
            print(f"[ScheduleSkill] AI parsing failed: {e}")
            return self._parse_simple(message, today_date)

    def _parse_simple(self, message: str, today_date: str) -> Dict[str, Any]:
        print(f"[ScheduleSkill] Simple parsing: {message}")

        msg_lower = message.lower()
        scheduled_time = None
        needs_more_info = True
        missing_fields = ["时间"]
        follow_up_question = "请告诉我这个日程的具体时间？"

        time_patterns = [
            (r'明天\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})', "tomorrow"),
            (r'明天\s*(\d{1,2})\s*点', "tomorrow_hour"),
            (r'后天\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})', "day_after"),
            (r'(\d{1,2})月(\d{1,2})日?\s*(\d{1,2})[点:：]\s*(\d{1,2})', "date"),
            (r'今天\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})', "today"),
            (r'下午\s*(\d{1,2})[点:：]?\s*(\d{1,2})?', "afternoon"),
            (r'上午\s*(\d{1,2})[点:：]?\s*(\d{1,2})?', "morning"),
        ]

        now = datetime.now()
        current_year = now.year

        for pattern, pattern_type in time_patterns:
            match = re.search(pattern, msg_lower)
            if match:
                try:
                    if pattern_type == "tomorrow":
                        hour = int(match.group(1))
                        minute = int(match.group(2))
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        from datetime import timedelta
                        dt += timedelta(days=1)
                        scheduled_time = dt.isoformat()
                        needs_more_info = False
                        missing_fields = []
                    elif pattern_type == "tomorrow_hour":
                        hour = int(match.group(1))
                        from datetime import timedelta
                        dt = now.replace(hour=hour, minute=0, second=0)
                        dt += timedelta(days=1)
                        scheduled_time = dt.isoformat()
                        needs_more_info = False
                        missing_fields = []
                    elif pattern_type == "day_after":
                        hour = int(match.group(1))
                        minute = int(match.group(2))
                        from datetime import timedelta
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        dt += timedelta(days=2)
                        scheduled_time = dt.isoformat()
                        needs_more_info = False
                        missing_fields = []
                    elif pattern_type == "date":
                        month = int(match.group(1))
                        day = int(match.group(2))
                        hour = int(match.group(3))
                        minute = int(match.group(4))
                        dt = datetime(current_year, month, day, hour, minute)
                        scheduled_time = dt.isoformat()
                        needs_more_info = False
                        missing_fields = []
                    elif pattern_type == "today":
                        hour = int(match.group(1))
                        minute = int(match.group(2))
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        scheduled_time = dt.isoformat()
                        needs_more_info = False
                        missing_fields = []
                    elif pattern_type == "afternoon":
                        hour = int(match.group(1))
                        if hour < 12:
                            hour += 12
                        minute = int(match.group(2)) if match.group(2) else 0
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        scheduled_time = dt.isoformat()
                        needs_more_info = False
                        missing_fields = []
                    elif pattern_type == "morning":
                        hour = int(match.group(1))
                        minute = int(match.group(2)) if match.group(2) else 0
                        dt = now.replace(hour=hour, minute=minute, second=0)
                        scheduled_time = dt.isoformat()
                        needs_more_info = False
                        missing_fields = []
                except Exception as e:
                    print(f"[ScheduleSkill] Time parsing error: {e}")
                break

        if "明天" in message and not scheduled_time:
            follow_up_question = "明天几点？请告诉我具体时间，比如 '明天下午3点'。"
        elif "后天" in message and not scheduled_time:
            follow_up_question = "后天几点？请告诉我具体时间。"
        elif not scheduled_time:
            follow_up_question = "请告诉我具体时间，比如 '明天下午3点' 或 '3月15日10:00'。"

        title = message[:30] + "..." if len(message) > 30 else message

        return {
            "title": title,
            "description": message,
            "scheduled_time": scheduled_time,
            "needs_more_info": needs_more_info,
            "missing_fields": missing_fields,
            "follow_up_question": follow_up_question
        }


INSPIRATION_PROMPT = """你是一个灵感记录助手。用户提供了灵感想法，请分析并整理成清晰的记录。

用户输入: {message}

请以JSON格式返回以下信息：
{{
    "title": "简洁的灵感标题",
    "description": "详细的灵感描述",
    "category": "分类（如: 创意、工作、生活、学习等）",
    "tags": ["相关标签列表"]
}}

注意：
1. 标题要简洁，能概括灵感核心
2. 描述要完整，保留用户的原始想法
3. 自动判断合适的分类和标签
4. 确保返回有效的JSON格式"""


class InspirationSkill(BaseSkill):
    def __init__(self, skill_id: str, name: str, description: str):
        super().__init__(skill_id, name, description)
        self.trigger_keywords = [
            "灵感", "想法", "创意", "主意", "突然想到",
            "记录一下", "保存这个", "inspiration", "idea"
        ]

    def can_handle(self, message: str) -> bool:
        for keyword in self.trigger_keywords:
            if keyword.lower() in message.lower():
                return True
        return False

    def execute(self, message: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        print(f"[InspirationSkill] execute called with message: {message}")
        context = context or {}
        storage = context.get("storage")
        ai_client = context.get("ai_client")
        config = context.get("config", {})
        image_paths = context.get("image_paths", [])

        if ai_client and ai_client.is_available():
            parsed_info = self._parse_with_ai(message, ai_client, config)
        else:
            parsed_info = self._parse_simple(message)

        title = parsed_info.get("title", "未命名灵感")
        description = parsed_info.get("description", message)
        category = parsed_info.get("category", "general")
        tags = parsed_info.get("tags", ["灵感"])

        if not title or len(title.strip()) == 0:
            title = message[:30] + "..." if len(message) > 30 else message

        if storage:
            inspiration_item = InspirationItem(
                id="",
                type=ItemType.INSPIRATION.value,
                title=title,
                description=description,
                created_at="",
                updated_at="",
                status=ItemStatus.PENDING.value,
                tags=tags,
                priority=3,
                category=category,
                context="",
                related_items=None,
                image_paths=image_paths if image_paths else None
            )
            storage.save_item(inspiration_item, ItemType.INSPIRATION)
            print(f"[InspirationSkill] Inspiration saved: {title}")

        result_message = f"已成功记录灵感：\n\n💡 标题: {title}"
        if description and description != message:
            result_message += f"\n📝 描述: {description}"
        result_message += f"\n🏷️ 分类: {category}"
        if tags and len(tags) > 0:
            result_message += f"\n标签: {', '.join(tags)}"
        if image_paths and len(image_paths) > 0:
            result_message += f"\n📷 附带图片: {len(image_paths)}张"
        result_message += "\n\n你可以在「💡 灵感记录」页面查看和管理这个灵感。"

        return {
            "message": result_message,
            "data": {
                "success": True,
                "inspiration": {
                    "title": title,
                    "description": description,
                    "category": category,
                    "tags": tags,
                    "image_paths": image_paths
                }
            }
        }

    def _parse_with_ai(self, message: str, ai_client, config: Dict) -> Dict[str, Any]:
        try:
            print(f"[InspirationSkill] Parsing with AI: {message}")
            prompt = INSPIRATION_PROMPT.format(message=message)

            api_config = config.get("ai_api", {})
            model = api_config.get("model", "gpt-3.5-turbo")

            messages = [
                {"role": "system", "content": "你是一个专业的灵感记录助手。请根据用户输入整理灵感信息，以JSON格式返回结果。"},
                {"role": "user", "content": prompt}
            ]

            response = ai_client.client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.5,
                max_tokens=500
            )

            assistant_response = response.choices[0].message.content
            print(f"[InspirationSkill] AI response: {assistant_response[:200] if assistant_response else 'None'}...")

            json_match = re.search(r'\{[\s\S]*\}', assistant_response)
            if json_match:
                try:
                    parsed = json.loads(json_match.group())
                    return {
                        "title": parsed.get("title", message[:30] if len(message) > 30 else message),
                        "description": parsed.get("description", message),
                        "category": parsed.get("category", "general"),
                        "tags": parsed.get("tags", ["灵感"])
                    }
                except json.JSONDecodeError:
                    pass

            return self._parse_simple(message)

        except Exception as e:
            print(f"[InspirationSkill] AI parsing failed: {e}")
            return self._parse_simple(message)

    def _parse_simple(self, message: str) -> Dict[str, Any]:
        print(f"[InspirationSkill] Simple parsing: {message}")

        msg_lower = message.lower()
        category = "general"
        tags = ["灵感"]

        if any(word in msg_lower for word in ["工作", "项目", "任务", "office", "work"]):
            category = "工作"
            tags.append("工作")
        elif any(word in msg_lower for word in ["生活", "日常", "家庭", "life"]):
            category = "生活"
            tags.append("生活")
        elif any(word in msg_lower for word in ["学习", "读书", "课程", "study", "learn"]):
            category = "学习"
            tags.append("学习")
        elif any(word in msg_lower for word in ["创意", "设计", "艺术", "creative", "design"]):
            category = "创意"
            tags.append("创意")

        title = message[:30] + "..." if len(message) > 30 else message

        return {
            "title": title,
            "description": message,
            "category": category,
            "tags": tags
        }


VIDEO_INFO_PROMPT = """你是一个视频信息分析助手。用户提供了视频链接，请分析并提取视频的关键信息。

视频链接: {url}
视频平台: {platform}

请以JSON格式返回以下信息：
{{
    "title": "视频标题",
    "description": "视频简介或描述",
    "author": "作者/UP主名称（如可识别）",
    "duration": "时长（如可识别）",
    "category": "视频分类/主题"
}}

注意：
1. 从URL和平台信息推断视频标题和内容
2. 对于B站视频，BV号或av号可以帮助识别
3. 对于YouTube视频，视频ID可以帮助识别
4. 如果无法确定具体信息，请根据URL给出合理的推断
5. 确保返回有效的JSON格式"""


class VideoInfoSkill(BaseSkill):
    def __init__(self, skill_id: str, name: str, description: str):
        super().__init__(skill_id, name, description)
        self.trigger_keywords = [
            "视频信息", "查询视频", "视频标题", "解析视频",
            "这个视频", "看看这个", "视频链接"
        ]
        self.video_fetcher = VideoFetcher()
        self._url_pattern = re.compile(
            r'https?://[^\s<>\"\'\,\)\]]+|www\.[^\s<>\"\'\,\)\]]+|b23\.tv/[a-zA-Z0-9]+|youtu\.be/[a-zA-Z0-9_-]+',
            re.IGNORECASE
        )

    def can_handle(self, message: str) -> bool:
        urls = self._extract_urls(message)
        if urls:
            for url in urls:
                platform = self._detect_platform(url)
                if platform != "未知":
                    return True
        
        for keyword in self.trigger_keywords:
            if keyword.lower() in message.lower():
                return True
        
        return False

    def _extract_urls(self, message: str) -> List[str]:
        print(f"[VideoInfoSkill] Extracting URLs from message: {message}")
        
        urls = self._url_pattern.findall(message)
        
        result = []
        for url in urls:
            url = url.strip().rstrip('.,;:!?)("\'')
            if not url.startswith("http"):
                if url.startswith("www."):
                    url = "https://" + url
                elif "b23.tv" in url or "youtu.be" in url:
                    url = "https://" + url
            
            if url.startswith("http"):
                result.append(url)
        
        print(f"[VideoInfoSkill] Found URLs: {result}")
        return result

    def _detect_platform(self, url: str) -> str:
        url_lower = url.lower()
        
        if "bilibili.com" in url_lower or "b23.tv" in url_lower:
            return "哔哩哔哩"
        elif "youtube.com" in url_lower or "youtu.be" in url_lower:
            return "YouTube"
        elif "douyin.com" in url_lower or "iesdouyin.com" in url_lower:
            return "抖音"
        else:
            return "未知"

    def execute(self, message: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        print(f"[VideoInfoSkill] execute called with message: {message}")
        context = context or {}
        ai_client = context.get("ai_client")
        config = context.get("config", {})
        
        urls = self._extract_urls(message)
        
        if not urls:
            return {
                "message": "未检测到视频链接，请提供有效的视频链接。支持的平台：哔哩哔哩、YouTube、抖音。",
                "data": {"success": False}
            }

        video_infos = []
        
        for url in urls:
            platform = self._detect_platform(url)
            print(f"[VideoInfoSkill] Processing URL: {url}, platform: {platform}")
            
            if platform == "未知":
                continue
            
            video_data = self._get_video_info(url, platform, ai_client, config)
            video_infos.append({
                "url": url,
                "platform": platform,
                **video_data
            })

        if not video_infos:
            return {
                "message": "未识别到支持的视频平台链接。目前支持：哔哩哔哩、YouTube、抖音。",
                "data": {"success": False}
            }

        result_message = "📺 查询到的视频信息：\n\n"
        
        for i, info in enumerate(video_infos, 1):
            result_message += f"{'='*40}\n"
            result_message += f"视频 {i}: {info['platform']}\n\n"
            result_message += f"📌 标题: {info.get('title', '未知')}\n"
            if info.get('author'):
                result_message += f"👤 作者: {info['author']}\n"
            if info.get('description'):
                result_message += f"📝 简介: {info['description'][:100]}{'...' if len(info.get('description', '')) > 100 else ''}\n"
            if info.get('duration'):
                result_message += f"⏱️ 时长: {info['duration']}\n"
            if info.get('category'):
                result_message += f"🏷️ 分类: {info['category']}\n"
            result_message += f"🔗 链接: {info['url']}\n\n"

        result_message += "💡 提示：如果你想保存这些视频到稍后观看列表，可以直接发送视频链接，我会自动保存。"

        return {
            "message": result_message,
            "data": {
                "success": True,
                "videos": video_infos,
                "count": len(video_infos)
            }
        }

    def _get_video_info(self, url: str, platform: str, ai_client, config: Dict) -> Dict[str, Any]:
        default_info = {
            "title": f"{platform}视频",
            "description": f"来自{platform}的视频链接",
            "author": "",
            "duration": "",
            "category": "视频"
        }

        try:
            from .web_extractor import extract_video_info, web_extractor
            
            print(f"[VideoInfoSkill] Trying web extraction for: {url}")
            web_data = extract_video_info(url)
            
            if web_data.get("success"):
                print(f"[VideoInfoSkill] Web extraction successful: {web_data.get('title')}")
                return {
                    "title": web_data.get("title") or default_info["title"],
                    "description": web_data.get("description") or default_info["description"],
                    "author": web_data.get("author") or default_info["author"],
                    "duration": "",
                    "category": "视频"
                }
            else:
                print("[VideoInfoSkill] Web extraction success=False, checking for usable data...")
                title = web_data.get("title", "")
                if title and len(title) > 3 and title != default_info["title"]:
                    print(f"[VideoInfoSkill] Using partial web data with title: {title}")
                    return {
                        "title": title,
                        "description": web_data.get("description") or default_info["description"],
                        "author": web_data.get("author") or default_info["author"],
                        "duration": "",
                        "category": "视频"
                    }
        except ImportError:
            pass
        except Exception as e:
            print(f"[VideoInfoSkill] Web extraction error: {e}")
            import traceback
            traceback.print_exc()

        if ai_client and ai_client.is_available():
            return self._get_info_from_ai(url, platform, ai_client, config)

        video_info = self.video_fetcher.fetch_video_info(url)
        if video_info:
            return {
                "title": video_info.title or default_info["title"],
                "description": video_info.description or default_info["description"],
                "author": video_info.author or default_info["author"],
                "duration": video_info.duration or "",
                "category": "视频"
            }

        return default_info

    def _get_info_from_ai(self, url: str, platform: str, ai_client, config: Dict) -> Dict[str, Any]:
        try:
            print(f"[VideoInfoSkill] Getting info from AI for: {url}")
            prompt = VIDEO_INFO_PROMPT.format(url=url, platform=platform)

            api_config = config.get("ai_api", {})
            model = api_config.get("model", "gpt-3.5-turbo")

            messages = [
                {"role": "system", "content": "你是一个专业的视频信息分析助手。请根据用户提供的视频链接和平台信息，分析并提取视频的关键信息。以JSON格式返回结果。"},
                {"role": "user", "content": prompt}
            ]

            response = ai_client.client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.3,
                max_tokens=500
            )

            assistant_response = response.choices[0].message.content
            print(f"[VideoInfoSkill] AI response: {assistant_response[:200] if assistant_response else 'None'}...")

            json_match = re.search(r'\{[\s\S]*\}', assistant_response)
            if json_match:
                try:
                    parsed = json.loads(json_match.group())
                    return {
                        "title": parsed.get("title", f"{platform}视频"),
                        "description": parsed.get("description", f"来自{platform}的视频"),
                        "author": parsed.get("author", ""),
                        "duration": parsed.get("duration", ""),
                        "category": parsed.get("category", "视频")
                    }
                except json.JSONDecodeError:
                    pass

        except Exception as e:
            print(f"[VideoInfoSkill] AI获取视频信息失败: {e}")

        return {
            "title": f"{platform}视频",
            "description": f"来自{platform}的视频链接: {url}",
            "author": "",
            "duration": "",
            "category": "视频"
        }


class SkillManager:
    def __init__(self, storage: StorageManager, skills_dir: str = None):
        self.storage = storage
        self.skills_dir = skills_dir or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "skills"
        )
        self._registered_skills: Dict[str, BaseSkill] = {}
        self._ensure_skills_dir()
        self._load_builtin_skills()
        self._load_skills_from_storage()

    def _ensure_skills_dir(self):
        if not os.path.exists(self.skills_dir):
            os.makedirs(self.skills_dir)

    def _load_builtin_skills(self):
        existing_skills = self.storage.get_all_skills()
        skill_ids = [s.get("id") for s in existing_skills]
        
        if "video_link" not in skill_ids:
            video_skill = VideoLinkSkill(
                "video_link",
                "视频链接处理",
                "自动识别视频链接并添加到稍后观看列表。支持哔哩哔哩、YouTube、抖音等平台。"
            )
            self._registered_skills["video_link"] = video_skill
            
            skill_item = SkillItem(
                id="video_link",
                type=ItemType.SKILL.value,
                title="视频链接处理",
                description="自动识别视频链接并添加到稍后观看列表。支持哔哩哔哩、YouTube、抖音等平台。",
                created_at="",
                updated_at="",
                status=ItemStatus.PENDING.value,
                tags=["skill", "builtin", "video"],
                priority=3,
                file_path="",
                version="1.0.0",
                author="System",
                is_enabled=True,
                usage_count=0,
                trigger_keywords=video_skill.trigger_keywords,
                skill_type="builtin"
            )
            self.storage.save_skill(skill_item)
        else:
            for skill_data in existing_skills:
                if skill_data.get("id") == "video_link" and skill_data.get("is_enabled", True):
                    video_skill = VideoLinkSkill(
                        "video_link",
                        skill_data.get("title", "视频链接处理"),
                        skill_data.get("description", "")
                    )
                    video_skill.is_enabled = skill_data.get("is_enabled", True)
                    video_skill.trigger_keywords = skill_data.get("trigger_keywords", [])
                    self._registered_skills["video_link"] = video_skill
        
        if "schedule" not in skill_ids:
            schedule_skill = ScheduleSkill(
                "schedule",
                "日程安排",
                "智能日程安排助手。通过对话询问时间细节，自动添加到日程安排页面。支持自然语言时间解析。"
            )
            self._registered_skills["schedule"] = schedule_skill
            
            skill_item = SkillItem(
                id="schedule",
                type=ItemType.SKILL.value,
                title="日程安排",
                description="智能日程安排助手。通过对话询问时间细节，自动添加到日程安排页面。支持自然语言时间解析。",
                created_at="",
                updated_at="",
                status=ItemStatus.PENDING.value,
                tags=["skill", "builtin", "schedule"],
                priority=3,
                file_path="",
                version="1.0.0",
                author="System",
                is_enabled=True,
                usage_count=0,
                trigger_keywords=schedule_skill.trigger_keywords,
                skill_type="builtin"
            )
            self.storage.save_skill(skill_item)
        else:
            for skill_data in existing_skills:
                if skill_data.get("id") == "schedule" and skill_data.get("is_enabled", True):
                    schedule_skill = ScheduleSkill(
                        "schedule",
                        skill_data.get("title", "日程安排"),
                        skill_data.get("description", "")
                    )
                    schedule_skill.is_enabled = skill_data.get("is_enabled", True)
                    schedule_skill.trigger_keywords = skill_data.get("trigger_keywords", [])
                    self._registered_skills["schedule"] = schedule_skill
        
        if "inspiration" not in skill_ids:
            inspiration_skill = InspirationSkill(
                "inspiration",
                "灵感记录",
                "智能灵感记录助手。读取并保存你的灵感想法。支持上传图片并保存灵感图片。"
            )
            self._registered_skills["inspiration"] = inspiration_skill
            
            skill_item = SkillItem(
                id="inspiration",
                type=ItemType.SKILL.value,
                title="灵感记录",
                description="智能灵感记录助手。读取并保存你的灵感想法。支持上传图片并保存灵感图片。",
                created_at="",
                updated_at="",
                status=ItemStatus.PENDING.value,
                tags=["skill", "builtin", "inspiration"],
                priority=3,
                file_path="",
                version="1.0.0",
                author="System",
                is_enabled=True,
                usage_count=0,
                trigger_keywords=inspiration_skill.trigger_keywords,
                skill_type="builtin"
            )
            self.storage.save_skill(skill_item)
        else:
            for skill_data in existing_skills:
                if skill_data.get("id") == "inspiration" and skill_data.get("is_enabled", True):
                    inspiration_skill = InspirationSkill(
                        "inspiration",
                        skill_data.get("title", "灵感记录"),
                        skill_data.get("description", "")
                    )
                    inspiration_skill.is_enabled = skill_data.get("is_enabled", True)
                    inspiration_skill.trigger_keywords = skill_data.get("trigger_keywords", [])
                    self._registered_skills["inspiration"] = inspiration_skill
        
        if "video_info" not in skill_ids:
            video_info_skill = VideoInfoSkill(
                "video_info",
                "视频信息查询",
                "视频链接解析助手。给出视频链接，自动查询并显示视频标题、作者、简介等信息。"
            )
            self._registered_skills["video_info"] = video_info_skill
            
            skill_item = SkillItem(
                id="video_info",
                type=ItemType.SKILL.value,
                title="视频信息查询",
                description="视频链接解析助手。给出视频链接，自动查询并显示视频标题、作者、简介等信息。",
                created_at="",
                updated_at="",
                status=ItemStatus.PENDING.value,
                tags=["skill", "builtin", "video"],
                priority=3,
                file_path="",
                version="1.0.0",
                author="System",
                is_enabled=True,
                usage_count=0,
                trigger_keywords=video_info_skill.trigger_keywords,
                skill_type="builtin"
            )
            self.storage.save_skill(skill_item)
        else:
            for skill_data in existing_skills:
                if skill_data.get("id") == "video_info" and skill_data.get("is_enabled", True):
                    video_info_skill = VideoInfoSkill(
                        "video_info",
                        skill_data.get("title", "视频信息查询"),
                        skill_data.get("description", "")
                    )
                    video_info_skill.is_enabled = skill_data.get("is_enabled", True)
                    video_info_skill.trigger_keywords = skill_data.get("trigger_keywords", [])
                    self._registered_skills["video_info"] = video_info_skill

    def _load_skills_from_storage(self):
        skills_data = self.storage.get_all_skills()
        for skill_data in skills_data:
            if skill_data.get("is_enabled", True):
                self._register_skill_from_data(skill_data)

    def _register_skill_from_data(self, skill_data: Dict[str, Any]):
        skill_id = skill_data.get("id", "")
        name = skill_data.get("title", "Unknown Skill")
        description = skill_data.get("description", "")
        file_path = skill_data.get("file_path", "")
        trigger_keywords = skill_data.get("trigger_keywords", [])

        if file_path and os.path.exists(file_path):
            skill = self._load_skill_from_file(skill_id, name, description, file_path)
            if skill:
                skill.trigger_keywords = trigger_keywords
                self._registered_skills[skill_id] = skill
        else:
            pass

    def _load_skill_from_file(self, skill_id: str, name: str, description: str, file_path: str) -> Optional[BaseSkill]:
        try:
            spec = importlib.util.spec_from_file_location(f"skill_{skill_id}", file_path)
            if spec is None:
                return None
            
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if isinstance(attr, type) and issubclass(attr, BaseSkill) and attr != BaseSkill:
                    skill_instance = attr(skill_id, name, description)
                    return skill_instance

            return None
        except Exception as e:
            print(f"[SkillManager] Error loading skill from {file_path}: {e}")
            return None

    def register_skill(self, skill: BaseSkill) -> bool:
        if skill.skill_id in self._registered_skills:
            return False
        
        self._registered_skills[skill.skill_id] = skill
        
        skill_item = SkillItem(
            id=skill.skill_id,
            type=ItemType.SKILL.value,
            title=skill.name,
            description=skill.description,
            created_at="",
            updated_at="",
            status=ItemStatus.PENDING.value,
            tags=["skill"],
            priority=3,
            file_path="",
            version="1.0.0",
            author="System",
            is_enabled=skill.is_enabled,
            usage_count=0,
            trigger_keywords=skill.trigger_keywords,
            skill_type="builtin"
        )
        self.storage.save_skill(skill_item)
        
        return True

    def get_skill(self, skill_id: str) -> Optional[BaseSkill]:
        return self._registered_skills.get(skill_id)

    def get_all_skills(self) -> List[Dict[str, Any]]:
        skills_info = []
        for skill_id, skill in self._registered_skills.items():
            info = skill.get_info()
            skill_data = self.storage.get_skill_by_id(skill_id)
            if skill_data:
                info["usage_count"] = skill_data.get("usage_count", 0)
                info["last_used_at"] = skill_data.get("last_used_at")
                info["created_at"] = skill_data.get("created_at")
            skills_info.append(info)
        return skills_info

    def find_matching_skill(self, message: str) -> Optional[BaseSkill]:
        for skill_id, skill in self._registered_skills.items():
            if skill.is_enabled and skill.can_handle(message):
                return skill
        return None

    def execute_skill(self, skill_id: str, message: str, context: Dict[str, Any] = None) -> SkillResult:
        skill = self._registered_skills.get(skill_id)
        if not skill:
            return SkillResult(False, f"Skill not found: {skill_id}")
        
        if not skill.is_enabled:
            return SkillResult(False, f"Skill is disabled: {skill_id}")

        try:
            result = skill.execute(message, context or {})
            self.storage.update_skill_usage(skill_id)
            return SkillResult(True, result.get("message", ""), result.get("data", {}))
        except Exception as e:
            return SkillResult(False, f"Skill execution error: {str(e)}")

    def execute_matching_skill(self, message: str, context: Dict[str, Any] = None) -> Optional[SkillResult]:
        skill = self.find_matching_skill(message)
        if skill:
            return self.execute_skill(skill.skill_id, message, context)
        return None

    def toggle_skill(self, skill_id: str) -> Optional[bool]:
        skill = self._registered_skills.get(skill_id)
        if skill:
            skill.is_enabled = not skill.is_enabled
            self.storage.toggle_skill(skill_id)
            return skill.is_enabled
        return None

    def remove_skill(self, skill_id: str) -> bool:
        if skill_id in self._registered_skills:
            del self._registered_skills[skill_id]
            self.storage.delete_skill(skill_id)
            return True
        return False

    def get_most_used_skills(self, limit: int = 5) -> List[Dict[str, Any]]:
        skills_data = self.storage.get_most_used_skills(limit)
        result = []
        for skill_data in skills_data:
            skill_id = skill_data.get("id", "")
            skill = self._registered_skills.get(skill_id)
            if skill:
                info = skill.get_info()
                info["usage_count"] = skill_data.get("usage_count", 0)
                info["last_used_at"] = skill_data.get("last_used_at")
                result.append(info)
        return result
