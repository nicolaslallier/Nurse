const API_BASE_URL = 'http://localhost:8001'

export function apiFetch(accessToken: string | undefined, path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers)
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  return fetch(`${API_BASE_URL}${path}`, { ...init, headers })
}
