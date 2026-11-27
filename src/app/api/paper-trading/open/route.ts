import { NextRequest, NextResponse } from 'next/server';
import { validateUserSession } from '@/lib/auth/userAuth';

const BACKEND_URL = process.env.BACKEND_INTERNAL_URL || 'http://127.0.0.1:8000';

function isContractExpired(expiryStr?: string | null): boolean {
  if (!expiryStr) return false;
  const match = expiryStr.trim().match(/^(\d{1,2})([A-Za-z]{3})(\d{4})$/);
  if (!match) return false;
  const day = parseInt(match[1], 10);
  const monthStr = match[2].toUpperCase();
  const year = parseInt(match[3], 10);
  const months: Record<string, number> = {
    JAN: 0, FEB: 1, MAR: 2, APR: 3, MAY: 4, JUN: 5,
    JUL: 6, AUG: 7, SEP: 8, OCT: 9, NOV: 10, DEC: 11,
  };
  const month = months[monthStr];
  if (month === undefined) return false;
  // Expired if current IST time is past 15:30 on expiry date
  const expDate = new Date(year, month, day, 15, 30, 0);
  return new Date() > expDate;
}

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

    // 3. Expired Contract Protection Gate
    const targetContract = body.contractSymbol || body.instrument || body.contract || body.contract_symbol || '';
    if ((body.expiry && isContractExpired(body.expiry)) || (targetContract && isContractExpired(targetContract))) {
      return NextResponse.json(
        {
          success: false,
          code: 'CONTRACT_EXPIRED',
          status: 'CONTRACT_EXPIRED',
          message: `Paper trade rejected: Contract '${targetContract}' with expiry '${body.expiry || 'detected in symbol'}' has already expired. Orders cannot be placed on expired derivative contracts.`,
        },
        { status: 422 }
      );
    }

    // 4. SENSEX Governance Lock Enforcement
    const instrument = String(body.instrument || '').toUpperCase();
    if (instrument.includes('SENSEX') || instrument.includes('BSE')) {
      return NextResponse.json(
        {
          success: false,
          circuitBreakerState: 'GOVERNANCE_LOCKED',
          message: 'SENSEX trading rejected: Under strict GOVERNANCE_LOCK. Unconfigured institutional parameters. Only NIFTY, BANKNIFTY, and FINNIFTY permitted.',
        },
        { status: 403 }
      );
    }

    // 5. Strip any client-forged replay or override flags
    if (body.marketFeatures) {
      delete body.marketFeatures.allowAfterHoursSimulation;
      delete body.marketFeatures.dataStatus;
      delete body.marketFeatures.feedStatus;
      delete body.marketFeatures.isReplay;
    }

    // 6. Secure server-side proxy with operator secret header
    const backendRes = await fetch(`${BACKEND_URL}/api/paper-trading/open`, {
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
