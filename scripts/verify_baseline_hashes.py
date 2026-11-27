import hashlib
import sys
import os

files = {
    'backend/app/data/governance_ledger.db': '4B12B3BAB44BF913F15174278B346FA321D5C473272E40F8B7E6E2350034488E',
    'backend/app/data/paper_trading_records.json': '69C7F386F9A209B3806D33F3CD8D6F89D4150A576ABDAFA702DB77AA365309C8',
    'backend/app/data/ml_trade_dataset.json': '3FDF091DFBBDB70C7D22785AE8EBE15CF6FEFC2F03E95407617A968145E8319C',
    'backend/app/data/what_ai_learned.json': '39BC53D93A5F49FD8C53B9C871102F8E940E0519A5FAF963EB1737346F244C8C',
    'backend/app/data/ml_strategy_weights.json': '0455DBAD35AF172DC37DDD645E4487A058369A4E1A4CDEF9A5C923A85992E937',
    'backend/aivolve_trading.db': '1E2A6855D6952912D82BB14FA00BC5D6F0EC9CCE91D6CA53588076861EA403BB'
}

all_match = True
for rel_path, expected_hash in files.items():
    if not os.path.exists(rel_path):
        print(f"MISSING: {rel_path}")
        all_match = False
        continue
    with open(rel_path, 'rb') as fp:
        actual_hash = hashlib.sha256(fp.read()).hexdigest().upper()
    if actual_hash == expected_hash:
        print(f"VERIFIED PRISTINE: {rel_path} -> {actual_hash}")
    else:
        print(f"TAMPERED! {rel_path} Expected: {expected_hash} Got: {actual_hash}")
        all_match = False

if all_match:
    print("\nSUCCESS: All 6 protected baseline files are 100% PRISTINE.")
    sys.exit(0)
else:
    print("\nFAILURE: One or more protected files failed verification.")
    sys.exit(1)
