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
    VideoItem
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
            
            if not web_extractor._mcp_available:
                print("[VideoLinkSkill] Web extractor not available, skipping")
                return None
            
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
                print("[VideoLinkSkill] Web extraction returned success=False")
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
