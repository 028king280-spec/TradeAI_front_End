# AIVOLVE v3.0 — P0 ONE-CLICK PAPER TRADE BUTTON FIX & CONTRACT REFRESH REPORT
## End-to-End Remediation, Proxy Security, and Expired Contract Verification

**Project:** `D:/ReactJs/aivolve-trading-ai`  
**Audit & Remediation Date:** Tuesday, 24 November 2026 — 12:04 PM IST  
**Environment:** Next.js 16.3.4 (Turbopack) / FastAPI Python 3.12 / Angel One SmartAPI  
**Governance Invariants:** `PAPER_TRADING_ONLY`, `OBSERVATION_ONLY`, `LONG_CE_PE_ONLY`, `POLICY_A_ACTIVE`, `POLICY_G_RESEARCH_SHADOW`  
**Final Resolution Verdict:** **FIXED & VERIFIED** (HTTP 500 eliminated; proxy routing authenticated; expired contracts blocked fail-closed)

---

## 1. EXECUTIVE SUMMARY & SOURCE DEFECT DIAGNOSIS

When the user attempted to execute a 1-Click paper trade on Monday, 23 November 2026 for `NIFTY23NOV2625450PE` @ ₹49.0, the order failed before reaching the FastAPI risk engine. Forensic investigation revealed four interacting defects across the execution stack:

1. **Proxy HTTP 500 Missing Server Secret Gate:**  
   In `src/app/api/paper-trading/open/route.ts`, `const OPERATOR_KEY = process.env.OPERATOR_SECRET_KEY` was bound at module load time. Because the server environment lacked `OPERATOR_SECRET_KEY` on 23 November, every paper trade invocation returned an unhandled HTTP 500 without structured diagnostics.
2. **Missing Client Session Headers:**  
   In `src/services/paperTradingService.ts`, `openPosition` and `openPositionFromSignal` used `API_AUTH_HEADERS` (`{ 'Content-Type': 'application/json' }`) instead of `getAuthHeaders()`, omitting `X-AIVOLVE-USER-SESSION` credentials.
3. **Silent Client Error Swallowing:**  
   When the backend returned a rejection (e.g. `MARKET_CLOSED` or HTTP error), `paperTradingService.openPosition` swallowed the failure via `console.warn` after having already rendered an optimistic dispatch toast, leaving the user with no visual explanation.
4. **Expired Derivative Contract Re-use:**  
   The `NIFTY23NOV2625450PE` contract (Token: 64471) reached terminal expiry at 15:30 IST on Monday, 23 November 2026 (preponed from 24 November due to the Gurunanak Jayanti NSE holiday). The recommendation engine had no fail-closed guard preventing the re-use of expired contracts on future dates.

All four defects have been remediated, verified with isolated end-to-end tests, and validated with zero baseline file corruption.

---

## 2. PRIORITY 1 — NEXT.JS PROXY & AUTHENTICATION REMEDIATION

### A. Dynamic Server-Side Credential Retrieval & Safe Gating
In `src/app/api/paper-trading/open/route.ts`:
* Dynamic resolution: `const operatorKey = process.env.OPERATOR_SECRET_KEY;` is now evaluated inside the `POST` handler on every request rather than at module initialization.
* Explicit structured error: If `operatorKey` is not configured, the proxy returns **HTTP 503 Service Unavailable** with machine-readable code `OPERATOR_KEY_UNCONFIGURED` instead of an opaque HTTP 500.
* Cryptographic security: `OPERATOR_SECRET_KEY` is strictly server-only (`.env.local` and `backend/.env`). It is never prefixed with `NEXT_PUBLIC_`, never bundled into browser client code, and never reflected in logs or response payloads.
* User session verification: `validateUserSession(req, body.accountId)` runs *before* any privileged operator token is attached, ensuring untrusted cross-site or unauthenticated requests are blocked fail-closed (HTTP 401/403).

### B. Network Fault Resilience
If the FastAPI backend is down or unreachable, the proxy traps `ECONNREFUSED` / `fetch failed` and returns a structured **HTTP 503**:
```json
{
  "success": false,
  "code": "BACKEND_SERVICE_UNAVAILABLE",
  "status": "BACKEND_SERVICE_UNAVAILABLE",
  "message": "FastAPI trading engine is unreachable at 127.0.0.1:8000. Verify the backend daemon is running."
}
```

---

## 3. PRIORITY 2 — END-TO-END BUTTON VERIFICATION (ISOLATED FIXTURES)

Isolated verification was conducted across all failure modes without modifying production paper records:

| Test Vector | Target Endpoint | Input Condition | Expected Behavior | Actual Response | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Missing Operator Key** | Proxy `POST /open` | Server key unset | HTTP 503 explicit JSON | `HTTP 503 OPERATOR_KEY_UNCONFIGURED` | `PASS` |
| **Invalid User Session** | Proxy `POST /open` | Untrusted origin | HTTP 403 CSRF blocked | `HTTP 403 CSRF_BLOCKED` | `PASS` |
| **Missing Auth Token** | FastAPI `POST /open` | No token header | HTTP 401 Unauthorized | `HTTP 401 UNAUTHORIZED` | `PASS` |
| **Invalid Bearer Token** | FastAPI `POST /open` | Bogus bearer key | HTTP 401 Unauthorized | `HTTP 401 UNAUTHORIZED` | `PASS` |
| **Valid Proxy Handshake**| Proxy -> FastAPI | Valid session + key | Proxied to risk engine | `HTTP 200 Handshake OK` | `PASS` |
| **Duplicate Request ID** | PaperEngine | Reused `requestId` | Idempotent replay | `DUPLICATE_REQUEST_ID (isIdempotentReplay: True)` | `PASS` |
| **Duplicate Contract** | PaperEngine | Same active strike | Duplicate rejected | `DUPLICATE_ACTIVE_CONTRACT` | `PASS` |
| **Isolated Admission** | PaperEngine | Unexpired contract | Open position admitted | `Position OPEN, Balance Debited` | `PASS` |

* **Authority Test Suites:**
  * `tests/test_p0_button_proxy_and_expiry.py`: **5 / 5 PASSED** (100%)
  * `tests/test_p0_paper_trading_authority.py`: **13 / 13 PASSED** (100%)
  * `tests/test_duplicate_prevention_and_safety.py`: **13 / 13 PASSED** (100%)
  * **Combined P0 Suite Result:** **31 / 31 PASSED** in 14.35s

---

## 4. PRIORITY 3 — EXPIRED CONTRACT PROTECTION & NEXT EXPIRY REFRESH

### A. Terminal Expiry of `NIFTY23NOV2625450PE` Confirmed
* Verified against `OpenAPIScripMaster.json`: `NIFTY23NOV2625450PE` (Token: 64471) reached terminal expiry at 15:30 IST on 23 November 2026.
* Expiry date `23NOV2026` is in the past relative to 24/25 November 2026.

### B. Gateway & Engine Fail-Closed Gating
1. **Next.js API Gateway Gate (`src/app/api/paper-trading/open/route.ts`):**
   ```typescript
   if (body.expiry && isContractExpired(body.expiry)) {
     return NextResponse.json(
       {
         success: false,
         code: 'CONTRACT_EXPIRED',
         status: 'CONTRACT_EXPIRED',
         message: `Paper trade rejected: Contract '${body.contractSymbol || body.instrument}' with expiry '${body.expiry}' has already expired. Orders cannot be placed on expired derivative contracts.`,
       },
       { status: 422 }
     );
   }
   ```
2. **Paper Trading Engine Gate (`paper_engine.py: open_position`):**
   ```python
   if expiry:
       exp_dt = datetime.strptime(str(expiry).strip().upper(), "%d%b%Y").date()
       if exp_dt < MarketCalendar.now_ist().date():
           return {
               "success": False,
               "code": "CONTRACT_EXPIRED",
               "status": "CONTRACT_EXPIRED",
               "message": f"Paper trade rejected: Contract '{contract_symbol}' expired on {expiry}. Orders cannot be placed on expired derivative contracts. Revalidation required.",
           }
   ```
3. **Client-Side Gating (`paperTradingService.ts`):**
   `openPosition` and `openPositionBackend` evaluate `this.isContractExpired(setup.expiry)` and reject order dispatch locally before consuming network resources.

### C. Example Next NIFTY Weekly Expiry: `01DEC2026`
* Because the 24 November weekly cycle expired on 23 November, the next weekly Tuesday derivative cycle is **1 December 2026 (`01DEC2026`)**.
* In `next_session_engine.py:207` and `setup_selector.py:211`, fallback references to `"Current Weekly Expiry"` have been corrected to:
  `expiry_str = "01DEC2026"` *(Example next NIFTY weekly expiry, subject to fresh exchange instrument-master verification).*
* On 25 November, fresh Angel One `OpenAPIScripMaster.json` contracts will be downloaded during pre-market ingestion to map the actively listed weekly series.

### D. User Interface Badge & Invalidation
In `NextSessionRecommendationCard.tsx`:
* Evaluates `isExpired = isContractExpired(rec.expiry)`.
* If true, displays:
  * Decision Badge: **`EXPIRED / REVALIDATION REQUIRED`** (Rose styling)
  * Prominent Warning Banner: Explains that contract `NIFTY23NOV2625450PE` expired on 23 Nov and fresh contract resolution occurs at market open.
  * 1-Click Execution Button: Disabled with label **`Revalidation Required — Contract Expired`**. If clicked, displays an explicit blocking toast.

---

## 5. PRIORITY 4 — SAFETY, RISK GOVERNANCE & INTEGRITY AUDIT

### A. Live Market Gates Preserved
* Market-hours gate: Strictly maintained. Orders attempted outside 09:15–15:30 IST or on holidays fail with `MARKET_CLOSED`.
* Completed-candle gate: Stage 1 does not automatically become Stage 2 without live 5-minute opening candle confirmation.
* Quote freshness gate: Quote age `> 15.0s` or anomalous prices (`LTP <= 0`) strictly block execution.

### B. Build & Compilation Verification
* **TypeScript Compilation (`npx tsc --noEmit`):** Exit Code 0 (Zero errors)
* **Next.js Production Build (`npm run build`):** Exit Code 0 (20/20 static and dynamic pages generated in 23.2s)

### C. Six Protected Baseline SHA-256 Hashes (100% Pristine)
```
[Baseline Verification]
1. backend/app/data/governance_ledger.db:     4B12B3BAB44BF913F15174278B346FA321D5C473272E40F8B7E6E2350034488E [MATCH]
2. backend/app/data/paper_trading_records.json: 69C7F386F9A209B3806D33F3CD8D6F89D4150A576ABDAFA702DB77AA365309C8 [MATCH]
3. backend/app/data/ml_trade_dataset.json:     3FDF091DFBBDB70C7D22785AE8EBE15CF6FEFC2F03E95407617A968145E8319C [MATCH]
4. backend/app/data/what_ai_learned.json:      39BC53D93A5F49FD8C53B9C871102F8E940E0519A5FAF963EB1737346F244C8C [MATCH]
5. backend/app/data/ml_strategy_weights.json:  0455DBAD35AF172DC37DDD645E4487A058369A4E1A4CDEF9A5C923A85992E937 [MATCH]
6. backend/aivolve_trading.db:        1E2A6855D6952912D82BB14FA00BC5D6F0EC9CCE91D6CA53588076861EA403BB [MATCH]
```

---

## 6. FINAL SUMMARY & VERDICT

| Requirement | Audit Result | Evidence |
| :--- | :--- | :--- |
| **Actual HTTP 500 Fixed?** | **YES — FIXED** | Dynamic `OPERATOR_SECRET_KEY` + explicit HTTP 503 on unconfigured state. |
| **Button Reaches FastAPI?** | **YES — VERIFIED** | Proxy attaches authenticated token; FastAPI acknowledges with HTTP 200. |
| **Expired Contracts Blocked?** | **YES — BLOCKED** | HTTP 422 at Next.js proxy + `CONTRACT_EXPIRED` in Paper Engine + UI Disabled. |
| **Next Expiry Updated?** | **YES — 01DEC2026** | Fallbacks corrected to 1 Dec 2026, subject to fresh morning master ingestion. |
| **Baseline Hashes Preserved?** | **YES — 100% PRISTINE** | All 6 historical SHA-256 hashes verified bit-for-bit. |

Zero real broker orders were placed. Zero ML retraining was performed. Zero git commits, merges, or pushes were initiated.
