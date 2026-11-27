import { NextRequest, NextResponse } from 'next/server';
import { validateUserSession } from '@/lib/auth/userAuth';

const BACKEND_URL = process.env.BACKEND_INTERNAL_URL || 'http://127.0.0.1:8000';

export async function POST(req: NextRequest) {
  try {
    const body = await req.json().catch(() => ({}));

    // 1. Verify User Session & CSRF Protection before attaching privileged token
    const authCheck = validateUserSession(req, body.accountId);
    if (!authCheck.authorized && authCheck.response) {
      return authCheck.response;
    }

    // 2. Server operator credential check (evaluated dynamically per request)
    const operatorKey = process.env.OPERATOR_SECRET_KEY;
    if (!operatorKey) {
      return NextResponse.json(
        {
          success: false,
          code: 'OPERATOR_KEY_UNCONFIGURED',
          status: 'OPERATOR_KEY_UNCONFIGURED',
          message: 'Server security configuration error: OPERATOR_SECRET_KEY is not configured on server.',
        },
        { status: 503 }
      );
    }

    const backendRes = await fetch(`${BACKEND_URL}/api/paper-trading/partial-exit`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-AIVOLVE-AUTH-TOKEN': operatorKey,
      },
      body: JSON.stringify(body),
    });

    const data = await backendRes.json();
    return NextResponse.json(data, { status: backendRes.status });
  } catch (err: any) {
    const isConnRefused = err?.cause?.code === 'ECONNREFUSED' || err?.message?.includes('fetch failed');
    return NextResponse.json(
      {
        success: false,
        code: isConnRefused ? 'BACKEND_SERVICE_UNAVAILABLE' : 'PROXY_ERROR',
        status: isConnRefused ? 'BACKEND_SERVICE_UNAVAILABLE' : 'PROXY_ERROR',
        message: isConnRefused
          ? 'FastAPI trading engine is unreachable at 127.0.0.1:8000. Verify the backend daemon is running.'
          : `Paper trading proxy error: ${err.message || 'Server error'}`,
      },
      { status: isConnRefused ? 503 : 500 }
    );
  }
}
