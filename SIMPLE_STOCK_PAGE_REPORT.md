# Simple stock page — 2 December 2026

Remote main was checked against c177215 and was identical. Changes are on local branch codex/simple-stock-page, based on the preserved local content snapshot of that merged revision. No push/merge was performed for this follow-up.

## User flow

One /stocks page: Trending stocks first, NIFTY 50 stocks second. Both rows remain visible when selecting a stock. Stock buttons update the snapshot below without navigation. A single text filter applies to both lists; bullish and bearish news candidates are shown together.

The snapshot shows price and quote time/status, news sentiment, stock trend, volume and a plain-language overall picture, chart, industry/sector context and news headlines. Detailed AI explanation, indicators, conditional ranges and risk factors are collapsed under More analysis. The full news scanner/timelines remain available in an on-page disclosure, fetched only when expanded. Legacy search/detail/AI links still redirect into this page.

Trending means the existing news scanner's all-direction candidates, up to 20. It is labelled news activity, not a validated whole-market trend ranking. NIFTY 50 uses the existing official-membership endpoint. Lists fail independently, so a source outage need not block the other list or a deep-linked stock. No new composite score, prediction model, backend methodology or broker behavior was introduced. Sector data is existing analysis context with its missing source timestamp disclosed.

## Validation

- Production Next.js webpack build: PASS.
- TypeScript: PASS.
- Changed-component ESLint and git diff --check: PASS.
- Production route smoke tests: PASS (3 legacy redirects and the stock-page server-rendered Suspense fallback, not hydrated browser behavior).
- Browser fixture updated to cover both lists and in-place selection; execution BLOCKED because Playwright's Chromium executable is missing. Mobile overflow/click behavior is not claimed verified.

Changed files: StockWorkspace.tsx, StockPicker.tsx, IndexStockFocus.tsx (export shared request/types), two route/browser smoke scripts, and this report. No backend changes in this follow-up.
