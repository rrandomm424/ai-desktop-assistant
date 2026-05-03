import re
import time
import json
from typing import Dict, Optional, Any, List, Callable
from dataclasses import dataclass

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

try:
    from bs4 import BeautifulSoup
    BEAUTIFULSOUP_AVAILABLE = True
except ImportError:
    BEAUTIFULSOUP_AVAILABLE = False


@dataclass
class WebPageContent:
    url: str
    title: str
    description: str
    author: str
    keywords: List[str]
    raw_content: str
    platform: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "description": self.description,
            "author": self.author,
            "keywords": self.keywords,
            "raw_content": self.raw_content,
            "platform": self.platform
        }


class WebExtractor:
    def __init__(self):
        self._mcp_available = False
        self._run_mcp_func: Optional[Callable] = None
        self._requests_available = REQUESTS_AVAILABLE
        self._bs4_available = BEAUTIFULSOUP_AVAILABLE
        
        self._user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        self._headers = {
            "User-Agent": self._user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        
    def set_mcp_runner(self, run_mcp_func: Callable):
        self._run_mcp_func = run_mcp_func
        self._mcp_available = True
    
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

    def _extract_bvid_or_aid(self, url: str) -> Optional[Dict[str, str]]:
        bv_match = re.search(r'(BV[a-zA-Z0-9]+)', url)
        if bv_match:
            return {"type": "bvid", "id": bv_match.group(1)}
        
        av_match = re.search(r'av(\d+)', url, re.IGNORECASE)
        if av_match:
            return {"type": "aid", "id": av_match.group(1)}
        
        return None

    def _fetch_bilibili_api(self, video_id: Dict[str, str]) -> Optional[Dict[str, Any]]:
        if not self._requests_available:
            return None
        
        try:
            if video_id["type"] == "bvid":
                api_url = f"https://api.bilibili.com/x/web-interface/view?bvid={video_id['id']}"
            else:
                api_url = f"https://api.bilibili.com/x/web-interface/view?aid={video_id['id']}"
            
            print(f"[WebExtractor] Fetching Bilibili API: {api_url}")
            
            response = requests.get(
                api_url,
                headers={
                    "User-Agent": self._user_agent,
                    "Accept": "application/json",
                    "Referer": "https://www.bilibili.com/"
                },
                timeout=10
            )
            response.raise_for_status()
            
            data = response.json()
            print(f"[WebExtractor] Bilibili API response code: {data.get('code')}")
            
            if data.get("code") == 0:
                video_data = data.get("data", {})
                owner = video_data.get("owner", {})
                return {
                    "title": video_data.get("title", ""),
                    "description": video_data.get("desc", ""),
                    "author": owner.get("name", ""),
                    "duration": video_data.get("duration", 0),
                    "pic": video_data.get("pic", ""),
                    "success": True
                }
        except Exception as e:
            print(f"[WebExtractor] Bilibili API error: {e}")
        
        return None
    
    def _extract_from_snapshot(self, snapshot: Any, url: str) -> WebPageContent:
        title = ""
        description = ""
        author = ""
        keywords = []
        raw_content = ""
        
        platform = self._detect_platform(url)
        
        try:
            if isinstance(snapshot, dict):
                elements = snapshot.get("elements", [])
                raw_content = str(snapshot)
                
                for element in elements:
                    elem_type = element.get("type", "")
                    text = element.get("text", "")
                    attributes = element.get("attributes", {})
                    
                    if elem_type == "documentTitle":
                        title = text
                    
                    if elem_type == "meta":
                        name = attributes.get("name", "").lower()
                        content = attributes.get("content", "")
                        property_attr = attributes.get("property", "").lower()
                        
                        if name == "description" or property_attr == "og:description":
                            if not description or len(content) > len(description):
                                description = content
                        
                        if name == "author" or property_attr == "article:author":
                            author = content
                        
                        if name == "keywords":
                            keywords = [k.strip() for k in content.split(",") if k.strip()]
                    
                    if elem_type == "heading" and text:
                        if not title or len(text) > len(title):
                            title = text
                
                if platform == "哔哩哔哩":
                    title, description, author = self._parse_bilibili_snapshot(elements, title, description, author)
                elif platform == "YouTube":
                    title, description, author = self._parse_youtube_snapshot(elements, title, description, author)
                elif platform == "抖音":
                    title, description, author = self._parse_douyin_snapshot(elements, title, description, author)
                    
        except Exception as e:
            print(f"[WebExtractor] Error parsing snapshot: {e}")
        
        if not title:
            title = f"{platform}页面" if platform else "网页"
        
        return WebPageContent(
            url=url,
            title=title,
            description=description,
            author=author,
            keywords=keywords,
            raw_content=raw_content,
            platform=platform
        )
    
    def _parse_bilibili_snapshot(self, elements: List[Dict], current_title: str, current_desc: str, current_author: str) -> tuple:
        title = current_title
        description = current_desc
        author = current_author
        
        for element in elements:
            text = element.get("text", "")
            attributes = element.get("attributes", {})
            class_name = attributes.get("class", "")
            
            if class_name and "video-title" in class_name.lower():
                if text and len(text) > 1:
                    title = text
            
            if class_name and "username" in class_name.lower() or "up-name" in class_name.lower():
                if text and not author:
                    author = text
            
            if class_name and "desc" in class_name.lower() and "info" in class_name.lower():
                if text and not description:
                    description = text
        
        return title, description, author
    
    def _parse_youtube_snapshot(self, elements: List[Dict], current_title: str, current_desc: str, current_author: str) -> tuple:
        title = current_title
        description = current_desc
        author = current_author
        
        for element in elements:
            text = element.get("text", "")
            attributes = element.get("attributes", {})
            class_name = attributes.get("class", "")
            
            if class_name and "title" in class_name.lower() and "ytd-video" in class_name.lower():
                if text and len(text) > 1:
                    title = text
            
            if class_name and "owner-name" in class_name.lower() or "channel-name" in class_name.lower():
                if text and not author:
                    author = text
        
        return title, description, author
    
    def _parse_douyin_snapshot(self, elements: List[Dict], current_title: str, current_desc: str, current_author: str) -> tuple:
        title = current_title
        description = current_desc
        author = current_author
        
        for element in elements:
            text = element.get("text", "")
            attributes = element.get("attributes", {})
            class_name = attributes.get("class", "")
            
            if class_name and "nickname" in class_name.lower() or "author" in class_name.lower():
                if text and not author:
                    author = text
            
            if class_name and "desc" in class_name.lower() or "caption" in class_name.lower():
                if text and not description:
                    description = text
        
        return title, description, author
    
    def _extract_with_requests(self, url: str) -> Optional[WebPageContent]:
        if not self._requests_available:
            print("[WebExtractor] requests library not available")
            return None
        
        platform = self._detect_platform(url)
        print(f"[WebExtractor] Platform detected: {platform}")
        
        if platform == "哔哩哔哩":
            video_id = self._extract_bvid_or_aid(url)
            if video_id:
                print(f"[WebExtractor] Found Bilibili video ID: {video_id}")
                api_data = self._fetch_bilibili_api(video_id)
                if api_data and api_data.get("success"):
                    print(f"[WebExtractor] Bilibili API success - title: {api_data.get('title')}")
                    return WebPageContent(
                        url=url,
                        title=api_data.get("title", "哔哩哔哩视频"),
                        description=api_data.get("description", ""),
                        author=api_data.get("author", ""),
                        keywords=[],
                        raw_content=json.dumps(api_data, ensure_ascii=False),
                        platform="哔哩哔哩"
                    )
        
        if not self._bs4_available:
            print("[WebExtractor] beautifulsoup4 library not available")
            return None
        
        try:
            print(f"[WebExtractor] Fetching with requests: {url}")
            
            response = requests.get(
                url, 
                headers=self._headers, 
                timeout=15,
                allow_redirects=True
            )
            response.raise_for_status()
            response.encoding = "utf-8"
            
            soup = BeautifulSoup(response.text, "html.parser")
            
            title = ""
            description = ""
            author = ""
            keywords = []
            
            title_tag = soup.find("title")
            if title_tag:
                title = title_tag.get_text(strip=True)
            
            meta_tags = soup.find_all("meta")
            for meta in meta_tags:
                name = meta.get("name", "").lower()
                property_attr = meta.get("property", "").lower()
                content = meta.get("content", "")
                
                if not content:
                    continue
                
                if name == "description" or property_attr == "og:description":
                    if not description or len(content) > len(description):
                        description = content
                
                if name == "author" or property_attr == "article:author" or property_attr == "og:site_name":
                    if not author:
                        author = content
                
                if name == "keywords":
                    keywords = [k.strip() for k in content.split(",") if k.strip()]
                
                if property_attr == "og:title" or name == "twitter:title":
                    if not title or len(content) > len(title):
                        title = content
                
                if property_attr == "og:description" or name == "twitter:description":
                    if not description or len(content) > len(description):
                        description = content
            
            if platform == "哔哩哔哩":
                title, description, author = self._parse_bilibili_html(soup, title, description, author)
            elif platform == "YouTube":
                title, description, author = self._parse_youtube_html(soup, title, description, author)
            
            if not title:
                title = f"{platform}视频" if platform != "未知" else "视频"
            
            print(f"[WebExtractor] Requests extraction - title: {title}")
            print(f"[WebExtractor] Requests extraction - author: {author}")
            print(f"[WebExtractor] Requests extraction - description: {description[:100] if description else 'None'}...")
            
            return WebPageContent(
                url=url,
                title=title,
                description=description,
                author=author,
                keywords=keywords,
                raw_content=response.text[:5000],
                platform=platform
            )
            
        except Exception as e:
            print(f"[WebExtractor] Error fetching with requests: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _parse_bilibili_html(self, soup: BeautifulSoup, current_title: str, current_desc: str, current_author: str) -> tuple:
        title = current_title
        description = current_desc
        author = current_author
        
        try:
            video_info = soup.find("script", type="application/ld+json")
            if video_info:
                try:
                    data = json.loads(video_info.string)
                    if isinstance(data, dict):
                        if data.get("name"):
                            title = data.get("name")
                        if data.get("description"):
                            description = data.get("description")
                        if data.get("author") and isinstance(data.get("author"), dict):
                            author = data.get("author", {}).get("name", "")
                except json.JSONDecodeError:
                    pass
            
            initial_state = soup.find("script", string=re.compile(r"window.__INITIAL_STATE__"))
            if initial_state:
                try:
                    match = re.search(r"window.__INITIAL_STATE__\s*=\s*({.*?});", initial_state.string, re.DOTALL)
                    if match:
                        state_data = json.loads(match.group(1))
                        video_data = state_data.get("videoData", {})
                        if video_data.get("title"):
                            title = video_data.get("title")
                        if video_data.get("desc"):
                            description = video_data.get("desc")
                        owner = video_data.get("owner", {})
                        if owner.get("name"):
                            author = owner.get("name")
                except (json.JSONDecodeError, AttributeError):
                    pass
            
            author_selectors = [
                ".username", ".up-name", "#v_upinfo .uname",
                "[class*='username']", "[class*='up-name']"
            ]
            for selector in author_selectors:
                elem = soup.select_one(selector)
                if elem and elem.get_text(strip=True):
                    author = elem.get_text(strip=True)
                    break
            
        except Exception as e:
            print(f"[WebExtractor] Error parsing Bilibili HTML: {e}")
        
        return title, description, author
    
    def _parse_youtube_html(self, soup: BeautifulSoup, current_title: str, current_desc: str, current_author: str) -> tuple:
        title = current_title
        description = current_desc
        author = current_author
        
        try:
            yt_initial_data = soup.find("script", string=re.compile(r"ytInitialData"))
            if yt_initial_data:
                try:
                    match = re.search(r"ytInitialData\s*=\s*({.*?});", yt_initial_data.string, re.DOTALL)
                    if match:
                        data = json.loads(match.group(1))
                        pass
                except (json.JSONDecodeError, AttributeError):
                    pass
            
            channel_selectors = [
                "#channel-name a", ".ytd-channel-name a",
                "[class*='channel-name'] a", "[class*='owner-name'] a"
            ]
            for selector in channel_selectors:
                elem = soup.select_one(selector)
                if elem and elem.get_text(strip=True):
                    author = elem.get_text(strip=True)
                    break
                    
        except Exception as e:
            print(f"[WebExtractor] Error parsing YouTube HTML: {e}")
        
        return title, description, author
    
    def _extract_with_mcp(self, url: str) -> Optional[WebPageContent]:
        if not self._mcp_available or not self._run_mcp_func:
            return None
        
        try:
            print(f"[WebExtractor] Navigating to: {url}")
            
            result = self._run_mcp_func(
                "integrated_browser",
                "browser_navigate",
                {"url": url, "newTab": True}
            )
            print(f"[WebExtractor] Navigation result: {result}")
            
            print("[WebExtractor] Waiting for page to load...")
            self._run_mcp_func(
                "integrated_browser",
                "browser_wait_for",
                {"time": 3}
            )
            
            print("[WebExtractor] Getting page snapshot...")
            snapshot = self._run_mcp_func(
                "integrated_browser",
                "browser_snapshot",
                {"compact": True}
            )
            print(f"[WebExtractor] Snapshot obtained, type: {type(snapshot)}")
            
            content = self._extract_from_snapshot(snapshot, url)
            print(f"[WebExtractor] Extracted title: {content.title}")
            print(f"[WebExtractor] Extracted author: {content.author}")
            print(f"[WebExtractor] Extracted description: {content.description[:100] if content.description else 'None'}...")
            
            return content
            
        except Exception as e:
            print(f"[WebExtractor] Error extracting content with MCP: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def extract_content(self, url: str) -> Optional[WebPageContent]:
        print(f"[WebExtractor] Extracting content from: {url}")
        print(f"[WebExtractor] MCP available: {self._mcp_available}")
        print(f"[WebExtractor] Requests available: {self._requests_available}")
        print(f"[WebExtractor] BeautifulSoup available: {self._bs4_available}")
        
        content = None
        
        if self._mcp_available:
            print("[WebExtractor] Trying MCP browser tools first...")
            content = self._extract_with_mcp(url)
        
        if not content and self._requests_available and self._bs4_available:
            print("[WebExtractor] Trying requests/beautifulsoup...")
            content = self._extract_with_requests(url)
        
        if not content:
            print("[WebExtractor] No extraction method available")
        
        return content
    
    def extract_video_info(self, url: str) -> Dict[str, Any]:
        platform = self._detect_platform(url)
        
        default_info = {
            "title": f"{platform}视频" if platform != "未知" else "视频",
            "description": f"来自{platform}的视频链接: {url}" if platform != "未知" else f"视频链接: {url}",
            "author": "",
            "platform": platform,
            "url": url,
            "success": False
        }
        
        content = self.extract_content(url)
        
        if content:
            return {
                "title": content.title or default_info["title"],
                "description": content.description or default_info["description"],
                "author": content.author or default_info["author"],
                "platform": content.platform or default_info["platform"],
                "url": url,
                "success": True
            }
        
        return default_info


web_extractor = WebExtractor()


def get_web_content(url: str) -> Optional[WebPageContent]:
    return web_extractor.extract_content(url)


def extract_video_info(url: str) -> Dict[str, Any]:
    return web_extractor.extract_video_info(url)


def set_mcp_runner(run_mcp_func: Callable):
    web_extractor.set_mcp_runner(run_mcp_func)


def set_requests_available(available: bool):
    web_extractor._requests_available = available and REQUESTS_AVAILABLE


def set_bs4_available(available: bool):
    web_extractor._bs4_available = available and BEAUTIFULSOUP_AVAILABLE
