'use client';

import { Suspense, useEffect, useState } from 'react';
import StockPicker from './StockPicker';
import dynamic from 'next/dynamic';
import { useSearchParams } from 'next/navigation';
import { PageHeading } from '@/components/shared/PageHeading';
import { marketDataService } from '@/services/marketDataService';
import { newsService, StockSentimentData } from '@/services/newsService';
import { StockAnalysis } from '@/types/market';
import { isDemoModeEnabled } from '@/lib/api';
import { formatINR } from '@/lib/utils';

const Scanner = dynamic(() => import('@/components/trading/Top10NewsScanner').then(m => m.Top10NewsScanner));
const HistoryChart = dynamic(() => import('./StockHistoryChart'), { ssr: false });
const money = (value: number | null | undefined) => typeof value === 'number' && Number.isFinite(value) && value > 0 ? formatINR(value) : 'Unavailable';
const panel = 'rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3';

type Analysis = StockAnalysis & { dataTimestamp?: string };
type Result = { analysis: Analysis | null; sentiment: StockSentimentData | null };
// Deduplicate concurrent mounts only. No cached quote is silently re-labelled live.
const pending = new Map<string, Promise<Result>>();
function loadStock(symbol: string): Promise<Result> {
  const existing = pending.get(symbol);
  if (existing) return existing;
  const request = Promise.allSettled([
    marketDataService.getStockAnalysis(symbol), newsService.getStockSentiment(symbol),
  ]).then(([analysis, sentiment]) => ({
    analysis: analysis.status === 'fulfilled' ? analysis.value : null,
    sentiment: sentiment.status === 'fulfilled' ? sentiment.value : null,
  })).finally(() => pending.delete(symbol));
  pending.set(symbol, request);
  return request;
}

function Research({ symbol }: { symbol: string }) {
  const [result, setResult] = useState<Result | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    loadStock(symbol).then(data => {
      if (active) { setResult(data); setLoading(false); }
    });
    return () => { active = false; };
  }, [symbol, refresh]);
  const a = result?.analysis;
  const news = result?.sentiment;
  const rawQuote = news?.priceMetrics;
  const quote = rawQuote && rawQuote.currentPrice > 0 ? rawQuote : undefined;
  // Prefer the existing timestamp-preserving quote pipeline. Analysis can still
  // be read if the news endpoint fails; its timestamp is labelled separately.
  const price = quote?.currentPrice ?? a?.currentPrice;
  const status = quote?.dataStatus ?? a?.dataStatus ?? 'UNAVAILABLE';
  const observed = quote?.originalQuoteTimestamp ?? a?.dataTimestamp;
  const demo = /MOCK|SYNTHETIC|DEMO/i.test(status) || isDemoModeEnabled();
  const usable = !!a && !demo && ['LIVE', 'VERIFIED_LIVE', 'EOD', 'VERIFIED_EOD', 'MARKET_CLOSED'].includes((a.dataStatus || '').toUpperCase());
  const risks = [...new Set([...(a?.outlookChanges?.risks || []), ...(a?.aiInsights?.risks || []), ...(news?.riskFactors || [])])];
  if (loading) return <p role="status" className={panel}>Loading research for {symbol}…</p>;
  return <div className="space-y-5">
    <section className={panel}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div><p className="text-sm text-[var(--text-muted)]">{a?.companyName || news?.companyName || symbol}</p><h2 className="text-2xl font-semibold">{symbol}</h2></div>
        <button className="rounded-lg border px-4 py-2 text-sm" onClick={() => { setLoading(true); setRefresh(n => n + 1); }}>Refresh stock</button>
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <div><p className="text-sm text-[var(--text-muted)]">{quote?.priceLabel || 'Latest available price'}</p><p className="text-3xl font-semibold">{demo ? 'Demo data — not a market quote' : money(price)}</p><p className="text-xs">{status} · {quote?.quoteSource || 'Source not supplied'}</p><p className="text-xs">Quote time: {observed || 'Unavailable'}</p></div>
        <div><p className="text-sm text-[var(--text-muted)]">News sentiment</p><p className="text-xl font-semibold">{news?.totalArticles ? news.overallSentiment : 'Insufficient evidence'}</p><p className="text-sm">{news?.totalArticles || 0} articles · sentiment is not factual verification</p></div>
        <div><p className="text-sm text-[var(--text-muted)]">Stock trend</p><p className="text-xl font-semibold">{usable ? a?.trend : 'Insufficient data'}</p><p className="text-xs">Analysis generated: {a?.analysisTimestamp || 'Unavailable'}</p></div>
      </div>
      <div className="rounded-lg bg-[var(--bg-surface-elevated)] p-4 text-sm"><strong>Volume:</strong> {usable ? a?.volumeAnalysis?.currentVolume || 'Unavailable' : 'Unavailable'} · {usable ? a?.volumeAnalysis?.volumeTrend || 'Trend unavailable' : 'Trend unavailable'}<p className="mt-2"><strong>Overall picture:</strong> {usable ? `Price trend is ${a?.trend?.toLowerCase() || 'unavailable'}. ${news?.totalArticles ? `News mood is ${news.overallSentiment.toLowerCase()}. Read both together; they can disagree.` : 'There is not enough news to confirm the sentiment.'}` : 'Market data is insufficient for an overall assessment.'}</p></div>
      {!a && <p role="status">Stock analysis is unavailable. News may still be available below; retry with Refresh stock.</p>}
    </section>
    <div className="grid gap-5 xl:grid-cols-2">
      <section className={panel}><h3 className="text-lg font-semibold">Price history</h3>{usable && a?.chartData ? <HistoryChart data={a.chartData} /> : <p>Historical market data unavailable.</p>}</section>
      <section className={panel}><h3 className="text-lg font-semibold">Industry / sector</h3><p className="text-xl font-semibold">{a?.sectorAnalysis?.sectorName || a?.sector || 'Unavailable'}</p><p>Sector trend: {usable ? a?.sectorAnalysis?.sectorTrend || 'Unavailable' : 'Unavailable'}</p><p>Stock vs sector: {usable ? a?.sectorAnalysis?.relativeStrength || 'Unavailable' : 'Unavailable'}</p><p className="text-sm">{usable ? a?.sectorAnalysis?.stockVsSector : 'Sector comparison needs usable market data.'}</p><p className="text-xs text-[var(--text-muted)]">Reported analysis context; sector source timestamp is not supplied by the current API.</p></section>
    </div>
    <section className={panel}><h3 className="text-lg font-semibold">News sentiment & headlines</h3><p className="text-sm">Bullish: {news?.bullishCount ?? '—'} · Bearish: {news?.bearishCount ?? '—'} · Neutral: {news?.neutralCount ?? '—'}</p>{news?.articles?.length ? news.articles.map(article => <article key={article.id} className="border-t border-[var(--border-subtle)] pt-3"><a href={/^https?:\/\//i.test(article.url) ? article.url : undefined} target="_blank" rel="noopener noreferrer" className="font-medium text-[var(--accent-blue)]">{article.headline}</a><p className="text-xs">{article.source} · {article.publishedAt} · {article.sentiment}</p></article>) : <p>No news evidence available for this stock.</p>}</section>
    <details className={panel}><summary className="cursor-pointer font-medium">More analysis: indicators, ranges & risks</summary>      <section className={panel}><h3 className="text-lg font-semibold">AI research explanation</h3><p className="text-sm leading-relaxed">{usable ? a?.aiInsights?.explanation || 'Explanation unavailable.' : 'Insufficient data for an evidence-based explanation.'}</p>{usable && a?.aiInsights?.qualificationPillars?.map(p => <div key={p.pillar} className="border-t border-[var(--border-subtle)] pt-2 text-sm"><strong>{p.pillar}: {p.status}</strong><p>{p.explanation}</p></div>)}</section>    <section className={panel}>
      <h3 className="text-lg font-semibold">Potential price range</h3>
      <p className="text-sm text-[var(--text-muted)]">Existing model scenarios, conditional on market data and triggers. These are not guaranteed targets or calibrated win probabilities. Forecast horizon is not supplied by the current API.</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-lg bg-emerald-500/10 p-4"><p>Upside scenario</p><p className="text-xl font-semibold">{usable ? `${money(a?.expectedHigh?.min)} – ${money(a?.expectedHigh?.max)}` : 'Insufficient data'}</p><p className="text-sm">{usable ? a?.outlookChanges?.bullishConfirmation : 'Requires usable market observations.'}</p></div>
        <div className="rounded-lg bg-rose-500/10 p-4"><p>Downside scenario</p><p className="text-xl font-semibold">{usable ? `${money(a?.expectedLow?.min)} – ${money(a?.expectedLow?.max)}` : 'Insufficient data'}</p><p className="text-sm">{usable ? a?.outlookChanges?.bearishConfirmation : 'Requires usable market observations.'}</p></div>
      </div>
    </section>
    <section className={panel}><h3 className="text-lg font-semibold">Technical indicators</h3><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{usable && a?.technicalIndicators ? Object.entries(a.technicalIndicators).map(([key, i]) => <div key={key} className="rounded-lg border border-[var(--border-subtle)] p-3"><p className="font-medium">{i.name || key}</p><p>{i.currentValue ?? 'Unavailable'} · {i.signal || 'Unavailable'}</p><p className="text-sm text-[var(--text-muted)]">{i.interpretation}</p></div>) : <p>Indicators unavailable.</p>}</div></section>
    <div className="grid gap-5 lg:grid-cols-2">
      <section className={panel}><h3 className="text-lg font-semibold">Support, resistance & volume</h3>{usable && a?.supportResistance?.map((level, index) => <p key={`${level.label}-${index}`} className="text-sm">{level.label}: {money(level.price)} · {level.strength}</p>)}<p className="text-sm">Observed volume: {a?.volumeAnalysis?.currentVolume || 'Unavailable'}</p><p className="text-sm">Volume trend: {usable ? a?.volumeAnalysis?.volumeTrend || 'Unavailable' : 'Unavailable'}</p><p className="text-xs text-[var(--text-muted)]">Volume does not identify institutional buyers or sellers.</p></section>
      <section className={panel}><h3 className="text-lg font-semibold">Risks & invalidation</h3>{risks.length ? <ul className="list-disc pl-5 space-y-2 text-sm">{risks.map(r => <li key={r}>{r}</li>)}</ul> : <p>Risk assessment unavailable; absence of listed risks does not mean low risk.</p>}{usable && a?.aiInsights?.invalidationTriggers?.map((r, i) => <p key={i} className="text-sm">Invalidation: {r}</p>)}</section>
    </div>
</details>
  </div>;
}

function SimplePage({ initialSymbol, initialQuery, showScanner }: { initialSymbol: string; initialQuery: string; showScanner: boolean }) {
  const [symbol, setSymbol] = useState(initialSymbol);
  const [scannerOpen, setScannerOpen] = useState(showScanner);
  const selectStock = (value: string) => {
    if (/^[A-Z0-9&_.-]{1,30}$/.test(value)) setSymbol(value);
  };
  return <main className="mx-auto max-w-7xl space-y-6 pb-12">
    <PageHeading title="Stocks" description="Pick a stock. See its trend, news, volume, industry and chart together." />
    <StockPicker selected={symbol} onSelect={selectStock} initialQuery={initialQuery} />
    {symbol && /^[A-Z0-9&_.-]{1,30}$/.test(symbol) ? <section aria-label="Selected stock snapshot" className="border-t border-[var(--border-subtle)] pt-6"><Research key={symbol} symbol={symbol} /></section> : <p className={panel}>Select a stock above to see its complete snapshot here.</p>}
    <details open={scannerOpen} onToggle={event => setScannerOpen(event.currentTarget.open)} className={panel}><summary className="cursor-pointer text-sm font-medium">Detailed news scanner & timelines</summary>{scannerOpen && <Scanner />}</details>
  </main>;
}
function Workspace() {
  const params = useSearchParams();
  const initialSymbol = (params.get('symbol') || '').trim().toUpperCase();
  return <SimplePage key={`${initialSymbol}:${params.get('q') || ''}`} initialSymbol={initialSymbol} initialQuery={params.get('q') || ''} showScanner={params.get('view') === 'news'} />;
}
export default function StockWorkspace() { return <Suspense fallback={<p role="status">Loading stocks…</p>}><Workspace /></Suspense>; }
