'use client';
import { useState } from 'react';
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip } from 'recharts';
import { StockAnalysis } from '@/types/market';
export default function StockHistoryChart({ data }: { data: StockAnalysis['chartData'] }) {
  const [period, setPeriod] = useState<keyof StockAnalysis['chartData']>('1D');
  const points = (data[period] || []).filter(p => Number.isFinite(p.price) && p.price > 0);
  return <><div className="flex gap-2 flex-wrap">{(['1D', '5D', '1M', '3M', '6M', '1Y'] as const).map(p => <button key={p} aria-pressed={period === p} onClick={() => setPeriod(p)} className={`rounded border px-3 py-1 text-sm ${period === p ? 'bg-[var(--accent-blue)] text-[var(--accent-on)]' : ''}`}>{p}</button>)}</div>{points.length ? <div className="h-64"><ResponsiveContainer width="100%" height="100%"><AreaChart data={points}><XAxis dataKey="time" minTickGap={40} /><YAxis domain={['auto', 'auto']} /><Tooltip /><Area type="linear" dataKey="price" stroke="var(--accent-blue)" fill="var(--accent-blue)" fillOpacity={0.12} isAnimationActive={false} /></AreaChart></ResponsiveContainer></div> : <p>No observations for {period}. No substituted timeframe.</p>}</>;
}
