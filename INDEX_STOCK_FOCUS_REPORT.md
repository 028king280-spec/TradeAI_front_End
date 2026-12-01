# NIFTY / BANK NIFTY stock focus — 1 December 2026

Implemented on the existing latest-code consolidation worktree (`codex/unified-stock-workspace`, upstream content snapshot 71e3b4d). Earlier uncommitted changes preserved. No push or merge.

## Added

- `/stocks` defaults to an index-constituent movers view; switch NIFTY 50 / BANK NIFTY, filter rising/falling stocks, filter company/symbol, and open the existing unified stock research view.
- Search-all and all-market News Scanner remain explicit alternate views; the scanner itself is not index-filtered.
- GET `/api/stocks/index-focus?index=NIFTY50|BANKNIFTY` is read-only. It returns membership provenance, quote source/timestamps, missing reasons and partial breadth coverage.
- Fixed official NSE Indices CSV URLs; strict identity/schema/duplicate validation; no hardcoded constituent list or fallback prices. Membership describes the currently retrieved snapshot, not historical membership or an invented effective date. Source document date is unavailable.
- Read-only configured provider quotes, capped at 3 concurrent requests and a 10-second batch budget, with existing cached quotes preferred. Result cache 30 seconds, membership cache one hour, source failure cache one minute. No polling added in the frontend; concurrent frontend mounts share an in-flight request.
- Live quotes older than 5 minutes, future/naive timestamps, missing provenance, non-finite prices/changes and mock/synthetic quotes do not qualify. EOD requires the expected session date. In pre-market, an earlier EOD session can be excluded conservatively.
- Movers rank by absolute daily percentage change. Breadth counts advancing/declining/unchanged among usable observations only. Unavailable observations remain visible under All constituents.

## Scope limits

This is a constituent price-mover view, not a validated multivariate trend ranking. Relative-volume baselines, synchronized benchmark-relative strength, official current weights and weighted index-point contribution are not implemented. No model scores, execution, production ML or index prediction logic were modified. Existing research provides indicators/news after selecting a stock. Prediction output stays disabled in this endpoint.

Sources used by the adapter:
- https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv
- https://www.niftyindices.com/IndexConstituent/ind_niftybanklist.csv

Actual source probe: BANKNIFTY download parsed 14 rows; NIFTY50 timed out at the probe's five-second timeout. Runtime adapter allows twelve seconds and returns UNAVAILABLE on failure. Quote-provider coverage was not established in an end-to-end live session. No full-universe or prediction-accuracy claim is made.

## Validation

- 7 isolated unittest cases PASS: CSV identity/count/duplicates; live freshness/future time; mock/synthetic/missing/non-finite observations; EOD session; sorting and partial breadth; read-only API and invalid-index validation; source-failure empty response.
- TypeScript and changed stock-component ESLint PASS.
- Next.js production build PASS.
- Existing production route smoke test rerun for compatibility.
- Browser interaction tests remain blocked by missing executable, as documented in STOCK_WORKSPACE_CONSOLIDATION_REPORT.md.

The previous consolidation report's statement of an empty backend diff applied before this extension. This extension adds the isolated focus service and GET route; options/paper-trading and protected baseline files remain untouched relative to the latest upstream snapshot.
