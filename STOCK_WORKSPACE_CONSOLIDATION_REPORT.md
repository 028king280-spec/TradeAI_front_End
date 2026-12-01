# Stock workspace consolidation — 1 December 2026

## Latest source and preservation

GitHub main was inspected at `71e3b4d906e34cf0eadf8c75ab2782fe707407cc`, two commits after the existing local `d0b109d` checkout. Direct Git fetch was unavailable. The GitHub connector compare returned 115 changed/added files; all 115 were retrieved at the pinned SHA and materialized in a separate worktree, preserving all other local worktrees. Local baseline commit `32b8eb2` records this upstream content snapshot; it is not the original upstream commit ancestry. Branch: `codex/unified-stock-workspace`.

No merge or push was performed. For eventual integration, apply only the consolidation diff after this snapshot baseline to upstream `71e3b4d` or a reviewed newer revision. Do not merge the snapshot commit as if it were upstream history.

## Result

- `/stocks` is the primary stock workspace, with search, selected-company research and on-demand News Scanner tabs.
- Selected stock research combines existing price metadata, news sentiment/articles, technical indicators, support/resistance, historical chart, AI explanation, risk/invalidation and conditional upside/downside ranges.
- `/search?q=...`, `/stocks/[symbol]` and `/ai-insights?symbol=...` redirect while preserving the query/symbol.
- Sidebar and header search lead into the primary workspace. Index sentiment retains its matrix and options panel.
- Removed the unused StockSentimentCalculator and replaced the duplicate detail/AI screens. Hardcoded watchlist prices, manufactured 52-week ranges, static peer prices and the old separate stock AI screen are no longer rendered by those routes.
- News Scanner, Top 10 views and forensic timeline implementation remain intact.

## Load control

Search waits 300 ms after typing; obsolete search results are ignored. Selected-stock analysis and sentiment calls run concurrently and share in-flight requests across concurrent component mounts. No automatic research polling was added. The scanner and chart are lazy-loaded. Search, company research and scanner are not mounted simultaneously. The index sentiment request is only made for its visible view.

This is structural request/bundle reduction, not a measured production CPU, latency or throughput improvement. The two existing backend endpoints may still perform overlapping provider work; provider-level deduplication was not changed.

## Evidence boundaries

No predictive models, model weights, paper execution, broker permissions or backend code were changed relative to the latest snapshot. No combined score or calibrated probability is displayed by the new stock research screen. Existing API scenarios are labelled conditional, with the missing forecast horizon stated explicitly. Missing/stale/unavailable analysis suppresses scenarios and indicators; missing chart periods do not substitute another period. Quote timestamps and analysis generation timestamps are labelled separately. EOD quote labels are retained. Demo data is flagged and cannot produce research scenarios in the new detail view.

Existing backend model explanations and News Scanner ranking logic were not independently validated or rewritten. This work does not establish prediction accuracy or verified news truth. Production data-provider connectivity was not exercised.

## Validation

- `next build --webpack`: PASS; 23 static pages generated, stock and legacy routes compiled.
- `tsc --noEmit --pretty false`: PASS.
- ESLint on changed frontend files: PASS.
- `git diff --check`: PASS.
- `node scripts/tests/stock-routes.cjs` against the production build: PASS; three legacy redirects and `/stocks` server rendering.
- `scripts/tests/stock-workspace.cjs`: supplied isolated Playwright fixtures for request counts, EOD label, refresh, query preservation, mobile overflow and runtime errors. NOT PASSED here: Playwright browser binary was absent and the system Chromium launcher pointed to a missing binary. Run after installing Playwright Chromium, or set CHROMIUM_PATH to a working executable, following a production build.
- Backend diff relative to snapshot: empty. Trading/baseline files were not modified by consolidation. No production ML or broker actions were run.

## Remaining checks before deployment

Run browser interaction tests and visually review desktop/mobile layouts with connected provider data. Confirm quote freshness, conditional forecast horizon and actual upstream provider request counts. A separate backend evidence-validation task is still required for authoritative filing verification and validated forecasts; this frontend consolidation does not complete that foundation.
