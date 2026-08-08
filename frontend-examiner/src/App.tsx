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
  id: number
  role: string
  content: string
  original_content: string | null
  corrected_at: string | null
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
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editingContent, setEditingContent] = useState('')
  const [correctionError, setCorrectionError] = useState<string | null>(null)
  const [savingCorrection, setSavingCorrection] = useState(false)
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
    setEditingId(null)
    setEditingContent('')
    setCorrectionError(null)
  }, [selectedSession])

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

  function startCorrection(message: TranscriptMessage) {
    setEditingId(message.id)
    setEditingContent(message.content)
    setCorrectionError(null)
  }

  function cancelCorrection() {
    setEditingId(null)
    setEditingContent('')
    setCorrectionError(null)
  }

  async function saveCorrection(messageId: number) {
    if (!selectedSession) return
    const content = editingContent.trim()
    if (!content) return

    setSavingCorrection(true)
    setCorrectionError(null)

    try {
      const res = await fetch(`${API_BASE_URL}/sessions/${selectedSession}/messages/${messageId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content }),
      })

      if (!res.ok) {
        const body = await res.json().catch(() => null)
        throw new Error(body?.detail ?? `Backend returned ${res.status}`)
      }

      const updated: TranscriptMessage = await res.json()
      setMessages((prev) => prev.map((m) => (m.id === updated.id ? updated : m)))
      setEditingId(null)
      setEditingContent('')
    } catch (err) {
      setCorrectionError(err instanceof Error ? err.message : String(err))
    } finally {
      setSavingCorrection(false)
    }
  }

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
          {messages.map((msg) => (
            <div key={msg.id} className={`transcript-bubble transcript-bubble--${msg.role}`}>
              <span className="transcript-bubble-role">
                {msg.role === 'user' ? 'Nurse' : msg.role === 'assistant' ? 'AI' : msg.role}
                {msg.corrected_at && <span className="corrected-badge">corrected</span>}
              </span>

              {editingId === msg.id ? (
                <div className="correction-form">
                  <textarea
                    value={editingContent}
                    onChange={(e) => setEditingContent(e.target.value)}
                    rows={3}
                    disabled={savingCorrection}
                    autoFocus
                  />
                  <div className="correction-form-actions">
                    <button
                      type="button"
                      onClick={() => void saveCorrection(msg.id)}
                      disabled={savingCorrection || !editingContent.trim()}
                    >
                      Save
                    </button>
                    <button
                      type="button"
                      className="correction-cancel"
                      onClick={cancelCorrection}
                      disabled={savingCorrection}
                    >
                      Cancel
                    </button>
                  </div>
                  {correctionError && <p className="transcript-error">{correctionError}</p>}
                </div>
              ) : (
                <>
                  <p>{msg.content}</p>
                  {msg.role === 'assistant' && (
                    <button
                      type="button"
                      className="correct-button"
                      onClick={() => startCorrection(msg)}
                    >
                      Correct
                    </button>
                  )}
                </>
              )}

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
