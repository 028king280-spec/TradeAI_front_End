'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';

type Member = { symbol: string; companyName: string; sector: string; currentPrice: number | null; changePercent: number | null; available: boolean; dataStatus: string; source: string | null; sourceTimestamp: string | null; missingReason: string | null };
export type Focus = { index: string; dataStatus: string; missingReason?: string; source: string; membershipRetrievedAt?: string; items: Member[]; coverage?: {total:number;available:number;advancing:number;declining:number;unchanged:number}; limitation?: string };
const pending = new Map<string, Promise<Focus>>();
export function fetchFocus(index: string) {
  const existing = pending.get(index);
  if (existing) return existing;
  const request = fetch(`/api/stocks/index-focus?index=${index}`, {signal: AbortSignal.timeout(30000)})
    .then(async response => { if (!response.ok) throw Error('Index data unavailable'); const body = await response.json(); if (!body.success) throw Error('Index data unavailable'); return body.data as Focus; })
    .finally(() => pending.delete(index));
  pending.set(index, request);
  return request;
}
export default function IndexStockFocus() {
  const params = useSearchParams();
  const index = params.get('index') === 'BANKNIFTY' ? 'BANKNIFTY' : 'NIFTY50';
  return <FocusView key={index} index={index} />;
}
function FocusView({index}: {index:string}) {
  const [data,setData] = useState<Focus | null>(null);
  const [error,setError] = useState('');
  const [loading,setLoading] = useState(true);
  const [refresh,setRefresh] = useState(0);
  const [filter,setFilter] = useState('ALL');
  const [query,setQuery] = useState('');
  useEffect(()=>{
    let active=true;
    fetchFocus(index).then(value=>{if(active)setData(value);}).catch(()=>{if(active)setError('Could not load index members and quotes. Retry when the provider is available.');}).finally(()=>{if(active)setLoading(false);});
    return ()=>{active=false;};
  },[index,refresh]);
  const rows = (data?.items || []).filter(m => (!query || `${m.symbol} ${m.companyName}`.toLowerCase().includes(query.toLowerCase())) && (filter === 'ALL' || (m.available && (filter === 'BULLISH' ? (m.changePercent || 0) > 0 : (m.changePercent || 0) < 0))));
  return <section className="space-y-5">
    <div className="flex flex-wrap gap-3"><Link aria-current={index==='NIFTY50'?'page':undefined} className="rounded-lg border px-4 py-2" href="/stocks?index=NIFTY50">NIFTY 50</Link><Link aria-current={index==='BANKNIFTY'?'page':undefined} className="rounded-lg border px-4 py-2" href="/stocks?index=BANKNIFTY">BANK NIFTY</Link><button disabled={loading} className="rounded-lg border px-4 py-2" onClick={()=>{setLoading(true);setError('');setRefresh(n=>n+1);}}>Refresh movers</button></div>
    <div className="card-terminal p-5 space-y-3"><h2 className="text-xl font-semibold">{index==='NIFTY50'?'NIFTY 50':'BANK NIFTY'} constituent movers</h2><p className="text-sm">Ranked by absolute daily price change. Rising/falling price alone does not confirm a sustained trend. Open a stock for indicators, news sentiment and conditional scenarios.</p>{data?.coverage && <p>Quote coverage: {data.coverage.available}/{data.coverage.total} · Advancing: {data.coverage.advancing} · Declining: {data.coverage.declining} · Unchanged: {data.coverage.unchanged}</p>}<p className="text-sm text-[var(--text-muted)]">Observation only. Partial unweighted breadth; no index price prediction or weighted contribution is generated.</p>{data?.membershipRetrievedAt && <p className="text-xs">Membership retrieved: {data.membershipRetrievedAt} · <a href={data.source} target="_blank" rel="noopener noreferrer">Official constituent source</a></p>}</div>
    <div className="flex flex-wrap gap-3"><input aria-label="Filter index stocks" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Filter by symbol or company" className="rounded-lg border bg-[var(--bg-surface)] p-3"/><select aria-label="Mover direction" className="rounded-lg border bg-[var(--bg-surface)] p-3" value={filter} onChange={e=>setFilter(e.target.value)}><option value="ALL">All constituents</option><option value="BULLISH">Rising / bullish movers</option><option value="BEARISH">Falling / bearish movers</option></select></div>
    {loading ? <p role="status">Loading official members and available quotes…</p> : error ? <p role="alert">{error}</p> : data?.missingReason ? <p role="status">{data.missingReason}</p> : <><div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{rows.map(m=><Link key={m.symbol} href={`/stocks?symbol=${encodeURIComponent(m.symbol)}&index=${index}`} className="card-terminal p-5 space-y-2"><div className="flex justify-between gap-2"><h3 className="font-semibold">{m.symbol}</h3><span>{m.available && m.changePercent !== null ? `${m.changePercent>0?'+':''}${m.changePercent.toFixed(2)}%` : '—'}</span></div><p className="text-sm">{m.companyName}</p><p className="text-xl">{m.available && m.currentPrice !== null ? `₹${m.currentPrice.toLocaleString('en-IN')}` : 'Price unavailable'}</p><p className="text-xs">{m.dataStatus} · {m.sourceTimestamp || 'No verified quote time'}</p><p className="text-xs">{m.source || m.missingReason}</p><p className="text-sm text-[var(--accent-blue)]">Open stock research →</p></Link>)}</div>{!rows.length && <p>No matching movers with usable data. Unknown quotes are not classified as bullish or bearish.</p>}</>}
  </section>;
}
