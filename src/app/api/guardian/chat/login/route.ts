import { NextRequest, NextResponse } from 'next/server';
import { CHAT_COOKIE, CHAT_TTL, equalSecret, issueChatSession, sameOrigin } from '@/lib/auth/guardianChatAuth';

export async function POST(req: NextRequest) {
  if (!sameOrigin(req)) return NextResponse.json({ message: 'Cross-site login blocked.' }, { status: 403 });
  const key = process.env.OPERATOR_SECRET_KEY;
  if (!key) return NextResponse.json({ message: 'Set OPERATOR_SECRET_KEY on the frontend and backend, then restart both services.' }, { status: 503 });
  const body = await req.json().catch(() => null);
  if (typeof body?.operatorKey !== 'string' || !equalSecret(body.operatorKey, key)) {
    return NextResponse.json({ message: 'Operator key incorrect. Use the configured key; do not share it in chat.' }, { status: 401 });
  }
  const response = NextResponse.json({ success: true }, { headers: { 'Cache-Control': 'no-store' } });
  response.cookies.set(CHAT_COOKIE, issueChatSession(key), {
    httpOnly: true, sameSite: 'strict', secure: req.nextUrl.protocol === 'https:', maxAge: CHAT_TTL, path: '/api/guardian/chat',
  });
  return response;
}
