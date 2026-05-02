import re
import urllib.parse
from typing import Dict, Optional, Any
from dataclasses import dataclass


@dataclass
class VideoInfo:
    title: str
    description: str
    url: str
    platform: str
    video_id: str = ""
    thumbnail: str = ""
    duration: str = ""
    author: str = ""
    view_count: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "description": self.description,
            "url": self.url,
            "platform": self.platform,
            "video_id": self.video_id,
            "thumbnail": self.thumbnail,
            "duration": self.duration,
            "author": self.author,
            "view_count": self.view_count
        }


class VideoPlatform(enumerate):
    BILIBILI = "哔哩哔哩"
    YOUTUBE = "YouTube"
    DOUYIN = "抖音"
    UNKNOWN = "未知"


class VideoFetcher:
    def __init__(self):
        self._platform_patterns = {
            "bilibili": [
                r"bilibili\.com/video/(av\d+|BV[a-zA-Z0-9]+)",
                r"b23\.tv/[a-zA-Z0-9]+"
            ],
            "youtube": [
                r"youtube\.com/watch\?v=([a-zA-Z0-9_-]+)",
                r"youtu\.be/([a-zA-Z0-9_-]+)"
            ],
            "douyin": [
                r"douyin\.com/video/(\d+)",
                r"iesdouyin\.com/share/video/(\d+)"
            ]
        }

    def detect_platform(self, url: str) -> tuple[str, str]:
        url_lower = url.lower()
        
        for platform, patterns in self._platform_patterns.items():
            for pattern in patterns:
                match = re.search(pattern, url_lower)
                if match:
                    video_id = match.group(1) if match.groups() else ""
                    platform_name = {
                        "bilibili": "哔哩哔哩",
                        "youtube": "YouTube",
                        "douyin": "抖音"
                    }.get(platform, "未知")
                    return platform_name, video_id
        
        return "未知", ""

    def extract_video_id(self, url: str, platform: str) -> str:
        platform = platform.lower()
        
        if platform == "bilibili" or platform == "哔哩哔哩":
            bv_match = re.search(r"BV[a-zA-Z0-9]+", url)
            if bv_match:
                return bv_match.group()
            av_match = re.search(r"av(\d+)", url)
            if av_match:
                return av_match.group()
        
        elif platform == "youtube":
            patterns = [
                r"youtube\.com/watch\?v=([a-zA-Z0-9_-]+)",
                r"youtu\.be/([a-zA-Z0-9_-]+)",
                r"youtube\.com/embed/([a-zA-Z0-9_-]+)"
            ]
            for pattern in patterns:
                match = re.search(pattern, url)
                if match:
                    return match.group(1)
        
        elif platform == "douyin" or platform == "抖音":
            video_id_match = re.search(r"video/(\d+)", url)
            if video_id_match:
                return video_id_match.group(1)
        
        return ""

    async def fetch_video_info_async(self, url: str) -> Optional[VideoInfo]:
        return self.fetch_video_info(url)

    def fetch_video_info(self, url: str) -> Optional[VideoInfo]:
        platform, detected_id = self.detect_platform(url)
        
        if platform == "未知":
            return VideoInfo(
                title="未知视频",
                description="无法识别视频平台",
                url=url,
                platform="未知",
                video_id=""
            )
        
        video_id = detected_id or self.extract_video_id(url, platform)
        
        if platform == "哔哩哔哩":
            return self._fetch_bilibili_info(url, video_id)
        elif platform == "YouTube":
            return self._fetch_youtube_info(url, video_id)
        elif platform == "抖音":
            return self._fetch_douyin_info(url, video_id)
        else:
            return VideoInfo(
                title=f"{platform}视频",
                description=f"来自{platform}的视频",
                url=url,
                platform=platform,
                video_id=video_id
            )

    def _fetch_bilibili_info(self, url: str, video_id: str) -> VideoInfo:
        title = f"B站视频 {video_id}" if video_id else "B站视频"
        description = "这是一个来自哔哩哔哩的视频。由于API限制，需要手动获取详细信息。"
        
        if video_id.startswith("BV"):
            title = f"B站视频: {video_id}"
        elif video_id.startswith("av"):
            title = f"B站视频: {video_id}"
        
        return VideoInfo(
            title=title,
            description=description,
            url=url,
            platform="哔哩哔哩",
            video_id=video_id
        )

    def _fetch_youtube_info(self, url: str, video_id: str) -> VideoInfo:
        title = f"YouTube视频"
        if video_id:
            title = f"YouTube视频: {video_id}"
        
        return VideoInfo(
            title=title,
            description="这是一个来自YouTube的视频。由于API限制，需要手动获取详细信息。",
            url=url,
            platform="YouTube",
            video_id=video_id
        )

    def _fetch_douyin_info(self, url: str, video_id: str) -> VideoInfo:
        title = f"抖音视频"
        if video_id:
            title = f"抖音视频: {video_id}"
        
        return VideoInfo(
            title=title,
            description="这是一个来自抖音的视频。由于API限制，需要手动获取详细信息。",
            url=url,
            platform="抖音",
            video_id=video_id
        )

    def generate_fetch_prompt(self, url: str, platform: str) -> str:
        platform_guide = {
            "哔哩哔哩": """
对于B站视频，你可以从以下方式获取信息：
1. 视频ID通常以BV或av开头，如BV1xx411c7mD或av123456
2. 可以通过分析页面标题和meta标签获取信息
3. 请提取视频的标题、作者、简介等关键信息
""",
            "YouTube": """
对于YouTube视频：
1. 视频ID是URL中的v参数，如dQw4w9WgXcQ
2. 可以通过oEmbed API获取信息: https://www.youtube.com/oembed?url={url}
3. 请提取视频的标题、作者、简介等关键信息
""",
            "抖音": """
对于抖音视频：
1. 视频ID通常是一串数字
2. 注意抖音链接可能有重定向，需要获取真实视频页面
3. 请提取视频的标题、作者等关键信息
"""
        }

        guide = platform_guide.get(platform, "")
        
        return f"""请分析以下视频链接并提取信息：

视频链接: {url}
平台: {platform}

{guide}

请以JSON格式返回以下信息：
{{
    "title": "视频标题",
    "description": "视频简介",
    "author": "作者名称",
    "duration": "视频时长(如可用)",
    "thumbnail": "缩略图URL(如可用)"
}}

如果无法获取详细信息，请根据URL和平台给出合理的默认值。"""


video_fetcher = VideoFetcher()


def get_video_info(url: str) -> Optional[VideoInfo]:
    return video_fetcher.fetch_video_info(url)


def detect_video_platform(url: str) -> tuple[str, str]:
    return video_fetcher.detect_platform(url)
