import { NextRequest, NextResponse } from 'next/server';
import { CHAT_COOKIE, sameOrigin, validChatSession } from '@/lib/auth/guardianChatAuth';

const BACKEND_URL = process.env.BACKEND_INTERNAL_URL || 'http://127.0.0.1:8000';

async function proxy(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  if (!sameOrigin(req)) return NextResponse.json({ message: 'Cross-site request blocked.' }, { status: 403 });

  const operatorKey = process.env.OPERATOR_SECRET_KEY;
  if (!operatorKey) {
    return NextResponse.json(
      { status: 'OPERATOR_KEY_UNCONFIGURED', message: 'Guardian chat operator authorization is not configured.' },
      { status: 503 },
    );
  }

  if (!validChatSession(req.cookies.get(CHAT_COOKIE)?.value || '', operatorKey)) {
    return NextResponse.json({ message: 'Connect Guardian with your operator key to start chatting.' }, { status: 401 });
  }

  const { path } = await context.params;
  const target = `${BACKEND_URL}/api/guardian/chat/${path.join('/')}${req.nextUrl.search}`;
  const body = req.method === 'GET' || req.method === 'HEAD' ? undefined : await req.arrayBuffer();
  try {
    const backend = await fetch(target, {
      method: req.method,
      headers: {
        'Content-Type': req.headers.get('content-type') || 'application/json',
        'X-AIVOLVE-AUTH-TOKEN': operatorKey,
      },
      body,
      cache: 'no-store',
    });
    return new NextResponse(backend.body, {
      status: backend.status,
      headers: {
        'Content-Type': backend.headers.get('content-type') || 'application/json',
        'Cache-Control': 'no-store',
      },
    });
  } catch {
    return NextResponse.json(
      { status: 'BACKEND_SERVICE_UNAVAILABLE', message: 'Guardian backend is unreachable.' },
      { status: 503 },
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const DELETE = proxy;
