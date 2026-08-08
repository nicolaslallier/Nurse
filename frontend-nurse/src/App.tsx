import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import './App.css'

const API_BASE_URL = 'http://localhost:8001'
const CORRECTIONS_POLL_MS = 3000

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

function getSessionId(): string {
  const existing = sessionStorage.getItem(SESSION_STORAGE_KEY)
  if (existing) return existing
  const id = crypto.randomUUID()
  sessionStorage.setItem(SESSION_STORAGE_KEY, id)
  return id
}

function App() {
  const [sessionId] = useState<string>(getSessionId)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [llmStatus, setLlmStatus] = useState<LlmStatus>('checking')
  const [scenario, setScenario] = useState<Scenario | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    fetch(`${API_BASE_URL}/llm/health`)
      .then((res) => (res.ok ? setLlmStatus('online') : setLlmStatus('offline')))
      .catch(() => setLlmStatus('offline'))
  }, [])

  useEffect(() => {
    fetch(`${API_BASE_URL}/scenario`)
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => setScenario(body))
      .catch(() => setScenario(null))
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  // Hydrate from the persisted transcript so a reload doesn't lose history (the
  // session_id is kept in sessionStorage and outlives the in-memory chat state),
  // and so the correction poll below stays index-aligned with the backend from the start.
  useEffect(() => {
    let cancelled = false

    async function loadHistory() {
      try {
        const res = await fetch(`${API_BASE_URL}/sessions/${sessionId}/messages`)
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
  }, [sessionId])

  // Pick up examiner corrections: the backend transcript is the source of truth,
  // so reconcile our optimistic local messages against it by position. A corrected
  // assistant reply also becomes part of the history sent on the next /llm/chat call,
  // which is how the correction steers the AI's subsequent responses.
  useEffect(() => {
    const interval = setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/sessions/${sessionId}/messages`)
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
  }, [sessionId])

  async function sendMessage() {
    const content = input.trim()
    if (!content || sending) return

    const nextMessages: ChatMessage[] = [...messages, { role: 'user', content }]
    setMessages(nextMessages)
    setInput('')
    setSending(true)
    setError(null)

    try {
      const res = await fetch(`${API_BASE_URL}/llm/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, messages: nextMessages }),
      })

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

  return (
    <div className="chat-page">
      <header className="chat-header">
        <h1>Nurse — Exam Chat</h1>
        <span className="chat-session-id" title="Give this to the examiner to watch this session">
          Session: {sessionId.slice(0, 8)}
        </span>
        <span className={`llm-status llm-status--${llmStatus}`}>
          {llmStatus === 'checking' && 'Checking LLM…'}
          {llmStatus === 'online' && 'LLM connected'}
          {llmStatus === 'offline' && 'LLM unreachable'}
        </span>
      </header>

      {scenario && (
        <div className="chat-brief">
          <span className="chat-brief-title">{scenario.title}</span>
          <p>{scenario.brief}</p>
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
          placeholder="Type your response…"
          rows={2}
          disabled={sending}
        />
        <button type="submit" disabled={sending || !input.trim()}>
          Send
        </button>
      </form>
    </div>
  )
}

export default App
