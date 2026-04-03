import requests
from bs4 import BeautifulSoup
import json
import time
import os

class BaoPhapLuatCrawler:
    BASE_URL = "https://baophapluat.vn"
    PAGING_URL = "https://baophapluat.vn/partial/chuyen-muc/phap-luat/paging/{page}"
    
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
        'Accept-Language': 'vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7',
        'Referer': 'https://baophapluat.vn/chuyen-muc/phap-luat.html'
    }

    def __init__(self, data_dir="data/raw"):
        self.data_dir = data_dir
        if not os.path.exists(data_dir):
            os.makedirs(data_dir)
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)

    def fetch_page(self, url, use_hx=False):
        headers = self.HEADERS.copy()
        if use_hx:
            headers['hx-request'] = 'true'
        try:
            response = self.session.get(url, headers=headers, timeout=15)
            response.raise_for_status()
            return response.text
        except Exception as e:
            print(f"Error fetching {url}: {e}")
            return None

    def get_article_links(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        # The fragment contains <article> tags
        articles = soup.select("article")
        links = []
        for article in articles:
            # Title is usually in h3.story__title or a.loading-link
            title_tag = article.select_one("h3 a") or article.select_one("a.loading-link")
            if title_tag and title_tag.get('href'):
                href = title_tag.get('href')
                if not href.startswith("http"):
                    href = self.BASE_URL + href
                
                links.append({
                    'title': title_tag.get_text(strip=True),
                    'url': href,
                    'description': article.select_one(".description").get_text(strip=True) if article.select_one(".description") else ""
                })
        return links

    def get_article_content(self, url):
        print(f"Scraping article: {url}")
        html = self.fetch_page(url, use_hx=False)
        if not html:
            return None
            
        soup = BeautifulSoup(html, 'html.parser')
        
        # Robust selectors based on multiple possible variants
        title = soup.select_one("h1.cms-title") or soup.select_one("h1.title-detail") or soup.select_one("h1")
        date = soup.select_one(".cms-date") or soup.select_one(".post-time") or soup.select_one(".date-time")
        
        # Look for body in multiple common containers
        body_container = soup.select_one(".cms-body") or soup.select_one(".article-content") or soup.select_one(".content-detail") or soup.select_one("div.detail-content")
        
        if not body_container:
            # Fallback to searching for all paragraphs in the main article area
            article_tag = soup.select_one("article")
            if article_tag:
                body_parts = article_tag.select("p")
            else:
                body_parts = soup.select("p")
        else:
            body_parts = body_container.select("p")
            
        # Combine paragraphs, filtering for actual content
        content_parts = [p.get_text(strip=True) for p in body_parts if p.get_text(strip=True) and len(p.get_text(strip=True)) > 20]
        content = "\n".join(content_parts)
        
        return {
            'title': title.get_text(strip=True) if title else "N/A",
            'date': date.get_text(strip=True) if date else "N/A",
            'body': content if content else "N/A"
        }

    def crawl(self, start_page=1, max_pages=5):
        for page in range(start_page, start_page + max_pages):
            page_results = []
            url = self.PAGING_URL.format(page=page)
            print(f"\nCrawling page {page}: {url}")
            
            html = self.fetch_page(url, use_hx=True)
            if not html or not html.strip():
                print(f"No more content found at page {page}")
                break
                
            links = self.get_article_links(html)
            print(f"Found {len(links)} articles on page {page}")
            
            for item in links:
                detail = self.get_article_content(item['url'])
                if detail:
                    item.update(detail)
                    page_results.append(item)
                    time.sleep(1) # Respectful delay
            
            if page_results:
                self.save_results(page, page_results)
            else:
                print(f"No valid articles found on page {page}")
                break
        
        return True

    def save_results(self, page_num, results):
        if not results:
            return
        filename = os.path.join(self.data_dir, f"baophapluat_page_{page_num}.json")
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=4)
        print(f"Saved {len(results)} items to {filename}")

if __name__ == "__main__":
    crawler = BaoPhapLuatCrawler()
    # Re-crawling pages 1-20 to ensure all articles have complete body content
    crawler.crawl(start_page=1, max_pages=20)
