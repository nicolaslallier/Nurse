import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import './App.css'

const API_BASE_URL = 'http://localhost:8001'

interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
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
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    fetch(`${API_BASE_URL}/llm/health`)
      .then((res) => (res.ok ? setLlmStatus('online') : setLlmStatus('offline')))
      .catch(() => setLlmStatus('offline'))
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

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

      <div className="chat-window">
        {messages.length === 0 && (
          <p className="chat-empty">Start the conversation to begin the exam scenario.</p>
        )}
        {messages.map((msg, i) => (
          <div key={i} className={`chat-bubble chat-bubble--${msg.role}`}>
            <span className="chat-bubble-role">{msg.role === 'user' ? 'You' : 'AI'}</span>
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
