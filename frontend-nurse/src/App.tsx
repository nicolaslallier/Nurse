import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useAuth } from 'react-oidc-context'
import { apiFetch } from './api'
import './App.css'

const CORRECTIONS_POLL_MS = 3000
const PAUSE_POLL_MS = 2000

interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  corrected?: boolean
}

interface TranscriptMessage {
  role: string
  content: string
  corrected_at: string | null
}

interface Scenario {
  id: string
  title: string
  brief: string
}

type LlmStatus = 'checking' | 'online' | 'offline'

const SESSION_STORAGE_KEY = 'nurse-exam-session-id'

function App() {
  const auth = useAuth()
  const accessToken = auth.user?.access_token

  const [sessionId, setSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [llmStatus, setLlmStatus] = useState<LlmStatus>('checking')
  const [scenario, setScenario] = useState<Scenario | null>(null)
  const [paused, setPaused] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    apiFetch(accessToken, '/llm/health')
      .then((res) => (res.ok ? setLlmStatus('online') : setLlmStatus('offline')))
      .catch(() => setLlmStatus('offline'))
  }, [accessToken])

  useEffect(() => {
    apiFetch(accessToken, '/scenario')
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => setScenario(body))
      .catch(() => setScenario(null))
  }, [accessToken])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  // The backend mints session_id (tied to the authenticated nurse) rather
  // than the client inventing one — cache it in sessionStorage so a reload
  // doesn't lose it or mint a second session for the same tab.
  const mintSession = useCallback(
    async (cancelledRef: { current: boolean }) => {
      try {
        const res = await apiFetch(accessToken, '/sessions', { method: 'POST', body: JSON.stringify({}) })
        if (!res.ok) throw new Error(`Backend returned ${res.status}`)
        const body = await res.json()
        if (cancelledRef.current) return
        sessionStorage.setItem(SESSION_STORAGE_KEY, body.session_id)
        setSessionId(body.session_id)
      } catch (err) {
        if (!cancelledRef.current) setError(err instanceof Error ? err.message : String(err))
      }
    },
    [accessToken],
  )

  // A cached session_id can go stale (e.g. the backend's store was reset, or
  // the tab's sessionStorage survived across a wiped database) — the backend
  // then 404s on it forever. Drop the stale id and mint a fresh session
  // rather than looping on a session that no longer exists.
  const invalidateSession = useCallback(() => {
    sessionStorage.removeItem(SESSION_STORAGE_KEY)
    setSessionId(null)
    setMessages([])
    void mintSession({ current: false })
  }, [mintSession])

  useEffect(() => {
    if (!auth.isAuthenticated) return
    const cancelledRef = { current: false }

    const cached = sessionStorage.getItem(SESSION_STORAGE_KEY)
    if (cached) {
      setSessionId(cached)
    } else {
      mintSession(cancelledRef)
    }

    return () => {
      cancelledRef.current = true
    }
  }, [auth.isAuthenticated, accessToken, mintSession])

  // Hydrate from the persisted transcript so a reload doesn't lose history,
  // and so the correction poll below stays index-aligned with the backend from the start.
  useEffect(() => {
    if (!sessionId) return
    let cancelled = false

    async function loadHistory() {
      try {
        const res = await apiFetch(accessToken, `/sessions/${sessionId}/messages`)
        if (res.status === 404) {
          if (!cancelled) invalidateSession()
          return
        }
        if (!res.ok) return
        const transcript: TranscriptMessage[] = await res.json()
        if (cancelled) return
        setMessages(
          transcript
            .filter((m) => m.role === 'user' || m.role === 'assistant')
            .map((m) => ({
              role: m.role as 'user' | 'assistant',
              content: m.content,
              corrected: Boolean(m.corrected_at),
            })),
        )
      } catch {
        // no persisted history yet — start with an empty conversation
      }
    }

    loadHistory()
    return () => {
      cancelled = true
    }
  }, [sessionId, accessToken, invalidateSession])

  // Pick up examiner corrections: the backend transcript is the source of truth,
  // so reconcile our optimistic local messages against it by position. A corrected
  // assistant reply also becomes part of the history sent on the next /llm/chat call,
  // which is how the correction steers the AI's subsequent responses.
  useEffect(() => {
    if (!sessionId) return

    const interval = setInterval(async () => {
      try {
        const res = await apiFetch(accessToken, `/sessions/${sessionId}/messages`)
        if (res.status === 404) {
          invalidateSession()
          return
        }
        if (!res.ok) return
        const transcript: TranscriptMessage[] = await res.json()

        setMessages((prev) =>
          prev.map((msg, i) => {
            const canonical = transcript[i]
            if (!canonical || canonical.role !== msg.role) return msg
            if (canonical.content === msg.content) return msg
            return { ...msg, content: canonical.content, corrected: Boolean(canonical.corrected_at) }
          }),
        )
      } catch {
        // transient network error — the next poll will retry
      }
    }, CORRECTIONS_POLL_MS)

    return () => clearInterval(interval)
  }, [sessionId, accessToken, invalidateSession])

  // The examiner can pause the exam (to correct the AI without a new message
  // racing in underneath them) — poll the lightweight session status so this
  // tab shows a blocking overlay and picks resume back up automatically.
  useEffect(() => {
    if (!sessionId) return

    let cancelled = false

    async function checkPaused() {
      try {
        const res = await apiFetch(accessToken, `/sessions/${sessionId}`)
        if (!res.ok) return
        const session: { paused: boolean } = await res.json()
        if (!cancelled) setPaused(session.paused)
      } catch {
        // transient network error — the next poll will retry
      }
    }

    checkPaused()
    const interval = setInterval(checkPaused, PAUSE_POLL_MS)
    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [sessionId, accessToken])

  async function sendMessage() {
    const content = input.trim()
    if (!content || sending || !sessionId || paused) return

    const nextMessages: ChatMessage[] = [...messages, { role: 'user', content }]
    setMessages(nextMessages)
    setInput('')
    setSending(true)
    setError(null)

    try {
      const res = await apiFetch(accessToken, '/llm/chat', {
        method: 'POST',
        body: JSON.stringify({ session_id: sessionId, messages: nextMessages }),
      })

      if (res.status === 404) {
        invalidateSession()
        throw new Error('Your session had expired — started a new one. Please resend your message.')
      }

      if (res.status === 409) {
        setPaused(true)
        throw new Error('The exam is paused by the examiner. Please wait.')
      }

      if (!res.ok) {
        throw new Error(`Backend returned ${res.status}`)
      }

      const body = await res.json()
      const reply = body?.choices?.[0]?.message?.content
      if (typeof reply !== 'string') {
        throw new Error('Unexpected response shape from backend')
      }

      setMessages((prev) => [...prev, { role: 'assistant', content: reply }])
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setSending(false)
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    void sendMessage()
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void sendMessage()
    }
  }

  if (auth.isLoading) {
    return (
      <div className="chat-page">
        <p className="chat-empty">Loading…</p>
      </div>
    )
  }

  if (auth.error) {
    return (
      <div className="chat-page sign-in-page">
        <p className="chat-error">Sign-in error: {auth.error.message}</p>
        <button onClick={() => auth.signinRedirect()}>Try again</button>
      </div>
    )
  }

  if (!auth.isAuthenticated) {
    return (
      <div className="chat-page sign-in-page">
        <h1>Nurse — Exam Chat</h1>
        <p>Sign in with your nurse account to start the exam.</p>
        <button onClick={() => auth.signinRedirect()}>Sign in</button>
      </div>
    )
  }

  return (
    <div className="chat-page">
      <header className="chat-header">
        <h1>Nurse — Exam Chat</h1>
        {sessionId && (
          <span className="chat-session-id" title="Give this to the examiner to watch this session">
            Session: {sessionId.slice(0, 8)}
          </span>
        )}
        <span className={`llm-status llm-status--${llmStatus}`}>
          {llmStatus === 'checking' && 'Checking LLM…'}
          {llmStatus === 'online' && 'LLM connected'}
          {llmStatus === 'offline' && 'LLM unreachable'}
        </span>
        <span className="chat-user">
          {auth.user?.profile.preferred_username}
          <button className="sign-out-button" onClick={() => auth.removeUser()}>
            Sign out
          </button>
        </span>
      </header>

      {scenario && (
        <div className="chat-brief">
          <span className="chat-brief-title">{scenario.title}</span>
          <p>{scenario.brief}</p>
        </div>
      )}

      {paused && (
        <div className="pause-banner" role="alert">
          ⏸ Exam paused by the examiner — please wait…
        </div>
      )}

      <div className="chat-window">
        {messages.length === 0 && (
          <p className="chat-empty">Start the conversation to begin the exam scenario.</p>
        )}
        {messages.map((msg, i) => (
          <div key={i} className={`chat-bubble chat-bubble--${msg.role}`}>
            <span className="chat-bubble-role">
              {msg.role === 'user' ? 'You' : 'AI'}
              {msg.corrected && <span className="chat-bubble-corrected">corrected by examiner</span>}
            </span>
            <p>{msg.content}</p>
          </div>
        ))}
        {sending && (
          <div className="chat-bubble chat-bubble--assistant chat-bubble--pending">
            <span className="chat-bubble-role">AI</span>
            <p>…</p>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {error && <p className="chat-error">Error: {error}</p>}

      <form className="chat-input-row" onSubmit={handleSubmit}>
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={paused ? 'Exam paused…' : 'Type your response…'}
          rows={2}
          disabled={sending || !sessionId || paused}
        />
        <button type="submit" disabled={sending || !sessionId || !input.trim() || paused}>
          Send
        </button>
      </form>
    </div>
  )
}

export default App
