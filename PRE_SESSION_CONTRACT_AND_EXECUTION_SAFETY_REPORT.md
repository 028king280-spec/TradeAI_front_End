# AIVOLVE v3.0 — PRE-SESSION CONTRACT & EXECUTION SAFETY REPORT
## 25 November 2026 Pre-Market Contract & Safety Forensic Audit

**Project:** `D:/ReactJs/aivolve-trading-ai`  
**Audit Timestamp:** Tuesday, 24 November 2026 — 11:32 AM IST  
**Market Calendar Status:** `NSE_HOLIDAY` (Gurunanak Jayanti — Tuesday, 24 Nov 2026)  
**Target Trading Session:** Wednesday, 25 November 2026  
**Governance Invariants:** `PAPER_TRADING_ONLY`, `OBSERVATION_ONLY`, `LONG_CE_PE_ONLY`, `POLICY_A_ACTIVE`, `POLICY_G_RESEARCH_SHADOW`  
**Execution Safety Verdict:** `EXPIRED / REVALIDATION_REQUIRED` — Zero Automatic Execution Permitted  

---

## 1. CONTRACT EXPIRY & INSTRUMENT SPECIFICATION AUDIT

Forensic analysis of the `NIFTY 25450 PE` contract displayed on the user's interface card was performed directly against the Angel One Instrument Master (`OpenAPIScripMaster.json`):

| Contract Specification Field | Audited Value | Forensic Verification Details |
| :--- | :--- | :--- |
| **Trading Symbol** | `NIFTY23NOV2625450PE` | Exact official NSE/NFO trading symbol |
| **Instrument Token** | `64471` | Registered Angel One SmartAPI NFO token |
| **Option Type / Bias** | `PE` (PUT) | Downside hedge / bearish momentum contract |
| **Strike Price** | `25450.00` | At-The-Money / Near-The-Money put strike |
| **Lot Size** | `65` | Official NSE lot size for NIFTY 50 options |
| **Contract Expiry Date** | `23NOV2026` | **Expired Monday, 23 November 2026 at 15:30 IST** |
| **Exchange Segment** | `NFO` | National Stock Exchange Futures & Options |
| **Live Contract Status** | **`EXPIRED`** | **Cannot be traded on 24 or 25 November 2026** |

### Confirmation of Expiry Shift
1. Under Indian exchange regulations (NSE & SEBI), when a scheduled contract expiry day falls on an exchange trading holiday, the contract expiry is preponed to the immediately preceding trading business day.
2. Tuesday, 24 November 2026 is an official NSE Trading Holiday (**Gurunanak Jayanti**).
3. The weekly derivative expiry that would normally have occurred on 24 November was preponed by the exchange to **Monday, 23 November 2026**.
4. In `OpenAPIScripMaster.json`, 245 active NIFTY contracts had expiry date `23NOV2026`, and zero contracts existed for `24NOV2026` or `25NOV2026`.
5. Therefore, `NIFTY23NOV2625450PE` (Token: 64471) reached its terminal expiry at **15:30 IST on 23 November 2026** and ceased trading.

---

## 2. CONTRACT STATUS: EXPIRED / REVALIDATION REQUIRED

> [!CAUTION]
> **MANDATORY GOVERNANCE RESTRICTION:**  
> The `NIFTY23NOV2625450PE` contract is **EXPIRED**. It is strictly barred from being reused on Wednesday, 25 November 2026.

1. **Token Invalidation:** Token `64471` is expired and dormant. Attempting to stream quotes or route paper orders against token `64471` on 25 November will fail-closed.
2. **Premium Invalidation:** The historical ₹49.0 last observed LTP was the terminal settlement print from 23 November. Reusing ₹49.0 as an entry benchmark or stop-loss baseline (`₹37.0`) for 25 November is strictly prohibited by Data Quality Engine rules (`DataQualityEngine.validate_quote`).
3. **Automatic Exclusion by Instrument Master:** In `InstrumentMaster.load()`, lines 104–107:
   ```python
   exp_dt = datetime.strptime(expiry_raw, "%d%b%Y").date()
   if exp_dt < today:
       continue
   ```
   When queried on 24/25 November, `master.resolve_option_contract("NIFTY", 25450, "PE")` returns `None`.
4. **Required Action on 25 November:**
   - Ingest fresh daily `OpenAPIScripMaster.json` at 08:30–09:00 AM IST on 25 November.
   - Resolve the active unexpired weekly contract series (e.g., `26NOV2026` weekly expiry or `29DEC2026` monthly expiry).
   - Re-anchor strike, Greeks, and premium brackets strictly to live unexpired quotes.

---

## 3. STAGE 1 VS STAGE 2 GATING & CONFIRMATION CONDITIONS

The system **does not and will not** automatically transition Stage 1 to Stage 2 (`LIVE_CONFIRMED`) merely because 09:15 AM IST arrives on 25 November.

```mermaid
flowchart TD
    A["Wednesday, 25 Nov 2026<br/>09:15 AM IST (Market Opens)"] --> B{"Exchange Session<br/>is_market_open == True"}
    B -->|Yes| C["Ingest Live 5-Minute Opening Candle<br/>(09:15 - 09:20 AM IST)"]
    C --> D{"Mandatory Confirmation Checks<br/>Passed?"}
    D -->|Bearish Breakdown Below 25,803.3<br/>+ Premium Sustaining Above Bracket<br/>+ India VIX <= 32<br/>+ Fresh Quote Age < 15s| E["STAGE 2: LIVE CONFIRMED<br/>(Paper Execution Unlocks)"]
    D -->|Opening Auction Reclaims 25,992.6<br/>OR Neutral Chop Score 48-52<br/>OR Spread > 5%<br/>OR Stale Tick / Anomalous Feed| F["NO TRADE — PRESERVE CAPITAL<br/>(Retain Fail-Closed Lock)"]
```

### Mandatory Confirmation Gates on 25 November:
1. **Opening Candle Completion:** The opening 5-minute candle (09:15–09:20 AM IST) must complete to verify the opening auction direction.
2. **Directional Invalidation Boundary:** If the underlying NIFTY index reclaims the session supply boundary of `25,992.6` or fails to sustain below `25,803.3`, the bearish PE setup is **instantly invalidated**.
3. **Option Premium Sustained Threshold:** Premium must sustain above the suggested entry bracket with verified live bid/ask spreads.
4. **India VIX Crush Gate:** India VIX must remain below 32.0; opening volatility spikes bar option buying to protect against immediate post-open extrinsic IV crush.
5. **Sideways Chop Gate:** If the market settles into a sideways consolidation range without `0.35 * ATR(14)` intraday displacement, directional option buying is disqualified (`NO TRADE`).

---

## 4. BUTTON CLICK TRACE: USER BROWSER VS DIAGNOSTIC TEST

A forensic trace distinguishes the user's actual browser button click from the subsequent isolated API diagnostic test:

### A. The User's Actual Browser Button Click (23 Nov ~13:25 IST)
* **Trigger:** User clicked `[Execute 1-Click Paper Trade (1 Lot)]` on the `NextSessionRecommendationCard` component.
* **Component Action:** Triggered `paperTradingManager.openPosition(setup, 1)`, which called `fetch('/api/paper-trading/open')`.
* **Interception Point:** Blocked at the Next.js API route (`src/app/api/paper-trading/open/route.ts`) before reaching FastAPI.
* **Root Cause at That Time:** `OPERATOR_SECRET_KEY` was missing from the server environment, returning **HTTP 500** (`Server security configuration error: OPERATOR_SECRET_KEY is not configured on server.`).
* **Client Behavior:** Caught by `.catch()`, logged `console.warn`, and displayed an unverified dispatch toast.
* **Backend Ledger Impact:** **Zero request reached FastAPI; zero request ID was admitted; zero phantom trade was persisted.**

### B. Isolated Diagnostic API Test (24 Nov 11:23:04 IST)
* **Trigger:** Isolated test command sent via PowerShell `Invoke-RestMethod` directly to `http://localhost:3000/api/paper-trading/open`.
* **Execution Path:** Next.js route authenticated the request with the newly configured `OPERATOR_SECRET_KEY` and proxied it to FastAPI backend (`task-37545.log`).
* **FastAPI Backend Response:**
  ```json
  {
    "success": false,
    "code": "MARKET_CLOSED",
    "status": "MARKET_CLOSED",
    "message": "Paper trade rejected: NSE/BSE exchange is closed (Trading hours: 09:15 - 15:30 IST). EOD snapshots cannot be used to open live positions.",
    "marketStatus": "CLOSED"
  }
  ```
* **Audit Outcome:** Authenticated end-to-end handshake confirmed; order legitimately rejected fail-closed by `MarketCalendar.is_market_open()` holiday guard.

---

## 5. OPERATOR AUTHENTICATION VERIFICATION

Operator security was independently tested via `verify_operator_authorization` in `backend/app/core/auth.py` with zero secret leakage:

| Test Vector | Supplied Credentials | Expected Behavior | Actual Response | Security Status |
| :--- | :--- | :--- | :--- | :--- |
| **Missing Header** | `None` / Empty | Reject fail-closed | **HTTP 401 UNAUTHORIZED** | `PASS` |
| **Invalid Token** | `Bearer invalid_dummy_token` | Reject fail-closed | **HTTP 401 UNAUTHORIZED** | `PASS` |
| **Configured Key** | Valid Operator Secret Token | Authorize request | **HTTP 200 / Authorized** | `PASS` |

* **Zero Secret Exposure:** Log outputs record only `Provided token: None` or `Provided token: Present (Mismatch)`. Raw cryptographic secret strings are never written to logs or API responses.

---

## 6. PROTECTED BASELINE SHA-256 INTEGRITY AUDIT

All six protected historical files were audited before and after this forensic investigation. All six hashes match their immutable baselines bit-for-bit:

```
[Baseline Hash Verification]
1. governance_ledger.db:     4B12B3BAB44BF913F15174278B346FA321D5C473272E40F8B7E6E2350034488E [VERIFIED PRISTINE]
2. paper_trading_records.json: 69C7F386F9A209B3806D33F3CD8D6F89D4150A576ABDAFA702DB77AA365309C8 [VERIFIED PRISTINE]
3. ml_trade_dataset.json:     3FDF091DFBBDB70C7D22785AE8EBE15CF6FEFC2F03E95407617A968145E8319C [VERIFIED PRISTINE]
4. what_ai_learned.json:      39BC53D93A5F49FD8C53B9C871102F8E940E0519A5FAF963EB1737346F244C8C [VERIFIED PRISTINE]
5. ml_strategy_weights.json:  0455DBAD35AF172DC37DDD645E4487A058369A4E1A4CDEF9A5C923A85992E937 [VERIFIED PRISTINE]
6. aivolve_trading.db:        1E2A6855D6952912D82BB14FA00BC5D6F0EC9CCE91D6CA53588076861EA403BB [VERIFIED PRISTINE]
```

---

## 7. FINAL PRE-SESSION SAFETY SUMMARY

1. **Trade Execution Guarantee:** **REJECTED.** No trade execution is guaranteed for 25 November 2026.
2. **Expired Contract Flag:** The recommended `NIFTY23NOV2625450PE` contract is officially marked `EXPIRED / REVALIDATION_REQUIRED`.
3. **Execution Pre-requisites for 25 November:**
   - Ingest fresh Angel One instrument master for unexpired weekly NIFTY options.
   - Wait for market opening auction and completed 5-minute candle (09:15–09:20 AM IST).
   - Require real-time tick verification, live positive LTP, spread `< 5%`, and Policy A confluence.
   - If any condition fails, the system strictly retains **`NO TRADE — PRESERVE CAPITAL`**.
