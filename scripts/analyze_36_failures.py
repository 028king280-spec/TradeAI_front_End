import re
import os

log_path = r'C:\Users\Sourav Verma\.gemini\antigravity\brain\a47b88ae-3d04-471a-a671-adebd0b6ad2f\.system_generated\steps\38412\output.txt'

with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
    content = f.read()

# Extract short test summary info
failures = []
summary_match = re.search(r'=+ short test summary info =+(.*?)\n\d+ failed', content, re.DOTALL)
if summary_match:
    summary_text = summary_match.group(1)
    failures = [l.replace("FAILED ", "").strip() for l in summary_text.split('\n') if l.startswith("FAILED ")]
    print(f"Total failures: {len(failures)}")
    for i, f_id in enumerate(failures, 1):
        print(f"{i:2d}. {f_id}")
else:
    # Fallback to finding all lines starting with FAILED
    failures = re.findall(r'^FAILED (.*?)$', content, re.MULTILINE)
    print(f"Fallback extracted {len(failures)} failures.")
    for i, f_id in enumerate(failures, 1):
        print(f"{i:2d}. {f_id}")

print("\n--- DETAILED FAILURE INSPECTION ---")
failure_section_match = re.search(r'=+ FAILURES =+(.*?)=+ warnings summary =+', content, re.DOTALL)
if failure_section_match:
    failures_text = failure_section_match.group(1)
    # Split by headers like "___ test_name ___" or "___ TestClass.test_name ___"
    blocks = re.split(r'\n_{3,}\s*(.*?)\s*_{3,}\n', failures_text)
    block_map = {}
    for i in range(1, len(blocks), 2):
        b_name = blocks[i]
        b_body = blocks[i+1] if i+1 < len(blocks) else ""
        block_map[b_name] = b_body

    print(f"Found {len(block_map)} detailed error blocks.")

    # Match each failure to a block
    for i, f_id in enumerate(failures, 1):
        test_func = f_id.split("::")[-1]
        matching_block = None
        for b_name in block_map:
            if test_func in b_name or b_name in test_func:
                matching_block = block_map[b_name]
                break
        
        if matching_block:
            err_lines = [l.strip() for l in matching_block.split('\n') if l.strip().startswith('E ') or 'AssertionError' in l or 'KeyError' in l or 'TypeError' in l or 'AttributeError' in l]
            sample_err = " | ".join(err_lines[:3]) if err_lines else "Unknown error line"
            print(f"\n[{i:02d}] {f_id}")
            print(f"     Error: {sample_err}")
        else:
            print(f"\n[{i:02d}] {f_id}")
            print("     Error: Block not matched directly")
