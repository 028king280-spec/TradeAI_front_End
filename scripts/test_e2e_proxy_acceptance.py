import hmac
import hashlib
import json
import time
import urllib.request
import urllib.error

SESSION_SECRET = "aivolve-cryptographic-session-secret-key-32b"
BASE_URL = "http://127.0.0.1:3000/api/paper-trading/open"

def generate_signed_token(user_id="trader_accept_01", offset_ms=0):
    ts = str(int(time.time() * 1000) + offset_ms)
    payload = f"{user_id}.{ts}"
    sig = hmac.new(SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"

def send_request(headers=None, payload=None):
    if headers is None:
        headers = {}
    if "Content-Type" not in headers:
        headers["Content-Type"] = "application/json"
    
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(BASE_URL, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req) as resp:
            status = resp.status
            body = json.loads(resp.read().decode("utf-8"))
            return status, body
    except urllib.error.HTTPError as e:
        status = e.code
        body = json.loads(e.read().decode("utf-8"))
        return status, body
    except Exception as e:
        return 0, {"error": str(e)}

def main():
    print("=== STARTING NEXT.JS ROUTE ACCEPTANCE TESTS ===")
    
    # 1. Missing session header
    print("\n[TEST 1] Missing session credentials...")
    status, body = send_request(headers={}, payload={"contract": "NIFTY29DEC2625450PE"})
    print(f"Status: {status}, Body: {body}")
    assert status == 401, f"Expected 401, got {status}"
    assert body.get("code") == "USER_UNAUTHORIZED"
    print("PASS: Rejects missing session with HTTP 401 USER_UNAUTHORIZED")

    # 2. Forged / invalid session token
    print("\n[TEST 2] Forged / invalid session token...")
    bad_token = "trader_accept_01.1732431000000.baddeadbeefsignature1234567890abcdef"
    status, body = send_request(headers={"X-AIVOLVE-USER-SESSION": bad_token}, payload={"contract": "NIFTY29DEC2625450PE"})
    print(f"Status: {status}, Body: {body}")
    assert status == 401, f"Expected 401, got {status}"
    assert body.get("code") in ("USER_UNAUTHORIZED", "SESSION_EXPIRED")
    print("PASS: Rejects forged session token with HTTP 401 USER_UNAUTHORIZED")

    # 2b. Expired session token
    print("\n[TEST 2B] Expired session token (48h old)...")
    expired_token = generate_signed_token("trader_accept_01", offset_ms=-(48 * 3600 * 1000))
    status, body = send_request(headers={"X-AIVOLVE-USER-SESSION": expired_token}, payload={"contract": "NIFTY29DEC2625450PE"})
    print(f"Status: {status}, Body: {body}")
    assert status == 401, f"Expected 401, got {status}"
    assert body.get("code") in ("SESSION_EXPIRED", "USER_UNAUTHORIZED")
    print("PASS: Rejects expired session token with HTTP 401 SESSION_EXPIRED")

    # 3. Cross-site request
    print("\n[TEST 3] Cross-site request...")
    valid_token = generate_signed_token("trader_accept_01")
    status, body = send_request(
        headers={"X-AIVOLVE-USER-SESSION": valid_token, "sec-fetch-site": "cross-site"},
        payload={"contract": "NIFTY29DEC2625450PE"}
    )
    print(f"Status: {status}, Body: {body}")
    assert status == 403, f"Expected 403, got {status}"
    assert body.get("code") == "CSRF_BLOCKED"
    print("PASS: Rejects cross-site request with HTTP 403 CSRF_BLOCKED")

    # 3b. Account mismatch
    print("\n[TEST 3B] Cross-account mismatch attempt...")
    status, body = send_request(
        headers={"X-AIVOLVE-USER-SESSION": valid_token},
        payload={"contract": "NIFTY29DEC2625450PE", "accountId": "malicious_different_account"}
    )
    print(f"Status: {status}, Body: {body}")
    assert status == 403, f"Expected 403, got {status}"
    assert body.get("code") == "CROSS_ACCOUNT_PROHIBITED"
    print("PASS: Rejects account mismatch with HTTP 403 CROSS_ACCOUNT_PROHIBITED")

    # 4. Valid session, expired contract (NIFTY23NOV2625450PE)
    print("\n[TEST 4] Valid session, expired contract (NIFTY23NOV2625450PE)...")
    status, body = send_request(
        headers={"X-AIVOLVE-USER-SESSION": valid_token},
        payload={
            "symbol": "NIFTY 50",
            "contract": "NIFTY23NOV2625450PE",
            "contract_symbol": "NIFTY23NOV2625450PE",
            "strike": 25450,
            "option_type": "PE",
            "expiry": "23NOV2026",
            "price": 49.0,
            "lots": 1,
            "quantity": 65
        }
    )
    print(f"Status: {status}, Body: {body}")
    assert status == 422, f"Expected 422, got {status}"
    assert body.get("code") == "CONTRACT_EXPIRED"
    assert "has already expired" in body.get("message", "") or "expired" in body.get("message", "").lower()
    print("PASS: Gateway blocks expired contract with HTTP 422 CONTRACT_EXPIRED")

    # 5. Valid session, unexpired contract (NIFTY29DEC2625450PE)
    print("\n[TEST 5] Valid session, unexpired contract (NIFTY29DEC2625450PE)...")
    status, body = send_request(
        headers={"X-AIVOLVE-USER-SESSION": valid_token},
        payload={
            "symbol": "NIFTY 50",
            "contract": "NIFTY29DEC2625450PE",
            "contract_symbol": "NIFTY29DEC2625450PE",
            "strike": 25450,
            "option_type": "PE",
            "expiry": "29DEC2026",
            "price": 85.0,
            "lots": 1,
            "quantity": 65,
            "requestId": f"req_accept_{int(time.time())}"
        }
    )
    print(f"Status: {status}, Body: {body}")
    # Proxy succeeds! Response is from backend FastAPI (e.g. MARKET_CLOSED safety gate on holiday/off-hours or success)
    assert status == 200, f"Expected 200 from backend, got {status}"
    assert "code" in body or "success" in body
    # Notice: the operator key was NEVER leaked in the response body
    body_str = json.dumps(body)
    assert "OPERATOR_SECRET_KEY" not in body_str
    assert "aivolve-operator-authorized-key" not in body_str
    print("PASS: Proxied cleanly to FastAPI, received backend response, zero secret leakage!")

    print("\nALL 5 END-TO-END NEXT.JS ROUTE ACCEPTANCE TESTS PASSED!")

if __name__ == "__main__":
    main()
