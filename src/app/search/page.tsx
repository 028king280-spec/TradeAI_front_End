import { redirect } from 'next/navigation';
export default async function SearchPage({ searchParams }: { searchParams: Promise<{ q?: string }> }) {
  const { q } = await searchParams;
  redirect(`/stocks${q ? `?q=${encodeURIComponent(q)}` : ''}`);
}
