import { useEffect, useState } from 'react'
import './App.css'

const API_BASE_URL = 'http://localhost:8001'

type HealthStatus =
  | { state: 'loading' }
  | { state: 'ok'; body: unknown }
  | { state: 'error'; message: string }

function App() {
  const [health, setHealth] = useState<HealthStatus>({ state: 'loading' })

  useEffect(() => {
    fetch(`${API_BASE_URL}/health`)
      .then((res) => res.json())
      .then((body) => setHealth({ state: 'ok', body }))
      .catch((err) => setHealth({ state: 'error', message: String(err) }))
  }, [])

  return (
    <>
      <h1>Nurse — Passing Nurse Console</h1>
      <p>Backend health check ({API_BASE_URL}/health):</p>
      {health.state === 'loading' && <p>Checking backend…</p>}
      {health.state === 'ok' && <pre>{JSON.stringify(health.body, null, 2)}</pre>}
      {health.state === 'error' && <p style={{ color: 'red' }}>Error: {health.message}</p>}
    </>
  )
}

export default App
