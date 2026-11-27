import { NextRequest, NextResponse } from 'next/server';
import crypto from 'crypto';

export interface AuthContext {
  userId: string;
  role: 'operator' | 'trader' | 'read_only';
  authorized: boolean;
}

/**
 * Creates a cryptographically signed session token for a given user ID.
 */
export function createSignedSessionToken(userId: string, secret?: string): string {
  const signingKey = secret || process.env.AIVOLVE_USER_SESSION_SECRET || process.env.OPERATOR_SECRET_KEY || 'aivolve-default-cryptographic-salt';
  const timestamp = Date.now().toString();
  const payload = `${userId}.${timestamp}`;
  const signature = crypto.createHmac('sha256', signingKey).update(payload).digest('hex');
  return `${payload}.${signature}`;
}

/**
 * Validates a signed session token. Returns the authenticated userId or null.
 */
export function verifySignedSessionToken(token: string, secret?: string): { valid: boolean; expired?: boolean; userId?: string } {
  const signingKey = secret || process.env.AIVOLVE_USER_SESSION_SECRET || process.env.OPERATOR_SECRET_KEY;
  if (!signingKey || !token) return { valid: false };

  // 1. Direct match with configured secret (e.g. operator bearer key)
  if (token === signingKey || (process.env.OPERATOR_SECRET_KEY && token === process.env.OPERATOR_SECRET_KEY)) {
    return { valid: true, userId: 'operator' };
  }

  // 2. Cryptographic HMAC token structure: userId.timestamp.signature
  const parts = token.split('.');
  if (parts.length === 3) {
    const [userId, tsStr, signature] = parts;
    const ts = parseInt(tsStr, 10);
    if (isNaN(ts)) return { valid: false };

    // Max 24h validity
    const maxAgeMs = 24 * 60 * 60 * 1000;
    if (Date.now() - ts > maxAgeMs) {
      return { valid: false, expired: true }; // Expired session
    }
    // Clock skew protection (max 5 minutes in future)
    if (ts - Date.now() > 5 * 60 * 1000) {
      return { valid: false };
    }

    const expectedSig = crypto.createHmac('sha256', signingKey).update(`${userId}.${tsStr}`).digest('hex');
    try {
      const sigBuf = Buffer.from(signature, 'hex');
      const expBuf = Buffer.from(expectedSig, 'hex');
      if (sigBuf.length === expBuf.length && crypto.timingSafeEqual(sigBuf, expBuf)) {
        return { valid: true, userId };
      }
    } catch {
      return { valid: false };
    }
  }

  return { valid: false };
}

/**
 * Validates incoming client request for authentication, authorization, and CSRF protection.
 * Fails closed if request is from an untrusted cross-origin host, lacks valid user session,
 * or attempts cross-account mutation.
 */
export function validateUserSession(
  req: NextRequest,
  targetAccountId?: string
): { authorized: boolean; response?: NextResponse; context?: AuthContext } {
  // 1. CSRF & Cross-Origin Check
  const origin = req.headers.get('origin');
  const host = req.headers.get('host');
  const secFetchSite = req.headers.get('sec-fetch-site');

  // Reject explicit cross-site fetch requests
  if (secFetchSite && secFetchSite === 'cross-site') {
    return {
      authorized: false,
      response: NextResponse.json(
        {
          success: false,
          code: 'CSRF_BLOCKED',
          message: 'Cross-site mutation blocked: Untrusted external origin.',
        },
        { status: 403 }
      ),
    };
  }

  // If origin is provided, verify it matches the request host
  if (origin && host) {
    try {
      const originHost = new URL(origin).host;
      const isLocal = originHost.includes('localhost') || originHost.includes('127.0.0.1');
      const isHostMatch = originHost === host;
      if (!isHostMatch && !isLocal) {
        return {
          authorized: false,
          response: NextResponse.json(
            {
              success: false,
              code: 'CROSS_ORIGIN_PROHIBITED',
              message: 'Cross-origin mutation rejected: Origin does not match application host.',
            },
            { status: 403 }
          ),
        };
      }
    } catch {
      return {
        authorized: false,
        response: NextResponse.json(
          { success: false, code: 'INVALID_ORIGIN', message: 'Malformed origin header.' },
          { status: 403 }
        ),
      };
    }
  }

  // 2. User / Trusted Session Authentication
  const userSessionHeader = req.headers.get('x-aivolve-user-session');
  const authHeader = req.headers.get('authorization');
  const sessionCookie = req.cookies.get('aivolve_session')?.value;

  const sessionToken =
    userSessionHeader ||
    (authHeader?.startsWith('Bearer ') ? authHeader.slice(7) : null) ||
    sessionCookie;

  const expectedSessionSecret = process.env.AIVOLVE_USER_SESSION_SECRET || process.env.OPERATOR_SECRET_KEY;

  if (!sessionToken) {
    return {
      authorized: false,
      response: NextResponse.json(
        {
          success: false,
          code: 'USER_UNAUTHORIZED',
          message: 'User authentication required: Missing session credentials.',
        },
        { status: 401 }
      ),
    };
  }

  // Cryptographic verification
  const verification = verifySignedSessionToken(sessionToken, expectedSessionSecret);
  if (!verification.valid) {
    const isExpired = !!verification.expired;
    return {
      authorized: false,
      response: NextResponse.json(
        {
          success: false,
          code: isExpired ? 'SESSION_EXPIRED' : 'USER_UNAUTHORIZED',
          status: isExpired ? 'SESSION_EXPIRED' : 'USER_UNAUTHORIZED',
          message: isExpired
            ? 'User authentication required: Session has expired. Please re-authenticate.'
            : 'User authentication required: Cryptographic session verification failed.',
        },
        { status: 401 }
      ),
    };
  }

  // 3. Cross-Account Authorization Guard
  const sessionUserId = verification.userId || 'default_operator';
  const isOperator = sessionUserId === 'operator' || sessionUserId === 'default_operator';
  if (targetAccountId && targetAccountId !== sessionUserId && !isOperator) {
    return {
      authorized: false,
      response: NextResponse.json(
        {
          success: false,
          code: 'CROSS_ACCOUNT_PROHIBITED',
          status: 'CROSS_ACCOUNT_PROHIBITED',
          message: `Cross-account mutation prohibited: User '${sessionUserId}' cannot mutate account '${targetAccountId}'.`,
        },
        { status: 403 }
      ),
    };
  }

  return {
    authorized: true,
    context: {
      userId: sessionUserId,
      role: 'operator',
      authorized: true,
    },
  };
}
