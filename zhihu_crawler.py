import asyncio
import os
import re
import json
import random
import time
import argparse
from datetime import datetime
from urllib.parse import quote, unquote
from pathlib import Path

from crawl4ai import AsyncWebCrawler
from crawl4ai.async_configs import BrowserConfig, CrawlerRunConfig, CacheMode


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
]


def convert_cookie_format(plugin_cookies):
    """
    将 EditThisCookie/Cookie-Editor 格式的 cookies 转换为 crawl4ai 需要的格式
    支持的格式:
    - EditThisCookie: {"name": "...", "value": "...", "domain": "...", "path": "...", ...}
    - Cookie-Editor: 同样的格式
    """
    if not plugin_cookies:
        return []
    
    if not isinstance(plugin_cookies, list):
        raise ValueError("Cookie 文件格式错误，应为数组格式")
    
    converted = []
    for cookie in plugin_cookies:
        if not isinstance(cookie, dict):
            continue
        
        name = cookie.get("name")
        value = cookie.get("value")
        domain = cookie.get("domain", ".zhihu.com")
        
        if not name or value is None:
            continue
        
        converted_cookie = {
            "name": name,
            "value": value,
        }
        
        if domain:
            converted_cookie["domain"] = domain
        
        path = cookie.get("path", "/")
        if path:
            converted_cookie["path"] = path
        
        http_only = cookie.get("httpOnly")
        if http_only is not None:
            converted_cookie["httpOnly"] = http_only
        
        secure = cookie.get("secure")
        if secure is not None:
            converted_cookie["secure"] = secure
        
        converted.append(converted_cookie)
    
    return converted


class ZhihuCrawler:
    def __init__(self, output_dir="zhihu_articles", cookies_file=None):
        self.output_dir = output_dir
        self.links_file = os.path.join(output_dir, "article_links.json")
        
        if cookies_file is None:
            cookies_file = self._find_default_cookies_file()
        
        if not cookies_file or not os.path.exists(cookies_file):
            raise FileNotFoundError(
                f"\n{'='*60}\n"
                f"错误: 未找到 Cookie 文件！\n"
                f"{'='*60}\n\n"
                f"本脚本需要知乎登录后的 Cookie 才能正常工作。\n\n"
                f"获取 Cookie 方法:\n"
                f"  1. 安装浏览器插件 (EditThisCookie 或 Cookie-Editor)\n"
                f"  2. 登录知乎网站 (https://www.zhihu.com)\n"
                f"  3. 点击插件图标，导出 Cookie 为 JSON 格式\n"
                f"  4. 将导出的文件保存为 cookie.json 放在脚本同目录下\n"
                f"     或使用 --cookies 参数指定文件路径\n\n"
                f"当前查找的位置: \n"
                f"  - 当前目录: {os.getcwd()}\\cookie.json\n"
                f"  - 脚本目录: {os.path.dirname(os.path.abspath(__file__))}\\cookie.json\n"
                f"{'='*60}\n"
            )
        
        self.cookies_file = cookies_file
        self.raw_cookies = self._load_cookies()
        self.converted_cookies = convert_cookie_format(self.raw_cookies)
        
        if not self.converted_cookies:
            raise ValueError(
                f"\n{'='*60}\n"
                f"错误: Cookie 文件为空或格式不正确！\n"
                f"{'='*60}\n\n"
                f"请确保 Cookie 文件包含有效的知乎登录信息。\n"
                f"当前文件: {cookies_file}\n"
                f"{'='*60}\n"
            )
        
        print(f"成功加载 Cookie 文件: {cookies_file}")
        print(f"共 {len(self.converted_cookies)} 个 Cookie\n")
        
        self.ensure_output_dir()
    
    def _find_default_cookies_file(self):
        script_dir = Path(__file__).parent.absolute()
        cwd = Path.cwd().absolute()
        
        possible_paths = [
            cwd / "cookie.json",
            cwd / "cookies.json",
            script_dir / "cookie.json",
            script_dir / "cookies.json",
        ]
        
        for path in possible_paths:
            if path.exists():
                return str(path)
        
        return None
    
    def _load_cookies(self):
        try:
            with open(self.cookies_file, 'r', encoding='utf-8') as f:
                cookies = json.load(f)
            return cookies
        except json.JSONDecodeError as e:
            raise ValueError(
                f"\n{'='*60}\n"
                f"错误: Cookie 文件不是有效的 JSON 格式！\n"
                f"{'='*60}\n\n"
                f"错误详情: {e}\n\n"
                f"请确保使用 EditThisCookie 或 Cookie-Editor 插件导出的 JSON 格式。\n"
                f"当前文件: {self.cookies_file}\n"
                f"{'='*60}\n"
            )
        except Exception as e:
            raise RuntimeError(f"读取 Cookie 文件失败: {e}")
    
    def ensure_output_dir(self):
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)
    
    def get_search_url(self, keyword):
        encoded_keyword = quote(keyword)
        return f"https://www.zhihu.com/search?type=content&q={encoded_keyword}"
    
    def extract_article_links(self, markdown_content, search_keyword):
        links = []
        
        zhihu_patterns = [
            r'https?://zhuanlan\.zhihu\.com/p/\d+',
            r'https?://www\.zhihu\.com/question/\d+(?:/answer/\d+)?',
        ]
        
        for pattern in zhihu_patterns:
            matches = re.findall(pattern, markdown_content)
            for match in matches:
                if match not in links:
                    links.append(match)
        
        return links
    
    def save_links(self, links, keyword):
        data = {
            "keyword": keyword,
            "search_time": datetime.now().isoformat(),
            "article_count": len(links),
            "links": links
        }
        
        with open(self.links_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        print(f"已保存 {len(links)} 个文章链接到 {self.links_file}")
    
    def load_links(self):
        if os.path.exists(self.links_file):
            with open(self.links_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return None
    
    def sanitize_filename(self, title):
        safe_title = re.sub(r'[\\/:*?"<>|]', '', title)
        safe_title = safe_title.strip()[:50]
        if not safe_title:
            safe_title = "untitled"
        return safe_title
    
    def save_article(self, url, title, content):
        safe_title = self.sanitize_filename(title)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{safe_title}_{timestamp}.md"
        filepath = os.path.join(self.output_dir, filename)
        
        full_content = f"""# {title}

**原文链接**: {url}
**爬取时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

---

{content}
"""
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(full_content)
        
        print(f"文章已保存: {filepath}")
        return filepath
    
    def random_delay(self, min_seconds=1, max_seconds=3):
        delay = random.uniform(min_seconds, max_seconds)
        time.sleep(delay)
    
    def get_browser_config(self, headless=True):
        user_agent = random.choice(USER_AGENTS)
        
        extra_args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--ignore-certificate-errors",
        ]
        
        config = BrowserConfig(
            headless=headless,
            verbose=True,
            viewport_width=1920,
            viewport_height=1080,
            user_agent=user_agent,
            enable_stealth=True,
            extra_args=extra_args,
            ignore_https_errors=True,
            cookies=self.converted_cookies,
        )
        
        return config
    
    def get_run_config(self, **kwargs):
        defaults = {
            "cache_mode": CacheMode.BYPASS,
            "word_count_threshold": 10,
            "remove_overlay_elements": True,
            "check_robots_txt": False,
        }
        defaults.update(kwargs)
        return CrawlerRunConfig(**defaults)
    
    async def search_articles(self, keyword, headless=True):
        print(f"\n{'='*60}")
        print(f"开始搜索知乎文章，关键词: {keyword}")
        print(f"{'='*60}\n")
        
        browser_config = self.get_browser_config(headless=headless)
        
        all_links = []
        
        async with AsyncWebCrawler(config=browser_config) as crawler:
            print("正在访问知乎首页建立会话...")
            home_result = await crawler.arun(
                url="https://www.zhihu.com",
                config=self.get_run_config(
                    timeout=60000,
                )
            )
            
            if not home_result.success:
                print(f"访问知乎首页警告: {home_result.error_message}")
                print("尝试继续搜索...")
            
            self.random_delay(2, 4)
            
            search_url = self.get_search_url(keyword)
            print(f"\n正在访问搜索页面: {search_url}")
            
            result = await crawler.arun(
                url=search_url,
                config=self.get_run_config(
                    timeout=60000,
                )
            )
            
            if result.success:
                print("搜索页面加载成功！")
                
                links = self.extract_article_links(result.markdown, keyword)
                all_links.extend(links)
                print(f"初始提取到 {len(links)} 个相关链接")
                
                print("\n正在模拟滚动加载更多内容...")
                for scroll_round in range(5):
                    self.random_delay(1, 2)
                    
                    scroll_js = f"""
                    window.scrollBy(0, {800 + scroll_round * 200});
                    await new Promise(r => setTimeout(r, 1500));
                    """
                    
                    scroll_result = await crawler.arun(
                        url=search_url,
                        config=self.get_run_config(
                            js_code=[scroll_js],
                            wait_for=1500,
                        )
                    )
                    
                    if scroll_result.success:
                        new_links = self.extract_article_links(scroll_result.markdown, keyword)
                        added_count = 0
                        for link in new_links:
                            if link not in all_links:
                                all_links.append(link)
                                added_count += 1
                        if added_count > 0:
                            print(f"第 {scroll_round + 1} 次滚动后新增 {added_count} 个链接")
                        else:
                            print(f"第 {scroll_round + 1} 次滚动后无新链接")
                    else:
                        print(f"第 {scroll_round + 1} 次滚动失败: {scroll_result.error_message}")
            else:
                print(f"\n{'='*60}")
                print(f"搜索页面访问失败: {result.error_message}")
                print(f"{'='*60}\n")
                print("可能的原因:")
                print("  1. Cookie 已过期，请重新导出")
                print("  2. 知乎需要验证码验证")
                print("  3. 网络连接问题")
                print(f"\n建议: 使用 --headless false 参数运行，查看浏览器中的实际情况")
                return []
        
        all_links = list(set(all_links))
        
        print(f"\n{'='*60}")
        print(f"搜索完成，共发现 {len(all_links)} 个文章链接")
        print(f"{'='*60}\n")
        
        for i, link in enumerate(all_links, 1):
            print(f"{i}. {link}")
        
        self.save_links(all_links, keyword)
        
        return all_links
    
    async def crawl_articles(self, links=None, headless=True):
        if links is None:
            saved_data = self.load_links()
            if saved_data:
                links = saved_data.get("links", [])
                keyword = saved_data.get("keyword", "未知")
                print(f"\n从文件加载链接，关键词: {keyword}，共 {len(links)} 个链接")
            else:
                print("未找到保存的链接，请先运行搜索")
                return
        
        if not links:
            print("没有需要爬取的链接")
            return
        
        print(f"\n{'='*60}")
        print(f"开始爬取 {len(links)} 篇文章")
        print(f"{'='*60}\n")
        
        browser_config = self.get_browser_config(headless=headless)
        
        async with AsyncWebCrawler(config=browser_config) as crawler:
            print("正在访问知乎首页建立会话...")
            home_result = await crawler.arun(
                url="https://www.zhihu.com",
                config=self.get_run_config(
                    timeout=60000,
                )
            )
            
            if not home_result.success:
                print(f"访问知乎首页警告: {home_result.error_message}")
            
            self.random_delay(2, 4)
            
            for i, url in enumerate(links, 1):
                print(f"\n[{i}/{len(links)}] 正在爬取: {url}")
                
                self.random_delay(2, 5)
                
                try:
                    result = await crawler.arun(
                        url=url,
                        config=self.get_run_config(
                            word_count_threshold=50,
                            excluded_tags=['nav', 'footer', 'aside'],
                            timeout=60000,
                        )
                    )
                    
                    if result.success:
                        content = result.markdown if result.markdown else "无内容"
                        
                        lines = content.split('\n')
                        title = "未知标题"
                        for line in lines[:10]:
                            if line.startswith('# '):
                                title = line[2:].strip()
                                break
                        
                        if title == "未知标题":
                            for line in lines[:5]:
                                if line.strip() and not line.startswith('http'):
                                    title = line.strip()[:50]
                                    break
                        
                        self.save_article(url, title, content)
                        print(f"文章标题: {title}")
                        print(f"内容长度: {len(content)} 字符")
                    else:
                        print(f"爬取失败: {result.error_message}")
                        
                except Exception as e:
                    print(f"爬取过程出错: {str(e)}")
        
        print(f"\n{'='*60}")
        print("爬取完成！")
        print(f"{'='*60}\n")


async def main():
    parser = argparse.ArgumentParser(
        description='知乎文章爬取工具 (基于 Crawl4AI)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例用法:
  python zhihu_crawler.py                          # 交互式运行
  python zhihu_crawler.py --keyword "编程"         # 指定关键词搜索
  python zhihu_crawler.py --cookies my_cookies.json # 指定 Cookie 文件
  python zhihu_crawler.py --headless false          # 可视化模式运行
  python zhihu_crawler.py --mode 1 --keyword "编程" # 模式1: 搜索并爬取

操作模式:
  1. 搜索并爬取文章 (完整流程)
  2. 仅搜索文章 (保存链接)
  3. 仅爬取文章 (使用已保存的链接)

Cookie 文件要求:
  - 使用 EditThisCookie 或 Cookie-Editor 插件导出
  - JSON 格式，包含 name, value, domain 等字段
  - 默认查找当前目录或脚本目录下的 cookie.json / cookies.json
        '''
    )
    parser.add_argument('--cookies', type=str, help='Cookie 文件路径 (JSON 格式)')
    parser.add_argument('--headless', type=str, default='true', 
                        help='是否使用无头模式 (true/false，默认: true)')
    parser.add_argument('--keyword', type=str, help='搜索关键词 (可选，不提供则交互式输入)')
    parser.add_argument('--mode', type=int, choices=[1, 2, 3], 
                        help='操作模式: 1=搜索并爬取, 2=仅搜索, 3=仅爬取')
    
    args = parser.parse_args()
    
    headless = args.headless.lower() == 'true'
    cookies_file = args.cookies
    
    print("=" * 60)
    print("知乎文章爬取工具 (基于 Crawl4AI)")
    print("=" * 60)
    
    try:
        crawler = ZhihuCrawler(cookies_file=cookies_file)
    except (FileNotFoundError, ValueError, RuntimeError) as e:
        print(str(e))
        return
    
    mode = args.mode
    keyword = args.keyword
    
    if mode is None:
        print("\n请选择操作模式:")
        print("1. 搜索并爬取文章 (完整流程)")
        print("2. 仅搜索文章 (保存链接)")
        print("3. 仅爬取文章 (使用已保存的链接)")
        
        choice = input("\n请输入选项 (1/2/3): ").strip()
        if choice in ['1', '2', '3']:
            mode = int(choice)
        else:
            print("无效的选项！")
            return
    
    if mode in [1, 2]:
        if keyword is None:
            keyword = input("请输入搜索关键词: ").strip()
        if not keyword:
            print("关键词不能为空！")
            return
        
        links = await crawler.search_articles(keyword, headless=headless)
        
        if mode == 1 and links:
            proceed = input(f"\n是否开始爬取这 {len(links)} 篇文章? (y/n): ").strip().lower()
            if proceed == 'y':
                await crawler.crawl_articles(links, headless=headless)
            else:
                print(f"链接已保存到 {crawler.links_file}，您可以稍后选择模式3继续爬取")
                
    elif mode == 3:
        await crawler.crawl_articles(headless=headless)


if __name__ == "__main__":
    asyncio.run(main())
