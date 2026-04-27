import asyncio
import os
import re
import json
import random
import time
from datetime import datetime
from urllib.parse import quote, unquote

from crawl4ai import AsyncWebCrawler
from crawl4ai.async_configs import BrowserConfig, CrawlerRunConfig, CacheMode


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
]

DEFAULT_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "sec-ch-ua": '"Chromium";v="124", "Microsoft Edge";v="124", "Not-A.Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
}


class ZhihuCrawler:
    def __init__(self, output_dir="zhihu_articles", cookies_file=None):
        self.output_dir = output_dir
        self.links_file = os.path.join(output_dir, "article_links.json")
        self.cookies_file = cookies_file
        self.cookies = self._load_cookies()
        self.ensure_output_dir()

    def _load_cookies(self):
        if self.cookies_file and os.path.exists(self.cookies_file):
            try:
                with open(self.cookies_file, 'r', encoding='utf-8') as f:
                    cookies = json.load(f)
                print(f"已从 {self.cookies_file} 加载 {len(cookies)} 个 cookie")
                return cookies
            except Exception as e:
                print(f"加载 cookies 失败: {e}")
        return []

    def ensure_output_dir(self):
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)

    def get_search_url(self, keyword, page=1):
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
            "--disable-background-networking",
            "--disable-sync",
            "--metrics-recording-only",
            "--disable-default-apps",
            "--mute-audio",
            "--no-first-run",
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
        )
        
        if self.cookies:
            config.cookies = self.cookies
        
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

    async def search_articles(self, keyword, max_pages=3, headless=True):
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
                    wait_for="header.AppHeader",
                )
            )
            
            if not home_result.success:
                print(f"访问知乎首页失败: {home_result.error_message}")
                print("尝试继续搜索...")
            
            self.random_delay(2, 4)
            
            search_url = self.get_search_url(keyword)
            print(f"\n正在访问搜索页面: {search_url}")
            
            result = await crawler.arun(
                url=search_url,
                config=self.get_run_config(
                    wait_for=".SearchMain",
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
                    await new Promise(r => setTimeout(r, 1000));
                    """
                    
                    scroll_result = await crawler.arun(
                        url=search_url,
                        config=self.get_run_config(
                            js_code=[scroll_js],
                            wait_for=1000,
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
                print(f"\n搜索页面访问失败: {result.error_message}")
                print("\n" + "="*60)
                print("重要提示：知乎反爬虫机制拦截了请求")
                print("="*60)
                print("\n可能的解决方案：")
                print("1. 使用浏览器 cookies（需登录知乎后导出）")
                print("2. 设置 headless=False 以可视化模式运行")
                print("3. 降低请求频率")
                print("\n如何获取 cookies：")
                print("1. 登录知乎网站")
                print("2. 按 F12 打开开发者工具")
                print("3. 切换到 Application 标签")
                print("4. 左侧找到 Cookies -> https://www.zhihu.com")
                print("5. 将 cookies 导出为 JSON 格式")
                print("6. 使用 --cookies 参数指定 cookies 文件路径")
                print("="*60)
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
                    wait_for="header.AppHeader",
                )
            )
            
            if not home_result.success:
                print(f"访问知乎首页失败: {home_result.error_message}")
            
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
    import argparse
    
    parser = argparse.ArgumentParser(description='知乎文章爬取工具 (基于 Crawl4AI)')
    parser.add_argument('--cookies', type=str, help='Cookies 文件路径 (JSON 格式)')
    parser.add_argument('--headless', type=str, default='true', help='是否使用无头模式 (true/false)')
    parser.add_argument('--keyword', type=str, help='搜索关键词 (可选，不提供则交互式输入)')
    parser.add_argument('--mode', type=int, choices=[1, 2, 3], help='操作模式: 1=搜索并爬取, 2=仅搜索, 3=仅爬取')
    
    args = parser.parse_args()
    
    headless = args.headless.lower() == 'true'
    cookies_file = args.cookies
    
    print("=" * 60)
    print("知乎文章爬取工具 (基于 Crawl4AI)")
    print("=" * 60)
    
    if cookies_file:
        print(f"\n使用 cookies 文件: {cookies_file}")
    
    crawler = ZhihuCrawler(cookies_file=cookies_file)
    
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
