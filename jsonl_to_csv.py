import json
import csv
import os
import argparse

def jsonl_to_csv(jsonl_path, csv_path):
    if not os.path.exists(jsonl_path):
        print(f"Error: The file {jsonl_path} does not exist.")
        return
    
    with open(jsonl_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
        if not lines:
            print("The JSONL file is empty.")
            return
        data = [json.loads(line) for line in lines if line.strip()]
        
        # The generator now saves one nested object per article: 
        # {"situation": "...", "entries": [{"complexity_level": "...", ...}, ...]}
        
        # Flatten the data
        flattened_data = []
        for article in data:
            situation = article.get('situation', '')
            original_source = article.get('original_source', '')
            court = article.get('court', '')
            case_type = article.get('case_type', '')
            trial_level = article.get('trial_level', '')
            entries = article.get('entries', [])
            
            for entry in entries:
                row = entry.copy()
                row['situation'] = situation
                row['original_source'] = original_source
                row['court'] = court
                row['case_type'] = case_type
                row['trial_level'] = trial_level
                
                # Join law_applied list into a single string for CSV
                if isinstance(row.get('law_applied'), list):
                    row['law_applied'] = "; ".join(row['law_applied'])
                
                flattened_data.append(row)
        
        # Define canonical headers in a logical order
        headers = [
            "complexity_level", 
            "legal_category",
            "case_type",
            "trial_level",
            "court",
            "situation", 
            "question",
            "answer", 
            "legal_reasoning", 
            "law_applied", 
            "original_source"
        ]
            
        with open(csv_path, 'w', encoding='utf-8-sig', newline='') as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=headers, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(flattened_data)



    print(f"Successfully converted {jsonl_path} to {csv_path}")
    
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Convert JSONL file to CSV format.")
    parser.add_argument("--input", default="data/processed/legal_dataset.jsonl", help="Path to the input JSONL file.")
    parser.add_argument("--output", default="data/processed/legal_dataset.csv", help="Path to the output CSV file.")
    args = parser.parse_args()
    
    jsonl_to_csv(args.input, args.output)