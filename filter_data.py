import json
import os
import re
import argparse

class LegalFilter:
    def __init__(self):
        # Keywords that indicate legal context or trial results
        self.keywords = [
            r"Điều \d+", 
            r"Bộ luật", 
            r"Luật [A-ZÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚĂĐĨŨƠƯ]", 
            r"xét xử", 
            r"khởi tố", 
            r"truy tố", 
            r"tuyên án", 
            r"VKSND", 
            r"TAND", 
            r"bị cáo", 
            r"bị hại", 
            r"cơ quan điều tra", 
            r"Hội đồng xét xử",
            r"án phạt",
            r"vi phạm pháp luật",
            r"tội danh"
        ]
        self.pattern = re.compile("|".join(self.keywords), re.IGNORECASE)

    def is_legal(self, text: str) -> bool:
        if not text or text == "N/A":
            return False
        return bool(self.pattern.search(text))

def filter_files(input_dir, output_dir):
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    legal_filter = LegalFilter()
    raw_files = [f for f in os.listdir(input_dir) if f.endswith(".json")]
    
    total_articles = 0
    kept_articles = 0
    
    for filename in raw_files:
        input_path = os.path.join(input_dir, filename)
        output_path = os.path.join(output_dir, filename)
        
        with open(input_path, 'r', encoding='utf-8') as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                print(f"Error decoding {filename}")
                continue
                
            filtered_data = []
            for item in data:
                total_articles += 1
                # Check both title and body for legal context
                content_to_check = f"{item.get('title', '')} {item.get('body', '')}"
                if legal_filter.is_legal(content_to_check):
                    filtered_data.append(item)
                    kept_articles += 1
            
            if filtered_data:
                with open(output_path, 'w', encoding='utf-8') as out_f:
                    json.dump(filtered_data, out_f, ensure_ascii=False, indent=4)
                print(f"Filtered {filename}: {len(filtered_data)}/{len(data)} kept.")
            else:
                print(f"Filtered {filename}: 0/{len(data)} kept. Skipping file.")

    print(f"\nFiltering complete.")
    print(f"Total articles scanned: {total_articles}")
    print(f"Total articles kept: {kept_articles}")
    print(f"Filtered data saved in: {output_dir}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Filter raw legal articles")
    parser.add_argument("--input", default="data/raw", help="Input directory (raw data)")
    parser.add_argument("--output", default="data/filtered", help="Output directory (filtered data)")
    args = parser.parse_args()
    
    filter_files(args.input, args.output)
