'use client';

import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import { Bot, MessageSquarePlus, Send, ShieldAlert, Trash2 } from 'lucide-react';

type Citation = { citationId: string; recordId: string; timestamp?: string; engineName?: string; dataSource: string };
type Message = { message_id?: string; role: 'user' | 'assistant'; content: string; status?: string; citations?: Citation[] };
type Session = { session_id: string; title: string; message_count?: number; messages?: Message[] };

function authHeaders(json = false): HeadersInit {
  return json ? { 'Content-Type': 'application/json' } : {};
}

async function responseError(res: Response): Promise<Error> {
  const data = await res.json().catch(() => ({}));
  const detail = data.message || data.detail?.message || (typeof data.detail === 'string' ? data.detail : null);
  return new Error(detail || `Guardian request failed (${res.status}). Please retry.`);
}

export function GuardianChatPanel() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [activeId, setActiveId] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [modelStatus, setModelStatus] = useState('CHECKING');
  const [operatorKey, setOperatorKey] = useState('');
  const [connecting, setConnecting] = useState(false);
  const [needsLogin, setNeedsLogin] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const loadSession = useCallback(async (id: string) => {
    const res = await fetch(`/api/guardian/chat/sessions/${id}`, { headers: authHeaders(), cache: 'no-store' });
    if (!res.ok) throw await responseError(res);
    const data = await res.json();
    setActiveId(id);
    setMessages(data.messages || []);
  }, []);

  const createSession = useCallback(async () => {
    const res = await fetch('/api/guardian/chat/sessions', { method: 'POST', headers: authHeaders(true), body: '{}' });
    if (!res.ok) throw await responseError(res);
    const session = await res.json();
    setSessions((old) => [session, ...old]);
    setActiveId(session.session_id);
    setMessages([]);
  }, []);

  const initialize = useCallback(async () => {
    setError('');
    try {
      const [sessionRes, modelRes] = await Promise.all([
        fetch('/api/guardian/chat/sessions', { headers: authHeaders(), cache: 'no-store' }),
        fetch('/api/guardian/chat/model-status', { headers: authHeaders(), cache: 'no-store' }),
      ]);
      if (!sessionRes.ok) {
        setNeedsLogin(sessionRes.status === 401);
        setModelStatus(sessionRes.status === 401 ? 'LOGIN_REQUIRED' : 'CONNECTION_FAILED');
        throw await responseError(sessionRes);
      }
      setNeedsLogin(false);
      const list = (await sessionRes.json()).sessions || [];
      setSessions(list);
      if (modelRes.ok) setModelStatus((await modelRes.json()).status || 'MODEL_NOT_READY');
      else setModelStatus('STATUS_UNAVAILABLE');
      if (list.length) await loadSession(list[0].session_id);
      else await createSession();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Guardian chat unavailable');
    }
  }, [createSession, loadSession]);

  async function login(event: FormEvent) {
    event.preventDefault();
    setConnecting(true); setError('');
    try {
      const res = await fetch('/api/guardian/chat/login', {
        method: 'POST', headers: authHeaders(true), body: JSON.stringify({ operatorKey }),
      });
      if (!res.ok) throw await responseError(res);
      setOperatorKey('');
      await initialize();
    } catch (err) { setError(err instanceof Error ? err.message : 'Connection failed'); }
    finally { setConnecting(false); }
  }

  useEffect(() => { initialize(); }, [initialize]);
  useEffect(() => { const panel = endRef.current; if (panel) panel.scrollTop = panel.scrollHeight; }, [messages]);

  async function deleteSession(id: string) {
    if (!window.confirm('Delete this local Guardian chat history?')) return;
    const res = await fetch(`/api/guardian/chat/sessions/${id}`, { method: 'DELETE', headers: authHeaders() });
    if (!res.ok) return setError('Chat delete failed');
    const remaining = sessions.filter((session) => session.session_id !== id);
    setSessions(remaining);
    if (id === activeId) {
      if (remaining.length) await loadSession(remaining[0].session_id);
      else await createSession();
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const question = input.trim();
    if (!question || busy) return;
    if (!activeId) { setError('Connect Guardian and create a chat first.'); return; }
    setInput(''); setBusy(true); setError('');
    setMessages((old) => [...old, { role: 'user', content: question }, { role: 'assistant', content: '', status: 'STREAMING', citations: [] }]);
    try {
      const res = await fetch('/api/guardian/chat/stream', {
        method: 'POST', headers: authHeaders(true), body: JSON.stringify({ session_id: activeId, message: question }),
      });
      if (!res.ok) {
        if (res.status === 401) setNeedsLogin(true);
        throw await responseError(res);
      }
      if (!res.body) throw new Error('Guardian returned an empty stream. Please retry.');
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let completed = false;
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split('\n\n');
        buffer = frames.pop() || '';
        for (const frame of frames) {
          const line = frame.split('\n').find((part) => part.startsWith('data: '));
          if (!line) continue;
          const eventData = JSON.parse(line.slice(6));
          if (eventData.type === 'done' || eventData.type === 'error') completed = true;
          if (eventData.type === 'done' && eventData.status === 'MODEL_NOT_READY') setModelStatus('MODEL_NOT_READY');
          setMessages((old) => {
            const next = [...old];
            const last = { ...next[next.length - 1] };
            if (eventData.type === 'token') last.content += eventData.text;
            if (eventData.type === 'citations') last.citations = eventData.citations;
            if (eventData.type === 'done') last.status = eventData.status;
            if (eventData.type === 'error') { last.status = 'FAILED'; last.content = eventData.message; }
            next[next.length - 1] = last;
            return next;
          });
        }
      }
      if (!completed) throw new Error('Connection interrupted before the reply finished. Please retry.');
      const listRes = await fetch('/api/guardian/chat/sessions', { headers: authHeaders(), cache: 'no-store' });
      if (listRes.ok) setSessions((await listRes.json()).sessions || []);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Guardian response failed';
      setError(message);
      setMessages((old) => old.map((item, index) => index === old.length - 1
        ? { ...item, status: 'FAILED', content: item.content || message } : item));
    } finally { setBusy(false); }
  }

  const suggestions = [
    ['Engine performance', 'MAIN AI aur MASTER AI performance compare karo'],
    ['Trade review', 'Recent trade autopsy aur losses explain karo'],
    ['Market breadth', 'NIFTY aur BANKNIFTY constituent analysis batao'],
    ['System check', 'Guardian system health status batao'],
  ];
  const statusLabel: Record<string, string> = {
    READY: 'Local model ready', MODEL_NOT_READY: 'Saved-data mode', CHECKING: 'Connecting…',
    LOGIN_REQUIRED: 'Connect to start', CONNECTION_FAILED: 'Connection unavailable',
    STATUS_UNAVAILABLE: 'Model status unavailable',
  };
  return (
    <section className="guardian-chat" aria-label="Guardian AI chat">
      <header className="guardian-chat-header">
        <div className="guardian-chat-brand">
          <span className="guardian-avatar"><Bot size={22} /></span>
          <div><h2>Your research companion</h2><p>Ask in Hindi, English or Hinglish.</p></div>
        </div>
        <span className="guardian-status" data-ready={modelStatus === 'READY'} title={modelStatus}>
          <span />{statusLabel[modelStatus] || modelStatus}
        </span>
      </header>

      {needsLogin && <form onSubmit={login} className="guardian-connect">
        <div><strong>Connect Guardian</strong><p>Enter your operator key to access your saved research.</p></div>
        <div className="guardian-connect-fields">
          <label className="sr-only" htmlFor="guardian-operator-key">Operator key</label>
          <input id="guardian-operator-key" type="password" autoComplete="off" value={operatorKey}
            onChange={(e) => setOperatorKey(e.target.value)} placeholder="Operator key" />
          <button disabled={connecting || !operatorKey} className="workspace-primary-button">
            {connecting ? 'Connecting…' : 'Connect'}
          </button>
        </div>
      </form>}
      {!activeId && !needsLogin && <button onClick={initialize} className="guardian-retry">Retry connection</button>}
      {modelStatus === 'MODEL_NOT_READY' && <p className="guardian-notice">
        MODEL_NOT_READY · Saved status and evidence are available. Start your local model for conversational replies.
      </p>}
      {error && <div role="alert" className="guardian-error"><ShieldAlert size={16} /><span>{error}</span></div>}

      <div className="guardian-chat-layout">
        <aside className="guardian-history">
          <button disabled={busy || needsLogin || connecting} onClick={() => createSession().catch((e) => setError(e.message))}
            className="workspace-secondary-button guardian-new-chat"><MessageSquarePlus size={16} />New conversation</button>
          <details className="guardian-history-list" open>
            <summary>Recent conversations <span>{sessions.length}</span></summary>
            {!sessions.length && <p className="guardian-history-empty">Your conversations will appear here.</p>}
            <div className="guardian-session-scroll">
              {sessions.map((session) => <div key={session.session_id} className="guardian-session" data-active={activeId === session.session_id}>
                <button disabled={busy || needsLogin || connecting} aria-current={activeId === session.session_id ? 'true' : undefined}
                  onClick={() => loadSession(session.session_id).catch((e) => setError(e.message))} className="guardian-session-title">
                  <span>{session.title}</span><small>{session.message_count || 0} messages</small>
                </button>
                <button disabled={busy || needsLogin || connecting}
                  onClick={() => deleteSession(session.session_id).catch((e) => setError(e.message))}
                  aria-label={`Delete conversation: ${session.title}`} className="guardian-delete"><Trash2 size={15} /></button>
              </div>)}
            </div>
          </details>
          <p className="guardian-history-footer">Saved locally · Evidence linked</p>
        </aside>

        <div className="guardian-conversation">
          <div className="guardian-messages" ref={endRef} role="log" aria-label="Conversation" aria-live="polite" aria-relevant="additions">
            {!messages.length && <div className="guardian-welcome">
              <span className="guardian-welcome-icon"><Bot size={30} strokeWidth={1.5} /></span>
              <p className="guardian-eyebrow">A CLEARER VIEW OF YOUR SYSTEM</p>
              <h3>What would you like to understand?</h3>
              <p>Review your engines, explore trade outcomes, or check market context. Every answer starts with available evidence.</p>
              <div className="guardian-suggestions">{suggestions.map(([label, question]) =>
                <button key={label} disabled={busy} onClick={() => { setInput(question); inputRef.current?.focus(); }}>
                  <strong>{label}<span aria-hidden="true">↗</span></strong><span>{question}</span>
                </button>)}</div>
            </div>}
            {messages.map((message, index) => <article key={message.message_id || index} className="guardian-message" data-role={message.role}>
              <div className="guardian-message-author">{message.role === 'user' ? 'You' : 'Guardian'}
                {message.status === 'MODEL_NOT_READY' && <span>Saved-data response</span>}
              </div>
              <div className="guardian-message-body">{message.content || (busy ? 'Checking available evidence…' : '')}</div>
              {message.status === 'FAILED' && <p className="guardian-message-failed">Reply interrupted. Please try again.</p>}
              {!!message.citations?.length && <details className="guardian-sources">
                <summary>View evidence · {message.citations.length} sources</summary>
                <div>{message.citations.map((citation) => <div key={citation.citationId} className="guardian-citation">
                  <strong>{citation.engineName || 'Guardian record'}</strong>
                  <code>{citation.citationId}</code><span>{citation.timestamp || 'Timestamp unavailable'}</span>
                  <small>{citation.dataSource}</small>
                </div>)}</div>
              </details>}
            </article>)}
          </div>
          <form onSubmit={submit} className="guardian-composer">
            <label className="sr-only" htmlFor="guardian-message">Message Guardian</label>
            <div className="guardian-composer-field">
              <textarea ref={inputRef} id="guardian-message" value={input} onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }}
                disabled={busy || !activeId || needsLogin} rows={2} maxLength={4000}
                placeholder={needsLogin ? 'Connect above to start chatting…' : 'Ask Guardian about your system…'} />
              <button disabled={busy || !activeId || needsLogin || !input.trim()} aria-label={busy ? 'Waiting for reply' : 'Send message'}
                className="workspace-primary-button"><Send size={17} /><span>{busy ? 'Working…' : 'Send'}</span></button>
            </div>
            <div className="guardian-composer-hint"><span>Read-only research · No order execution</span><span>Enter to send · Shift + Enter for a new line</span></div>
          </form>
        </div>
      </div>
    </section>
  );
}
