"""
Crawler for congbobanan.toaan.gov.vn (Cổng công bố bản án Tòa án nhân dân Việt Nam)

Uses Playwright (headless browser) to handle WAF protection and ASP.NET forms,
plus PyMuPDF for PDF text extraction.
"""

import json
import time
import os
import re
import argparse
import logging
from typing import Optional
from io import BytesIO

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None
    print("WARNING: PyMuPDF not installed. Run: pip install PyMuPDF")

from playwright.sync_api import sync_playwright, Page, Browser

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


class CongBoBanAnCrawler:
    """Crawler using Playwright headless browser."""

    BASE_URL = "https://congbobanan.toaan.gov.vn"
    SEARCH_URL = f"{BASE_URL}/0tat1cvn/ban-an-quyet-dinh"
    DETAIL_URL_TPL = f"{BASE_URL}/2ta{{doc_id}}t1cvn/chi-tiet-ban-an"
    PDF_URL_TPL = f"{BASE_URL}/3ta{{doc_id}}t1cvn/"

    CASE_TYPES = {
        "all": "",
        "hinh_su": "50",
        "dan_su": "51",
        "hon_nhan": "52",
        "hanh_chinh": "53",
        "kinh_doanh": "54",
        "lao_dong": "55",
    }

    CASE_LEVELS = {
        "all": "",
        "so_tham": "1",
        "phuc_tham": "2",
        "giam_doc_tham": "3",
        "tai_tham": "4",
    }

    DOC_TYPES = {
        "all": "",
        "ban_an": "1",
        "quyet_dinh": "2",
    }

    # Known recent document ID for fallback probing
    FALLBACK_RECENT_ID = 2086589

    def __init__(self, data_dir: str = "data/raw/congbobanan", delay: float = 2.0):
        self.data_dir = data_dir
        self.delay = delay
        os.makedirs(data_dir, exist_ok=True)

        self._pw = None
        self._browser: Optional[Browser] = None
        self._page: Optional[Page] = None

    # ------------------------------------------------------------------
    # Browser lifecycle
    # ------------------------------------------------------------------

    def _start_browser(self):
        """Launch headless Chromium."""
        log.info("Starting headless browser …")
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=True,
            args=["--ignore-certificate-errors"],
        )
        context = self._browser.new_context(
            ignore_https_errors=True,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 900},
        )
        self._page = context.new_page()
        # Block images/fonts to speed things up
        self._page.route("**/*.{png,jpg,jpeg,gif,svg,woff,woff2,ttf}", lambda route: route.abort())

    def _stop_browser(self):
        """Close browser."""
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()
        log.info("Browser closed.")

    def _screenshot(self, name: str):
        """Take a debug screenshot."""
        path = os.path.join(self.data_dir, f"debug_{name}.png")
        try:
            self._page.screenshot(path=path)
            log.info("Screenshot saved: %s", path)
        except Exception as exc:
            log.warning("Screenshot failed: %s", exc)

    def _navigate(self, url: str, wait_until: str = "load", retries: int = 3) -> bool:
        """Navigate with retry logic. Returns True if page loaded without server error."""
        for attempt in range(retries):
            try:
                response = self._page.goto(url, wait_until=wait_until, timeout=60000)
                if response and response.status >= 500:
                    log.warning("%s returned status %d (attempt %d)", url, response.status, attempt + 1)
                    time.sleep(5 * (attempt + 1))
                    continue
                return True
            except Exception as exc:
                log.warning("Navigate to %s attempt %d failed: %s", url, attempt + 1, exc)
                time.sleep(5 * (attempt + 1))
        return False

    def _dismiss_modal(self):
        """Dismiss the feedback modal if it appears."""
        try:
            # Wait briefly for modal to potentially appear
            self._page.wait_for_timeout(1500)

            # Try multiple known modal selectors
            modal_selectors = [
                "#ctl00_Feedback_Home_pnl_Model_Popup",
                ".modal.show",
                "[id*='Feedback'][id*='Popup']",
                ".modal-dialog",
            ]

            for selector in modal_selectors:
                modal = self._page.query_selector(selector)
                if modal and modal.is_visible():
                    log.info("Found modal: %s — dismissing …", selector)

                    # Try clicking a radio button ("Khác" = value 6)
                    radio_selectors = [
                        "input[type='radio'][value='6']",
                        "input[type='radio'][value='5']",
                        "input[type='radio']:last-of-type",
                    ]
                    for rs in radio_selectors:
                        try:
                            self._page.click(rs, timeout=2000)
                            break
                        except Exception:
                            continue

                    time.sleep(0.5)

                    # Try clicking confirm button
                    confirm_selectors = [
                        "#ctl00_Feedback_Home_cmdSave_Regis",
                        "input[value='Xác nhận']",
                        "button:has-text('Xác nhận')",
                        ".btn-primary",
                    ]
                    for cs in confirm_selectors:
                        try:
                            self._page.click(cs, timeout=2000)
                            log.info("Modal dismissed via %s", cs)
                            time.sleep(1)
                            return
                        except Exception:
                            continue

                    # As fallback, try pressing Escape
                    self._page.keyboard.press("Escape")
                    time.sleep(0.5)
                    return

        except Exception as exc:
            log.debug("Modal check: %s", exc)

    def _dismiss_notifications(self):
        """Dismiss browser notification popups (SendPulse etc)."""
        try:
            # Wait a bit for potential popups
            self._page.wait_for_timeout(1000)

            # 1. Try clicking the "Don't allow" or "X" button on SendPulse notification
            # These are often in a shadow DOM or very specific classes
            for sel in [
                "text=Don't allow",
                "text=Từ chối",
                ".sp-push-prompt-close",
                ".sp-push-notification-deny",
                "[class*='close']",
                "#sp-push-deny",
            ]:
                try:
                    btn = self._page.query_selector(sel)
                    if btn and btn.is_visible():
                        btn.click(timeout=1000)
                        log.info("Dismissed notification/popup via selector: %s", sel)
                        time.sleep(0.5)
                except Exception:
                    continue

            # 2. Try closing any generic modal by clicking outside or pressing Escape
            self._page.keyboard.press("Escape")
            time.sleep(0.3)
        except Exception as exc:
            log.debug("Notification dismissal warning: %s", exc)

    # ------------------------------------------------------------------
    # Phase 1: Search & get listing
    # ------------------------------------------------------------------

    def get_listing(self, case_type: str = "all", case_level: str = "all", doc_type: str = "all", max_pages: int = 5) -> list[dict]:
        """Use browser to search and get document listing with filters."""
        # Step 1: Visit homepage first to establish session cookies
        log.info("Visiting homepage to establish session …")
        if not self._navigate(self.BASE_URL):
            # Try without checking status
            log.warning("Homepage returned error, trying search page directly …")

        time.sleep(3)
        self._dismiss_modal()
        time.sleep(1)

        # Step 2: Navigate to search page
        log.info("Opening search page …")
        if not self._navigate(self.SEARCH_URL):
            # Page returned 500 — try one more time after a longer delay
            log.warning("Search page returned error, retrying after 10s …")
            time.sleep(10)
            if not self._navigate(self.SEARCH_URL):
                log.error("Cannot reach search page after retries")
                self._screenshot("search_page_error")
                return []

        time.sleep(3)
        self._dismiss_modal()
        self._dismiss_notifications()
        time.sleep(1)

        self._screenshot("after_modal")

        # 1. Select case type
        case_val = self.CASE_TYPES.get(case_type, "")
        if case_val:
            dropdown_selectors = [
                "#ctl00_Content_home_Public_ctl00_Drop_CASES_STYLES_SEARCH_top",
                "#ctl00_Content_home_Public_ctl00_Drop_CASES_STYLES_SEARCH",
            ]
            for sel in dropdown_selectors:
                try:
                    self._page.select_option(sel, case_val, timeout=2000)
                    log.info("Selected case type: %s", case_type)
                    break
                except Exception:
                    continue

        # 1.1 Select case level (Appellate/Cassation etc)
        level_val = self.CASE_LEVELS.get(case_level, "")
        if level_val:
            level_selectors = [
                "#ctl00_Content_home_Public_ctl00_Drop_LEVEL_JUDGMENT_SEARCH_top",
                "#ctl00_Content_home_Public_ctl00_Drop_LEVEL_JUDGMENT_SEARCH",
            ]
            for sel in level_selectors:
                try:
                    self._page.select_option(sel, level_val, timeout=2000)
                    log.info("Selected case level: %s", case_level)
                    break
                except Exception:
                    continue

        # 1.2 Select document type (Judgment/Decision)
        type_val = self.DOC_TYPES.get(doc_type, "")
        if type_val:
            type_selectors = [
                "#ctl00_Content_home_Public_ctl00_Drop_STATUS_JUDGMENT_SEARCH_top",
                "#ctl00_Content_home_Public_ctl00_Drop_STATUS_JUDGMENT_SEARCH",
            ]
            for sel in type_selectors:
                try:
                    self._page.select_option(sel, type_val, timeout=2000)
                    log.info("Selected doc type: %s", doc_type)
                    break
                except Exception:
                    continue

        # 2. Try to fill a dummy keyword to wake up the form
        try:
            kw_box = "#ctl00_Content_home_Public_ctl00_txtKeyword_top"
            self._page.fill(kw_box, "") 
            self._page.focus(kw_box)
        except Exception:
            pass

        # 3. Dismiss notifications
        self._dismiss_notifications()
        time.sleep(1)

        # 4. Try to submit via Enter key first (often more reliable in ASP.NET)
        log.info("Attempting search via Enter key …")
        try:
            self._page.keyboard.press("Enter")
            time.sleep(5)
        except Exception:
            pass

        # 5. Fallback to robust click if no results yet
        if not self._page.query_selector("a.echo_id_pub"):
            log.info("No results from Enter, trying Click …")
            search_btn_selectors = [
                "input[value='Tìm kiếm']",
                "#ctl00_Content_home_Public_ctl00_cmd_search_banner",
            ]
            for sel in search_btn_selectors:
                try:
                    el = self._page.query_selector(sel)
                    if el and el.is_visible():
                        el.click(force=True, timeout=5000)
                        log.info("Clicked search button: %s", sel)
                        time.sleep(5)
                        break
                except Exception:
                    continue

        # Wait for results area
        try:
            self._page.wait_for_selector("a.echo_id_pub, text=Kết quả tìm kiếm", timeout=10000)
        except Exception:
            pass
        
        time.sleep(2)
        self._screenshot("after_search_final")

        # Scroll down to ensure all lazy elements load
        self._page.evaluate("window.scrollBy(0, 800)")
        time.sleep(1)

        all_docs: list[dict] = []

        for page_num in range(1, max_pages + 1):
            docs = self._parse_listing_page()
            if not docs:
                log.info("No results on page %d, stopping", page_num)
                break

            all_docs.extend(docs)
            log.info("Page %d: found %d documents (total: %d)", page_num, len(docs), len(all_docs))

            # Go to next page
            if page_num < max_pages:
                if not self._goto_next_page():
                    break
                time.sleep(2)

        return all_docs

    def _parse_listing_page(self) -> list[dict]:
        """Extract document stubs from current listing page."""
        results = []
        try:
            links = self._page.query_selector_all("a.echo_id_pub")
            for link in links:
                href = link.get_attribute("href") or ""
                match = re.search(r"/2ta(\d+)t1cvn/", href)
                if not match:
                    continue

                doc_id = match.group(1)
                # Get title from h4 tag inside the link
                h4 = link.query_selector("h4")
                title = h4.inner_text().strip() if h4 else ""
                title = re.sub(r"\s+", " ", title)

                results.append({
                    "doc_id": doc_id,
                    "title": title,
                })
        except Exception as exc:
            log.error("Error parsing listing: %s", exc)

        return results

    def _goto_next_page(self) -> bool:
        """Navigate to next page of search results."""
        try:
            # Use the exact Next button ID from DOM analysis
            next_selectors = [
                "#ctl00_Content_home_Public_ctl00_LinkButton_Next",
                "a[id*='LinkButton_Next']",
                "a[title='Next']",
            ]
            for sel in next_selectors:
                btn = self._page.query_selector(sel)
                if btn:
                    btn.click()
                    time.sleep(3)
                    self._page.wait_for_timeout(2000)
                    return True
        except Exception as exc:
            log.warning("Could not navigate to next page: %s", exc)

        return False

    # ------------------------------------------------------------------
    # Phase 2: Detail page metadata
    # ------------------------------------------------------------------

    def get_detail_metadata(self, doc_id: str) -> dict:
        """Navigate to detail page and extract all metadata using hybrid logic."""
        url = f"{self.BASE_URL}/2ta{doc_id}t1cvn/chi-tiet-ban-an" if "toaan.gov.vn" not in doc_id else doc_id
        if not self._navigate(url):
            return {}

        # 1. Quick wait and cleanup
        time.sleep(1.5)
        self._dismiss_modal()
        self._dismiss_notifications()
        
        try:
            # 2. Extract full page text for regex-based parsing (most robust)
            full_text = self._page.inner_text("body")
            
            meta: dict = {"doc_id": doc_id, "url": url}
            
            # Regex patterns for Vietnamese fields
            patterns = {
                "case_number": r"(?:Số bản án|Số quyết định|Số|Quyết định số|Bản án số)\s*:\s*([^\n\r]+)",
                "date": r"(?:Ngày ban hành|Ngày quyết định|Ngày)\s*:\s*([^\n\r]+)",
                "title": r"(?:Tên bản án|Tên quyết định|Tên|Nguyên đơn|Bị đơn|Đối tượng)\s*:\s*([^\n\r]+)",
                "court": r"(?:Tòa án xét xử|Tòa án)\s*:\s*([^\n\r]+)",
                "trial_level": r"(?:Cấp xét xử)\s*:\s*([^\n\r]+)",
                "case_type": r"(?:Loại án|Loại vụ/việc)\s*:\s*([^\n\r]+)",
                "judge": r"(?:Thẩm phán|Chủ tọa)\s*:\s*([^\n\r]+)",
                "legal_relation": r"(?:Quan hệ pháp luật|Vụ án về)\s*:\s*([^\n\r]+)",
            }
            
            for key, pattern in patterns.items():
                match = re.search(pattern, full_text, re.IGNORECASE)
                if match:
                    meta[key] = match.group(1).strip()

            # 3. Strategy 2: If title or essential fields missing, try specific selectors
            if "title" not in meta or len(meta.get("title", "")) < 3:
                try:
                    # Look for h4 or elements with title-like text
                    title_el = self._page.query_selector("h4, .title-detail, .title-label")
                    if title_el:
                        meta["title"] = title_el.inner_text().strip()
                except Exception: pass

            # 4. Strategy 3: Identify PDF URL
            try:
                # Look for links containing 3ta or 5ta or download attributes
                links = self._page.query_selector_all("a[href*='ta'], a[href$='.pdf']")
                for link in links:
                    href = link.get_attribute("href")
                    if href and ("3ta" in href or "5ta" in href):
                        meta["found_pdf_url"] = href if href.startswith("http") else f"{self.BASE_URL}{href}"
                        break
            except Exception: pass

            # Minimum check: if we have no title and no case number, it's a fail
            if not meta.get("title") and not meta.get("case_number"):
                # One last try check if page content is just "không tìm thấy"
                if "không tìm thấy" in full_text.lower():
                    log.debug("Doc %s: Not found on portal", doc_id)
                return {}

            return meta
        except Exception as exc:
            log.warning("Final metadata extraction failed for doc %s: %s", doc_id, exc)
            return {"doc_id": doc_id}

            # Look for PDF link (5ta or 3ta)
            try:
                pdf_link = self._page.query_selector("a[href*='/5ta'], a[href*='/3ta']")
                if pdf_link:
                    meta["found_pdf_url"] = f"{self.BASE_URL}{pdf_link.get_attribute('href')}"
            except Exception:
                pass

            return meta
        except Exception as exc:
            log.warning("Metadata extraction failed for doc %s: %s", doc_id, exc)
            return {"doc_id": doc_id}

    # ------------------------------------------------------------------
    # Phase 3: PDF text extraction
    # ------------------------------------------------------------------

    def extract_pdf_text(self, doc_id: str, found_url: str = "") -> Optional[str]:
        """Download PDF and extract text. Returns None if failed or PDF missing."""
        # 1. Try determined PDF URL first if provided
        urls_to_try = []
        if found_url:
            urls_to_try.append(found_url)
        
        # 2. Try the primary 3ta pattern
        urls_to_try.append(f"{self.BASE_URL}/3ta{doc_id}t1cvn/")
        
        for pdf_url in urls_to_try:
            try:
                log.info("Downloading PDF: %s", pdf_url)
                # Use browser context for requests to carry over cookies/session
                response = self._page.request.get(pdf_url, timeout=30000, headers={
                    "Referer": f"{self.BASE_URL}/{doc_id}.aspx"
                })
                
                if response.status == 200 and b"%PDF" in response.body()[:100]:
                    doc = fitz.open(stream=response.body(), filetype="pdf")
                    text = ""
                    for page in doc:
                        text += page.get_text()
                    doc.close()
                    return text
                else:
                    log.debug("PDF download for %s (%s) returned status %d or invalid content", 
                              doc_id, pdf_url, response.status)
            except Exception as exc:
                log.debug("PDF download error for %s (%s): %s", doc_id, pdf_url, exc)
                continue
        
        return None

    # ------------------------------------------------------------------
    # Full pipeline
    # ------------------------------------------------------------------

    def crawl_document(self, doc_id: str, title_hint: str = "") -> Optional[dict]:
        """Crawl a single document: metadata + PDF text."""
        display = title_hint[:60] if title_hint else "(no title)"
        log.info("Crawling doc %s: %s", doc_id, display)

        # Step 1: Detail Metadata
        meta = self.get_detail_metadata(doc_id)
        if not meta.get("title"):
            log.warning("Skipping doc %s: No metadata found", doc_id)
            return None

        # Step 2: PDF Text
        body = self.extract_pdf_text(doc_id, found_url=meta.get("found_pdf_url", ""))
        if not body or len(body.strip()) < 50:
            log.info("Skipping doc %s: PDF missing or empty", doc_id)
            return None

        return {
            "id": doc_id,
            "title": meta.get("title", title_hint),
            "case_number": meta.get("case_number", ""),
            "date": meta.get("date", ""),
            "trial_level": meta.get("trial_level", ""),
            "case_type": meta.get("case_type", ""),
            "court": meta.get("court", ""),
            "case_summary": meta.get("case_summary", ""),
            "legal_relation": meta.get("legal_relation", ""),
            "url": meta.get("url", self.DETAIL_URL_TPL.format(doc_id=doc_id)),
            "body": body,
        }

    def crawl(
        self,
        case_type: str = "all",
        case_level: str = "all",
        doc_type: str = "all",
        max_pages: int = 5,
        limit: Optional[int] = None,
        batch_size: int = 20,
        strategy: str = "search",
    ) -> None:
        """
        Full crawl pipeline.
        
        Strategies:
            - 'search': Use the search form (default)
            - 'homepage': Scrape the latest from homepage
            - 'probe': Probe sequential IDs
        """
        self._start_browser()
        try:
            docs = []
            
            if strategy == "search":
                docs = self.get_listing(
                    case_type=case_type, 
                    case_level=case_level,
                    doc_type=doc_type,
                    max_pages=max_pages
                )
                if not docs:
                    log.warning("Search failed, trying homepage fallback …")
                    if not self._navigate(self.BASE_URL):
                        pass
                    time.sleep(2)
                    docs = self._parse_listing_page()

            elif strategy == "homepage":
                if self._navigate(self.BASE_URL):
                    time.sleep(2)
                    docs = self._parse_listing_page()

            elif strategy == "probe":
                start_id = self.FALLBACK_RECENT_ID
                count = limit or 50
                log.info("Probing IDs starting from %d backwards …", start_id)
                docs = [{"doc_id": str(start_id - i), "title": ""} for i in range(count)]

            if not docs:
                log.error("No documents found with strategy: %s", strategy)
                return

            if limit:
                docs = docs[:limit]

            log.info("Will process %d documents", len(docs))
            # ... rest of the method ...

            batch: list[dict] = []
            batch_num = 1
            processed = 0
            failed = 0

            for i, stub in enumerate(docs):
                result = self.crawl_document(stub["doc_id"], stub.get("title", ""))

                if result:
                    batch.append(result)
                    processed += 1
                else:
                    failed += 1

                if len(batch) >= batch_size:
                    self._save_batch(batch_num, batch, case_type)
                    batch_num += 1
                    batch = []

                if (i + 1) % 5 == 0 or (i + 1) == len(docs):
                    log.info(
                        "Progress: %d/%d (OK: %d, fail: %d)",
                        i + 1, len(docs), processed, failed,
                    )

                time.sleep(self.delay)

            if batch:
                self._save_batch(batch_num, batch, case_type)

            log.info("Done! OK: %d, Failed: %d, Total: %d", processed, failed, len(docs))

        finally:
            self._stop_browser()

    def _save_batch(self, batch_num: int, results: list[dict], case_type: str) -> None:
        """Save a batch of results."""
        filename = os.path.join(
            self.data_dir, f"congbobanan_{case_type}_batch_{batch_num}.json"
        )
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        log.info("Saved %d docs to %s", len(results), filename)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Crawl court judgments from congbobanan.toaan.gov.vn"
    )
    parser.add_argument(
        "--case-type",
        choices=list(CongBoBanAnCrawler.CASE_TYPES.keys()),
        default="all",
        help="Filter by case type (default: all)",
    )
    parser.add_argument(
        "--case-level",
        choices=list(CongBoBanAnCrawler.CASE_LEVELS.keys()),
        default="all",
        help="Filter by trial level (e.g. phuc_tham, giam_doc_tham)",
    )
    parser.add_argument(
        "--doc-type",
        choices=list(CongBoBanAnCrawler.DOC_TYPES.keys()),
        default="all",
        help="Filter by document type (ban_an, quyet_dinh)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=5,
        help="Max listing pages to crawl (default: 5)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Max documents to process",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=20,
        help="Save every N documents (default: 20)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="Delay between requests (default: 2.0s)",
    )
    parser.add_argument(
        "--output-dir",
        default="data/raw/congbobanan",
        help="Output directory",
    )

    parser.add_argument(
        "--strategy",
        choices=["search", "homepage", "probe"],
        default="search",
        help="Crawl strategy (default: search)",
    )

    args = parser.parse_args()

    crawler = CongBoBanAnCrawler(data_dir=args.output_dir, delay=args.delay)
    crawler.crawl(
        case_type=args.case_type,
        case_level=args.case_level,
        doc_type=args.doc_type,
        max_pages=args.max_pages,
        limit=args.limit,
        batch_size=args.batch_size,
        strategy=args.strategy,
    )


if __name__ == "__main__":
    main()
