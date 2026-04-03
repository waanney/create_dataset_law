# VnExpress Law Crawler & Legal Dataset Generator

This project is designed to crawl legal news from VnExpress and transform them into a high-quality, anonymized Q&A dataset suitable for Legal AI research and Q1 journal publications.

## Project Structure

```text
.
├── crawler/
│   └── vnexpress_crawler.py     # Main crawler script
├── data/
│   ├── raw/                      # Raw JSON files from crawler
│   ├── processed/                # Generated JSONL and CSV datasets
│   └── prompt/
│       └── legal_gen_prompt.txt # English LLM generation prompt
├── generator.py                 # LLM-powered dataset generator
├── jsonl_to_csv.py              # Utility to convert JSONL to CSV
└── README.md                    # This file
```

## Features

- **Robust Crawling**: Automatically fetches legal news articles from VnExpress, including titles, dates, and full text.
- **LLM Integration**: Uses Gemini or GPT-4o to transform raw news into structured legal situations.
- **Q&A Format**: Automatically generates a "Situation" with a legal question and a corresponding "Answer".
- **Anonymization**: AI-driven anonymization of personal names (Mr. A, Ms. B, etc.) for privacy compliance.
- **Q1 Standard**: Includes Legal Reasoning, Law Citations, and Complexity levels for academic rigor.

## Installation

```bash
pip install requests beautifulsoup4 google-generativeai openai
```

## Usage

### 1. Crawl Raw Data
```bash
# In the project root or crawler directory
python crawler/vnexpress_crawler.py
```
This will save raw JSON files into `data/raw/`.

### 2. Generate Legal Dataset
Use an LLM provider to transform the raw data:

**Using Gemini:**
```bash
python generator.py --provider gemini --key YOUR_API_KEY --limit 5
```

**Using OpenAI:**
```bash
python generator.py --provider openai --key YOUR_API_KEY --limit 5
```

### 3. Convert to CSV
```bash
python jsonl_to_csv.py --input data/processed/legal_dataset_gemini.jsonl --output dataset_final.csv
```

## Dataset Schema

| Column | Description |
| :--- | :--- |
| **situation** | Anonymized facts ending with a legal question. |
| **answer** | Direct legal answer based on the judgment. |
| **legal_reasoning** | Logical explanation of the law application. |
| **law_applied** | Concise citations (e.g., "Article X of Law Y"). |
| **complexity_level** | Simple / Medium / Complex. |
| **original_source** | Original news article URL. |

## License
This project is for research purposes. Please respect VnExpress's terms of service and copyright when using the crawled data.
