import requests
from bs4 import BeautifulSoup
import json
import time
import os

class VnExpressLawCrawler:
    BASE_URL = "https://vnexpress.net"
    LAW_URL = "https://vnexpress.net/phap-luat"
    
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    }

    def __init__(self, data_dir="data/raw"):
        self.data_dir = data_dir
        if not os.path.exists(data_dir):
            os.makedirs(data_dir)
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)

    def fetch_page(self, url):
        try:
            response = self.session.get(url, timeout=10)
            response.raise_for_status()
            return response.text
        except Exception as e:
            print(f"Error fetching {url}: {e}")
            return None

    def get_article_links(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        articles = soup.select("article.item-news")
        links = []
        for article in articles:
            title_tag = article.select_one("h3.title-news a")
            if title_tag and title_tag.get('href'):
                links.append({
                    'title': title_tag.get_text(strip=True),
                    'url': title_tag.get('href'),
                    'description': article.select_one("p.description").get_text(strip=True) if article.select_one("p.description") else ""
                })
        return links

    def get_article_content(self, url):
        print(f"Scraping article: {url}")
        html = self.fetch_page(url)
        if not html:
            return None
            
        soup = BeautifulSoup(html, 'html.parser')
        
        # Selectors based on research
        title = soup.select_one("h1.title-detail")
        date = soup.select_one("span.date")
        body_parts = soup.select("article.fck_detail p.Normal")
        
        content = "\n".join([p.get_text(strip=True) for p in body_parts])
        
        return {
            'title': title.get_text(strip=True) if title else "N/A",
            'date': date.get_text(strip=True) if date else "N/A",
            'body': content if content else "N/A"
        }

    def crawl(self, max_pages=1):
        for page in range(1, max_pages + 1):
            page_results = []
            url = self.LAW_URL if page == 1 else f"{self.LAW_URL}-p{page}"
            print(f"\nCrawling page {page}: {url}")
            
            html = self.fetch_page(url)
            if not html:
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
        
        return True

    def save_results(self, page_num, results):
        if not results:
            return
        filename = os.path.join(self.data_dir, f"vnexpress_phap_luat_page_{page_num}.json")
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=4)
        print(f"Saved {len(results)} items to {filename}")

if __name__ == "__main__":
    crawler = VnExpressLawCrawler()
    # Crawl first 2 pages for demonstration
    crawler.crawl(max_pages=1000)
