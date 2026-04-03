"""
Dataset Generator for Legal Q&A pairs (OpenAI/Gemini).
Reads cleaned court judgments and uses LLM to generate 
structured question-answer pairs at multiple complexity levels.
"""

import json
import os
import time
import argparse
import re
import logging
from typing import Optional, List, Dict
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

# Try to import providers
try:
    import google.generativeai as genai
except ImportError:
    genai = None

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None


class DatasetGenerator:
    """Generate legal Q&A dataset from cleaned court judgments using LLM."""

    def __init__(
        self,
        prompt_path: str = "data/prompt/legal_gen_prompt.txt",
        output_dir: str = "data/processed",
    ):
        self.output_dir = output_dir
        self.prompt_path = prompt_path
        os.makedirs(output_dir, exist_ok=True)

        if not os.path.exists(prompt_path):
            raise FileNotFoundError(f"Prompt template not found at {prompt_path}")
            
        with open(prompt_path, "r", encoding="utf-8") as f:
            self.prompt_template = f.read()

    def _format_prompt(self, item: dict) -> str:
        """Format prompt with court judgment data."""
        # Prioritize body_cleaned for the prompt
        main_content = item.get("body_cleaned") or item.get("body") or ""
        
        return self.prompt_template.format(
            title=item.get("title", "N/A"),
            case_number=item.get("case_number", "N/A"),
            date=item.get("date", "N/A"),
            trial_level=item.get("trial_level", "N/A"),
            case_type=item.get("case_type", "N/A"),
            court=item.get("court", "N/A"),
            body=main_content,
            url=item.get("url", "N/A"),
        )

    def _truncate_body(self, body: str, max_chars: int = 25000) -> str:
        """Truncate body text to fit within LLM context limits."""
        if not body or len(body) <= max_chars:
            return body
        half = max_chars // 2
        return body[:half] + "\n\n[... content truncated for context limits ...]\n\n" + body[-half:]

    def _call_openai(self, api_key: str, prompt: str, model: str = "gpt-4-turbo") -> str:
        if OpenAI is None:
            raise ImportError("openai is not installed. Run: pip install openai")
        client = OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.1,
        )
        return response.choices[0].message.content

    def _call_gemini(self, api_key: str, prompt: str, model: str = "gemini-1.5-flash-latest") -> str:
        if genai is None:
            raise ImportError("google-generativeai is not installed.")
        genai.configure(api_key=api_key)
        m = genai.GenerativeModel(model)
        response = m.generate_content(
            prompt,
            generation_config=genai.GenerationConfig(
                response_mime_type="application/json",
            ),
        )
        return response.text

    def _parse_response(self, response_text: str) -> Optional[dict]:
        try:
            # Clean possible markdown formatting
            clean = re.sub(r"```json\s*|\s*```", "", response_text).strip()
            return json.loads(clean)
        except json.JSONDecodeError:
            logger.error("Failed to parse LLM response as JSON")
            return None

    def _get_processed_ids(self, filepath: str) -> set:
        processed_ids = set()
        if os.path.exists(filepath):
            with open(filepath, 'r', encoding='utf-8') as f:
                for line in f:
                    try:
                        record = json.loads(line)
                        # We use the 'id' from the situation or source
                        if "original_source" in record:
                            # Extract ID from URL if possible, or just use situational context
                            match = re.search(r'2ta(\d+)t1cvn', record["original_source"])
                            if match:
                                processed_ids.add(match.group(1))
                    except:
                        continue
        return processed_ids

    def process_dataset(
        self,
        input_file: str,
        provider: str,
        api_key: str,
        limit: Optional[int] = None,
        max_body_chars: int = 25000,
        model: Optional[str] = None
    ):
        provider = provider.lower()
        output_file = os.path.join(self.output_dir, f"legal_dataset_{provider}.jsonl")
        
        # Load processed IDs to avoid duplicates
        processed_ids = self._get_processed_ids(output_file)
        logger.info(f"Loaded {len(processed_ids)} already processed documents.")

        if not os.path.exists(input_file):
            logger.error(f"Input file {input_file} not found.")
            return

        count = 0
        failed = 0
        
        with open(input_file, 'r', encoding='utf-8') as f_in, \
             open(output_file, 'a', encoding='utf-8') as f_out:
            
            for line in f_in:
                if limit and count >= limit:
                    break
                
                try:
                    item = json.loads(line)
                except:
                    continue
                
                doc_id = str(item.get('id', ''))
                if doc_id in processed_ids:
                    continue
                
                title = item.get("title", "N/A")
                body = item.get("body_cleaned") or item.get("body") or ""
                
                if not body or len(body) < 200:
                    logger.warning(f"Skipping {doc_id} (body too short)")
                    continue

                logger.info(f"[{count+1}] Generating Q&A for: {title[:60]}...")
                
                # Truncate for prompt
                item_copy = item.copy()
                item_copy["body"] = self._truncate_body(body, max_body_chars)
                prompt = self._format_prompt(item_copy)

                try:
                    if provider == "openai":
                        m = model or "gpt-4-turbo"
                        response_text = self._call_openai(api_key, prompt, model=m)
                    else:
                        m = model or "gemini-1.5-flash-latest"
                        response_text = self._call_gemini(api_key, prompt, model=m)
                    
                    parsed = self._parse_response(response_text)
                    if parsed:
                        # Append source ID for tracking if not present
                        parsed["doc_id"] = doc_id
                        f_out.write(json.dumps(parsed, ensure_ascii=False) + "\n")
                        f_out.flush()
                        count += 1
                        logger.info("  ✓ Success")
                    else:
                        failed += 1
                except Exception as e:
                    logger.error(f"  ✗ API Error: {e}")
                    failed += 1
                    time.sleep(2)  # Avoid tight loop on rate limits
                
                time.sleep(1) # Basic safety

        logger.info(f"Finished. Generated: {count}, Failed: {failed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Legal Dataset Generator (LLM)")
    parser.add_argument("--provider", choices=["openai", "gemini"], required=True)
    parser.add_argument("--key", help="API Key (or use environment variable)")
    parser.add_argument("--input", default="data/processed/congbobanan_cleaned.jsonl")
    parser.add_argument("--limit", type=int, help="Number of docs to process")
    parser.add_argument("--model", help="Specific model name (e.g. gpt-4o-mini)")
    
    args = parser.parse_args()
    
    key = args.key or os.environ.get("OPENAI_API_KEY") or os.environ.get("OPEN_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not key:
        print("Error: API Key MUST be provided via --key or environment variable.")
        exit(1)
        
    gen = DatasetGenerator()
    gen.process_dataset(
        input_file=args.input,
        provider=args.provider,
        api_key=key,
        limit=args.limit,
        model=args.model
    )
