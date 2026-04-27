import asyncio
import os
import re
import json
from datetime import datetime
from urllib.parse import quote, unquote

from crawl4ai import AsyncWebCrawler
from crawl4ai.async_configs import BrowserConfig, CrawlerRunConfig, CacheMode


class ZhihuCrawler:
    def __init__(self, output_dir="zhihu_articles"):
        self.output_dir = output_dir
        self.links_file = os.path.join(output_dir, "article_links.json")
        self.ensure_output_dir()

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

    async def search_articles(self, keyword, max_pages=3):
        print(f"\n{'='*60}")
        print(f"开始搜索知乎文章，关键词: {keyword}")
        print(f"{'='*60}\n")
        
        browser_config = BrowserConfig(
            headless=True,
            verbose=False,
            viewport={"width": 1920, "height": 1080}
        )
        
        run_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            word_count_threshold=10,
            remove_overlay_elements=True,
        )
        
        all_links = []
        
        async with AsyncWebCrawler(config=browser_config) as crawler:
            search_url = self.get_search_url(keyword)
            print(f"正在访问搜索页面: {search_url}")
            
            result = await crawler.arun(
                url=search_url,
                config=run_config
            )
            
            if result.success:
                links = self.extract_article_links(result.markdown, keyword)
                all_links.extend(links)
                print(f"当前页面提取到 {len(links)} 个相关链接")
                
                scroll_js = """
                async function autoScroll() {
                    for (let i = 0; i < 10; i++) {
                        window.scrollBy(0, 1000);
                        await new Promise(r => setTimeout(r, 500));
                    }
                }
                await autoScroll();
                """
                
                scroll_config = CrawlerRunConfig(
                    cache_mode=CacheMode.BYPASS,
                    js_code=[scroll_js],
                    wait_for=1000,
                    word_count_threshold=10,
                )
                
                scroll_result = await crawler.arun(
                    url=search_url,
                    config=scroll_config
                )
                
                if scroll_result.success:
                    new_links = self.extract_article_links(scroll_result.markdown, keyword)
                    for link in new_links:
                        if link not in all_links:
                            all_links.append(link)
                    print(f"滚动后新增 {len(new_links) - len(links)} 个链接")
            else:
                print(f"搜索页面访问失败: {result.error_message}")
        
        all_links = list(set(all_links))
        
        print(f"\n{'='*60}")
        print(f"搜索完成，共发现 {len(all_links)} 个文章链接")
        print(f"{'='*60}\n")
        
        for i, link in enumerate(all_links, 1):
            print(f"{i}. {link}")
        
        self.save_links(all_links, keyword)
        
        return all_links

    async def crawl_articles(self, links=None):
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
        
        browser_config = BrowserConfig(
            headless=True,
            verbose=False,
            viewport={"width": 1920, "height": 1080}
        )
        
        run_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            word_count_threshold=50,
            excluded_tags=['nav', 'footer', 'aside'],
            remove_overlay_elements=True,
        )
        
        async with AsyncWebCrawler(config=browser_config) as crawler:
            for i, url in enumerate(links, 1):
                print(f"\n[{i}/{len(links)}] 正在爬取: {url}")
                
                try:
                    result = await crawler.arun(
                        url=url,
                        config=run_config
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
    print("=" * 60)
    print("知乎文章爬取工具 (基于 Crawl4AI)")
    print("=" * 60)
    
    crawler = ZhihuCrawler()
    
    print("\n请选择操作模式:")
    print("1. 搜索并爬取文章 (完整流程)")
    print("2. 仅搜索文章 (保存链接)")
    print("3. 仅爬取文章 (使用已保存的链接)")
    
    choice = input("\n请输入选项 (1/2/3): ").strip()
    
    if choice == "1":
        keyword = input("请输入搜索关键词: ").strip()
        if not keyword:
            print("关键词不能为空！")
            return
        
        links = await crawler.search_articles(keyword)
        if links:
            proceed = input(f"\n是否开始爬取这 {len(links)} 篇文章? (y/n): ").strip().lower()
            if proceed == 'y':
                await crawler.crawl_articles(links)
            else:
                print(f"链接已保存到 {crawler.links_file}，您可以稍后选择模式3继续爬取")
                
    elif choice == "2":
        keyword = input("请输入搜索关键词: ").strip()
        if not keyword:
            print("关键词不能为空！")
            return
        await crawler.search_articles(keyword)
        
    elif choice == "3":
        await crawler.crawl_articles()
        
    else:
        print("无效的选项！")


if __name__ == "__main__":
    asyncio.run(main())
