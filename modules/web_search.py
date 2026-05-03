import re
from typing import Dict, Any, Optional, List
from dataclasses import dataclass


SEARCH_KEYWORDS = [
    "搜索", "查一下", "查询", "查找", "搜索一下",
    "最新", "今天", "现在", "近期", "最近",
    "新闻", "热点", "事件", "资讯", "动态",
    "天气", "气温", "降水", "天气预报",
    "价格", "股价", "股市", "行情",
    "排名", "榜单", "排行榜",
    "官网", "官方网站",
    "怎么", "如何", "是什么", "为什么",
    "谁是", "哪里", "什么时候",
    "search", "find", "lookup", "query",
    "latest", "news", "today", "now",
    "weather", "price", "stock",
    "how", "what", "why", "who", "where", "when"
]


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    site_name: str = ""


class WebSearchManager:
    def __init__(self):
        self.search_keywords = self._compile_keywords()

    def _compile_keywords(self) -> List[str]:
        return [kw.lower() for kw in SEARCH_KEYWORDS]

    def should_search(self, message: str) -> bool:
        message_lower = message.lower()
        
        for kw in self.search_keywords:
            if kw in message_lower:
                return True
        
        url_pattern = r'https?://[^\s<>"]+|www\.[^\s<>"]+'
        if re.search(url_pattern, message):
            return True
        
        date_patterns = [
            r'\d{4}[-/年]\d{1,2}[-/月]\d{1,2}',
            r'今天|明天|后天|昨天|前天',
            r'本周|上周|下周|本月|上月|下月|今年|去年|明年',
        ]
        for pattern in date_patterns:
            if re.search(pattern, message_lower):
                return True
        
        return False

    def get_search_options(
        self,
        forced_search: bool = False,
        search_strategy: str = "turbo",
        enable_source: bool = False
    ) -> Dict[str, Any]:
        options = {
            "enable_search": True,
            "search_options": {}
        }
        
        if forced_search:
            options["search_options"]["forced_search"] = True
        
        if search_strategy in ["turbo", "max", "agent", "agent_max"]:
            options["search_options"]["search_strategy"] = search_strategy
        
        if enable_source:
            options["search_options"]["enable_source"] = True
        
        return options

    def parse_search_results(self, response_data: Dict[str, Any]) -> List[SearchResult]:
        results = []
        
        try:
            if "output" in response_data:
                search_info = response_data["output"].get("search_info", {})
                search_results = search_info.get("search_results", [])
                
                for item in search_results:
                    result = SearchResult(
                        title=item.get("title", ""),
                        url=item.get("url", ""),
                        snippet=item.get("snippet", ""),
                        site_name=item.get("site_name", "")
                    )
                    results.append(result)
        except Exception as e:
            print(f"[WebSearch] 解析搜索结果失败: {e}")
        
        return results


web_search_manager = WebSearchManager()


def should_enable_search(message: str) -> bool:
    return web_search_manager.should_search(message)


def get_search_options(**kwargs) -> Dict[str, Any]:
    return web_search_manager.get_search_options(**kwargs)
