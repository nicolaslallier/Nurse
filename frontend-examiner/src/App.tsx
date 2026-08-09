import { useEffect, useRef, useState } from 'react'
import { useAuth } from 'react-oidc-context'
import { apiFetch } from './api'
import './App.css'

const SESSIONS_POLL_MS = 3000
const TRANSCRIPT_POLL_MS = 2000

interface SessionSummary {
  session_id: string
  nurse_username: string
  examiner_username: string | null
  started_at: string
  last_activity: string
  message_count: number
  paused: boolean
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
  const auth = useAuth()
  const accessToken = auth.user?.access_token

  const [backendStatus, setBackendStatus] = useState<BackendStatus>('checking')
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [selectedSession, setSelectedSession] = useState<string | null>(null)
  const [messages, setMessages] = useState<TranscriptMessage[]>([])
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editingContent, setEditingContent] = useState('')
  const [correctionError, setCorrectionError] = useState<string | null>(null)
  const [savingCorrection, setSavingCorrection] = useState(false)
  const [pausing, setPausing] = useState(false)
  const [pauseError, setPauseError] = useState<string | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  const currentSession = sessions.find((s) => s.session_id === selectedSession) ?? null

  useEffect(() => {
    apiFetch(accessToken, '/health')
      .then((res) => setBackendStatus(res.ok ? 'online' : 'offline'))
      .catch(() => setBackendStatus('offline'))
  }, [accessToken])

  useEffect(() => {
    if (!auth.isAuthenticated) return
    let cancelled = false

    async function loadSessions() {
      try {
        const res = await apiFetch(accessToken, '/sessions')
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
  }, [auth.isAuthenticated, accessToken])

  useEffect(() => {
    setEditingId(null)
    setEditingContent('')
    setCorrectionError(null)
    setPauseError(null)
  }, [selectedSession])

  useEffect(() => {
    if (!selectedSession) {
      setMessages([])
      return
    }

    let cancelled = false

    async function loadMessages() {
      try {
        const res = await apiFetch(accessToken, `/sessions/${selectedSession}/messages`)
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
  }, [selectedSession, accessToken])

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
      const res = await apiFetch(accessToken, `/sessions/${selectedSession}/messages/${messageId}`, {
        method: 'PATCH',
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

  async function togglePause() {
    if (!selectedSession || !currentSession) return
    const nextPaused = !currentSession.paused

    setPausing(true)
    setPauseError(null)

    try {
      const res = await apiFetch(accessToken, `/sessions/${selectedSession}/pause`, {
        method: 'PATCH',
        body: JSON.stringify({ paused: nextPaused }),
      })

      if (!res.ok) {
        const body = await res.json().catch(() => null)
        throw new Error(body?.detail ?? `Backend returned ${res.status}`)
      }

      const updated: { paused: boolean } = await res.json()
      setSessions((prev) =>
        prev.map((s) => (s.session_id === selectedSession ? { ...s, paused: updated.paused } : s)),
      )
    } catch (err) {
      setPauseError(err instanceof Error ? err.message : String(err))
    } finally {
      setPausing(false)
    }
  }

  if (auth.isLoading) {
    return (
      <div className="examiner-page">
        <p className="transcript-empty">Loading…</p>
      </div>
    )
  }

  if (auth.error) {
    return (
      <div className="examiner-page sign-in-page">
        <p className="transcript-error">Sign-in error: {auth.error.message}</p>
        <button onClick={() => auth.signinRedirect()}>Try again</button>
      </div>
    )
  }

  if (!auth.isAuthenticated) {
    return (
      <div className="examiner-page sign-in-page">
        <h1>Nurse — Examiner Console</h1>
        <p>Sign in with your examiner account to review exam sessions.</p>
        <button onClick={() => auth.signinRedirect()}>Sign in</button>
      </div>
    )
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
        <span className="examiner-user">
          {auth.user?.profile.preferred_username}
          <button className="sign-out-button" onClick={() => auth.removeUser()}>
            Sign out
          </button>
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
                  <span className="session-item-id">
                    {session.nurse_username}
                    {session.paused && <span className="paused-badge">Paused</span>}
                  </span>
                  <span className="session-item-meta">
                    {session.message_count} msgs · {formatTime(session.last_activity)}
                    {session.examiner_username && ` · reviewed by ${session.examiner_username}`}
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
          {selectedSession && currentSession && (
            <div className="transcript-header">
              <span className="transcript-header-title">
                {currentSession.nurse_username}
                {currentSession.paused && <span className="paused-badge">Paused</span>}
              </span>
              <button
                type="button"
                className={`pause-button${currentSession.paused ? ' pause-button--resume' : ''}`}
                onClick={() => void togglePause()}
                disabled={pausing}
              >
                {currentSession.paused ? 'Resume exam' : 'Pause exam'}
              </button>
              {pauseError && <p className="transcript-error">{pauseError}</p>}
            </div>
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
