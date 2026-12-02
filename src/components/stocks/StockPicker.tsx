'use client';
import { useEffect, useState } from 'react';
import { newsService, IntradayTopStocksResponse } from '@/services/newsService';
import { fetchFocus, Focus } from './IndexStockFocus';

type Row = { symbol: string; companyName: string; detail: string };
let pendingNews: Promise<IntradayTopStocksResponse | null> | null = null;
function trending() {
  if (!pendingNews) pendingNews = newsService.getIntradayTopStocks('all', 20).finally(() => { pendingNews = null; });
  return pendingNews;
}
export default function StockPicker({ selected, onSelect, initialQuery = '' }: { selected: string; onSelect: (symbol: string) => void; initialQuery?: string }) {
  const [query, setQuery] = useState(initialQuery);
  const [news, setNews] = useState<IntradayTopStocksResponse | null>(null);
  const [index, setIndex] = useState<Focus | null>(null);
  const [newsLoading, setNewsLoading] = useState(true);
  const [indexLoading, setIndexLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    trending().then(value => { if (active) setNews(value); }).catch(() => { if (active) setNews(null); }).finally(() => { if (active) setNewsLoading(false); });
    fetchFocus('NIFTY50').then(value => { if (active) setIndex(value); }).catch(() => { if (active) setIndex(null); }).finally(() => { if (active) setIndexLoading(false); });
    return () => { active = false; };
  }, [revision]);
  const filter = (rows: Row[]) => rows.filter(row => `${row.symbol} ${row.companyName}`.toLowerCase().includes(query.trim().toLowerCase()));
  const newsRows = filter((news?.stocks || []).map(row => ({ symbol: row.symbol, companyName: row.companyName, detail: `${row.sentiment.replaceAll('_', ' ')} news · ${row.articlesCount} articles` })));
  const niftyRows = filter((index?.items || []).map(row => ({ symbol: row.symbol, companyName: row.companyName, detail: row.available && row.changePercent !== null ? `${row.changePercent > 0 ? '+' : ''}${row.changePercent.toFixed(2)}% · ${row.dataStatus}` : 'Quote unavailable' })));
  const cards = (rows: Row[]) => <div className="flex gap-3 overflow-x-auto pb-3" role="group" aria-label="Choose a stock">{rows.map(row => <button key={row.symbol} type="button" aria-pressed={selected === row.symbol} onClick={() => onSelect(row.symbol)} className={`min-w-44 max-w-60 shrink-0 rounded-xl border p-4 text-left transition-colors ${selected === row.symbol ? 'border-[var(--accent-blue)] bg-[var(--accent-blue-bg)]' : 'border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-[var(--accent-blue)]'}`}><span className="block font-semibold">{row.symbol}</span><span className="block truncate text-xs text-[var(--text-muted)]">{row.companyName}</span><span className="mt-2 block text-xs">{row.detail}</span></button>)}</div>;
  return <div className="space-y-5">
    <div className="flex flex-wrap gap-3"><input aria-label="Find a stock" placeholder="Search these stocks…" value={query} onChange={event => setQuery(event.target.value)} className="min-w-0 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3" /><button disabled={newsLoading || indexLoading} onClick={() => { setNewsLoading(true); setIndexLoading(true); setRevision(n => n + 1); }} className="rounded-xl border px-4 py-2 disabled:opacity-50">Refresh lists</button></div>
    <section aria-labelledby="trending-title"><h2 id="trending-title" className="text-lg font-semibold">Trending stocks</h2><p className="mb-3 text-sm text-[var(--text-muted)]">In the news today — bullish and bearish together. News activity is not a confirmed price trend.</p>{newsLoading ? <p role="status">Loading trending stocks…</p> : newsRows.length ? cards(newsRows) : <p>{news?.stocks?.length ? 'No matching stocks.' : 'Trending news data is currently unavailable.'}</p>}</section>
    <section aria-labelledby="nifty-title"><h2 id="nifty-title" className="text-lg font-semibold">NIFTY 50 stocks</h2><p className="mb-3 text-sm text-[var(--text-muted)]">Select a company to see its complete snapshot below.</p>{indexLoading ? <p role="status">Loading NIFTY 50 stocks…</p> : niftyRows.length ? cards(niftyRows) : <p>{index?.items?.length ? 'No matching stocks.' : 'Official NIFTY 50 list is currently unavailable. You can still select a trending stock.'}</p>}</section>
  </div>;
}
