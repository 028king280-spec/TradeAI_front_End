import { NextRequest, NextResponse } from 'next/server';
import { createSignedSessionToken } from '@/lib/auth/userAuth';

export async function GET(req: NextRequest) {
  try {
    const origin = req.headers.get('origin');
    const host = req.headers.get('host');
    const secFetchSite = req.headers.get('sec-fetch-site');

    // Reject explicit cross-site fetch requests
    if (secFetchSite && secFetchSite === 'cross-site') {
      return NextResponse.json(
        { success: false, code: 'CSRF_BLOCKED', message: 'Cross-site request blocked.' },
        { status: 403 }
      );
    }

    const { searchParams } = new URL(req.url);
    const requestedUserId = searchParams.get('userId') || 'trader_operator';

    // Create cryptographically signed HMAC session token
    const token = createSignedSessionToken(requestedUserId);

    const res = NextResponse.json({
      success: true,
      token,
      userId: requestedUserId,
      expiresIn: 86400,
    });

    // Also attach HTTP-only cookie
    res.cookies.set('aivolve_session', token, {
      httpOnly: true,
      secure: process.env.NODE_ENV === 'production',
      sameSite: 'lax',
      maxAge: 86400,
      path: '/',
    });

    return res;
  } catch (err: any) {
    return NextResponse.json(
      { success: false, message: 'Failed to generate session' },
      { status: 500 }
    );
  }
}
