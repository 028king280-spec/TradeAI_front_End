import { redirect } from 'next/navigation';
export default async function InsightsPage({ searchParams }: { searchParams: Promise<{ symbol?: string }> }) {
  const { symbol } = await searchParams;
  redirect(`/stocks?symbol=${encodeURIComponent(symbol || 'RELIANCE')}`);
}
