import crypto from 'node:crypto';
import { NextRequest } from 'next/server';

export const CHAT_COOKIE = 'aivolve_guardian_chat';
export const CHAT_TTL = 8 * 60 * 60;

export function equalSecret(a: string, b: string): boolean {
  const left = crypto.createHash('sha256').update(a).digest();
  const right = crypto.createHash('sha256').update(b).digest();
  return crypto.timingSafeEqual(left, right);
}

function signature(payload: string, key: string) {
  return crypto.createHmac('sha256', key).update(`guardian-chat:${payload}`).digest('hex');
}

export function issueChatSession(key: string, now = Date.now()): string {
  const payload = `${now + CHAT_TTL * 1000}.${crypto.randomBytes(16).toString('hex')}`;
  return `${payload}.${signature(payload, key)}`;
}

export function validChatSession(token: string, key: string, now = Date.now()): boolean {
  if (!key) return false;
  const parts = token.split('.');
  if (parts.length !== 3) return false;
  const expires = Number(parts[0]);
  if (!Number.isFinite(expires) || expires <= now || expires > now + CHAT_TTL * 1000) return false;
  return equalSecret(parts[2], signature(`${parts[0]}.${parts[1]}`, key));
}

export function sameOrigin(req: NextRequest): boolean {
  if (req.headers.get('sec-fetch-site') === 'cross-site') return false;
  const origin = req.headers.get('origin');
  if (!origin) return true;
  try { return new URL(origin).host === req.nextUrl.host; } catch { return false; }
}
