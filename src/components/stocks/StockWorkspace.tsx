'use client';

import { Suspense, useEffect, useState } from 'react';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import { useSearchParams } from 'next/navigation';
import { PageHeading } from '@/components/shared/PageHeading';
import { marketDataService } from '@/services/marketDataService';
import { newsService, StockSentimentData } from '@/services/newsService';
import { StockAnalysis } from '@/types/market';
import { isDemoModeEnabled } from '@/lib/api';
import { formatINR } from '@/lib/utils';

const IndexFocus = dynamic(() => import('./IndexStockFocus'));
const SearchPanel = dynamic(() => import('@/components/trading/StockSearchPanel'));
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
        <div><p className="text-sm text-[var(--text-muted)]">Technical direction</p><p className="text-xl font-semibold">{usable ? a?.trend : 'Insufficient data'}</p><p className="text-xs">Analysis generated: {a?.analysisTimestamp || 'Unavailable'}</p></div>
      </div>
      {!a && <p role="status">Stock analysis is unavailable. News may still be available below; retry with Refresh stock.</p>}
    </section>
    <section className={panel}>
      <h3 className="text-lg font-semibold">Potential price range</h3>
      <p className="text-sm text-[var(--text-muted)]">Existing model scenarios, conditional on market data and triggers. These are not guaranteed targets or calibrated win probabilities. Forecast horizon is not supplied by the current API.</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-lg bg-emerald-500/10 p-4"><p>Upside scenario</p><p className="text-xl font-semibold">{usable ? `${money(a?.expectedHigh?.min)} – ${money(a?.expectedHigh?.max)}` : 'Insufficient data'}</p><p className="text-sm">{usable ? a?.outlookChanges?.bullishConfirmation : 'Requires usable market observations.'}</p></div>
        <div className="rounded-lg bg-rose-500/10 p-4"><p>Downside scenario</p><p className="text-xl font-semibold">{usable ? `${money(a?.expectedLow?.min)} – ${money(a?.expectedLow?.max)}` : 'Insufficient data'}</p><p className="text-sm">{usable ? a?.outlookChanges?.bearishConfirmation : 'Requires usable market observations.'}</p></div>
      </div>
    </section>
    <div className="grid gap-5 xl:grid-cols-2">
      <section className={panel}><h3 className="text-lg font-semibold">Price history</h3>{usable && a?.chartData ? <HistoryChart data={a.chartData} /> : <p>Historical market data unavailable.</p>}</section>
      <section className={panel}><h3 className="text-lg font-semibold">AI research explanation</h3><p className="text-sm leading-relaxed">{usable ? a?.aiInsights?.explanation || 'Explanation unavailable.' : 'Insufficient data for an evidence-based explanation.'}</p>{usable && a?.aiInsights?.qualificationPillars?.map(p => <div key={p.pillar} className="border-t border-[var(--border-subtle)] pt-2 text-sm"><strong>{p.pillar}: {p.status}</strong><p>{p.explanation}</p></div>)}</section>
    </div>
    <section className={panel}><h3 className="text-lg font-semibold">Technical indicators</h3><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{usable && a?.technicalIndicators ? Object.entries(a.technicalIndicators).map(([key, i]) => <div key={key} className="rounded-lg border border-[var(--border-subtle)] p-3"><p className="font-medium">{i.name || key}</p><p>{i.currentValue ?? 'Unavailable'} · {i.signal || 'Unavailable'}</p><p className="text-sm text-[var(--text-muted)]">{i.interpretation}</p></div>) : <p>Indicators unavailable.</p>}</div></section>
    <div className="grid gap-5 lg:grid-cols-2">
      <section className={panel}><h3 className="text-lg font-semibold">Support, resistance & volume</h3>{usable && a?.supportResistance?.map((level, index) => <p key={`${level.label}-${index}`} className="text-sm">{level.label}: {money(level.price)} · {level.strength}</p>)}<p className="text-sm">Observed volume: {a?.volumeAnalysis?.currentVolume || 'Unavailable'}</p><p className="text-sm">Volume trend: {usable ? a?.volumeAnalysis?.volumeTrend || 'Unavailable' : 'Unavailable'}</p><p className="text-xs text-[var(--text-muted)]">Volume does not identify institutional buyers or sellers.</p></section>
      <section className={panel}><h3 className="text-lg font-semibold">Risks & invalidation</h3>{risks.length ? <ul className="list-disc pl-5 space-y-2 text-sm">{risks.map(r => <li key={r}>{r}</li>)}</ul> : <p>Risk assessment unavailable; absence of listed risks does not mean low risk.</p>}{usable && a?.aiInsights?.invalidationTriggers?.map((r, i) => <p key={i} className="text-sm">Invalidation: {r}</p>)}</section>
    </div>
    <section className={panel}><h3 className="text-lg font-semibold">Company news & sentiment</h3><p className="text-sm">Bullish: {news?.bullishCount ?? '—'} · Bearish: {news?.bearishCount ?? '—'} · Neutral: {news?.neutralCount ?? '—'}</p>{news?.articles?.length ? news.articles.map(article => <article key={article.id} className="border-t border-[var(--border-subtle)] pt-3"><a href={/^https?:\/\//i.test(article.url) ? article.url : undefined} target="_blank" rel="noopener noreferrer" className="font-medium text-[var(--accent-blue)]">{article.headline}</a><p className="text-xs">{article.source} · {article.publishedAt} · {article.sentiment}</p></article>) : <p>No news evidence available for this stock.</p>}</section>
  </div>;
}

function Workspace() {
  const params = useSearchParams();
  const symbol = (params.get('symbol') || '').trim().toUpperCase();
  const index = params.get('index') === 'BANKNIFTY' ? 'BANKNIFTY' : 'NIFTY50';
  const search = params.get('view') === 'search' || !!params.get('q');
  const scanner = params.get('view') === 'news';
  return <main className="mx-auto max-w-7xl space-y-6 pb-12">
    <PageHeading title="Stock intelligence" description="Price, news sentiment, technical evidence and conditional scenarios in one workspace." />
    <nav aria-label="Stock workspace views" className="flex flex-wrap gap-3 text-sm">
      <Link aria-current={!scanner && !symbol ? 'page' : undefined} className="rounded-lg border px-4 py-2" href={`/stocks?index=${index}`}>Index movers</Link>
      <Link className="rounded-lg border px-4 py-2" href="/stocks?view=search">Search all stocks</Link>
      {symbol && <Link aria-current={!scanner ? 'page' : undefined} className="rounded-lg border px-4 py-2" href={`/stocks?symbol=${encodeURIComponent(symbol)}&index=${index}`}>{symbol} research</Link>}
      <Link aria-current={scanner ? 'page' : undefined} className="rounded-lg border px-4 py-2" href={`/stocks?view=news${symbol ? `&symbol=${encodeURIComponent(symbol)}` : ''}`}>All-market news & timelines</Link>
    </nav>
    {scanner ? <Scanner /> : symbol ? /^[A-Z0-9&_.-]{1,30}$/.test(symbol) ? <Research key={symbol} symbol={symbol} /> : <p role="alert">Invalid stock symbol. Use Find a stock.</p> : search ? <SearchPanel key={params.get('q') || ''} /> : <IndexFocus />}
  </main>;
}
export default function StockWorkspace() { return <Suspense fallback={<p role="status">Loading stock workspace…</p>}><Workspace /></Suspense>; }
