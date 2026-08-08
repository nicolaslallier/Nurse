import { useEffect, useRef, useState } from 'react'
import './App.css'

const API_BASE_URL = 'http://localhost:8001'
const SESSIONS_POLL_MS = 3000
const TRANSCRIPT_POLL_MS = 2000

interface SessionSummary {
  session_id: string
  started_at: string
  last_activity: string
  message_count: number
}

interface TranscriptMessage {
  role: string
  content: string
  created_at: string
}

type BackendStatus = 'checking' | 'online' | 'offline'

function formatTime(iso: string): string {
  const withZone = iso.endsWith('Z') ? iso : `${iso}Z`
  const date = new Date(withZone)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleTimeString()
}

function App() {
  const [backendStatus, setBackendStatus] = useState<BackendStatus>('checking')
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [selectedSession, setSelectedSession] = useState<string | null>(null)
  const [messages, setMessages] = useState<TranscriptMessage[]>([])
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    fetch(`${API_BASE_URL}/health`)
      .then((res) => setBackendStatus(res.ok ? 'online' : 'offline'))
      .catch(() => setBackendStatus('offline'))
  }, [])

  useEffect(() => {
    let cancelled = false

    async function loadSessions() {
      try {
        const res = await fetch(`${API_BASE_URL}/sessions`)
        if (!res.ok) return
        const body: SessionSummary[] = await res.json()
        if (cancelled) return
        setSessions(body)
        setSelectedSession((current) => current ?? body[0]?.session_id ?? null)
      } catch {
        // transient network error — the next poll will retry
      }
    }

    loadSessions()
    const interval = setInterval(loadSessions, SESSIONS_POLL_MS)
    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [])

  useEffect(() => {
    if (!selectedSession) {
      setMessages([])
      return
    }

    let cancelled = false

    async function loadMessages() {
      try {
        const res = await fetch(`${API_BASE_URL}/sessions/${selectedSession}/messages`)
        if (!res.ok) return
        const body: TranscriptMessage[] = await res.json()
        if (!cancelled) setMessages(body)
      } catch {
        // transient network error — the next poll will retry
      }
    }

    loadMessages()
    const interval = setInterval(loadMessages, TRANSCRIPT_POLL_MS)
    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [selectedSession])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  return (
    <div className="examiner-page">
      <header className="examiner-header">
        <h1>Nurse — Examiner Console</h1>
        <span className={`backend-status backend-status--${backendStatus}`}>
          {backendStatus === 'checking' && 'Checking backend…'}
          {backendStatus === 'online' && 'Backend connected'}
          {backendStatus === 'offline' && 'Backend unreachable'}
        </span>
      </header>

      <div className="examiner-body">
        <aside className="session-list">
          <h2>Sessions</h2>
          {sessions.length === 0 && <p className="session-list-empty">No exam sessions yet.</p>}
          <ul>
            {sessions.map((session) => (
              <li key={session.session_id}>
                <button
                  className={`session-item${session.session_id === selectedSession ? ' session-item--active' : ''}`}
                  onClick={() => setSelectedSession(session.session_id)}
                >
                  <span className="session-item-id">{session.session_id.slice(0, 8)}</span>
                  <span className="session-item-meta">
                    {session.message_count} msgs · {formatTime(session.last_activity)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <main className="transcript">
          {!selectedSession && (
            <p className="transcript-empty">Select a session to view the transcript.</p>
          )}
          {selectedSession && messages.length === 0 && (
            <p className="transcript-empty">Waiting for messages…</p>
          )}
          {messages.map((msg, i) => (
            <div key={i} className={`transcript-bubble transcript-bubble--${msg.role}`}>
              <span className="transcript-bubble-role">
                {msg.role === 'user' ? 'Nurse' : msg.role === 'assistant' ? 'AI' : msg.role}
              </span>
              <p>{msg.content}</p>
              <span className="transcript-bubble-time">{formatTime(msg.created_at)}</span>
            </div>
          ))}
          <div ref={bottomRef} />
        </main>
      </div>
    </div>
  )
}

export default App
