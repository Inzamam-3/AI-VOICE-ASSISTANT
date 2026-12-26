/** Configure one backend origin and warm its health endpoint before the UI connects. */
const key = 'torque-api-base-url'
const saved = localStorage.getItem(key)
if (!saved) localStorage.setItem(key, 'http://127.0.0.1:8000')

const API_BASE_URL = (localStorage.getItem(key) || 'http://127.0.0.1:8000').trim().replace(/\/+$/, '')
window.API_BASE_URL = API_BASE_URL
try {
  const initialSocketUrl = new URL(API_BASE_URL)
  initialSocketUrl.protocol = initialSocketUrl.protocol === 'https:' ? 'wss:' : 'ws:'
  initialSocketUrl.pathname = '/ws/voice'
  initialSocketUrl.search = ''
  window.API_WEBSOCKET_URL = initialSocketUrl.toString()
} catch {
  window.API_WEBSOCKET_URL = 'ws://127.0.0.1:8000/ws/voice'
}

const toast = document.createElement('div')
toast.className = 'backend-toast'
toast.setAttribute('role', 'status')
toast.setAttribute('aria-live', 'polite')
toast.hidden = true
document.body.append(toast)

window.torqueHealthCheck = async (base = localStorage.getItem(key) || API_BASE_URL) => {
  const url = base.trim().replace(/\/+$/, '')
  try {
    const websocket = new URL(url)
    websocket.protocol = websocket.protocol === 'https:' ? 'wss:' : 'ws:'
    websocket.pathname = '/ws/voice'
    websocket.search = ''
    window.API_WEBSOCKET_URL = websocket.toString()
    const response = await fetch(`${url}/health`, { signal: AbortSignal.timeout(5000) })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const result = await response.json()
    if (result.status !== 'ok') throw new Error('Unexpected health response')
    await new Promise((resolve, reject) => {
      const socket = new WebSocket(window.API_WEBSOCKET_URL)
      const timeout = window.setTimeout(() => { socket.close(); reject(new Error('WebSocket pre-warm timed out')) }, 3000)
      socket.addEventListener('message', event => {
        window.clearTimeout(timeout)
        try {
          if (JSON.parse(event.data).type !== 'ready') throw new Error('Unexpected WebSocket response')
          socket.close()
          resolve(true)
        } catch (error) { reject(error) }
      }, { once: true })
      socket.addEventListener('error', () => { window.clearTimeout(timeout); reject(new Error('WebSocket pre-warm failed')) }, { once: true })
    })
    window.torqueBackendOnline = true
    toast.hidden = true
    return true
  } catch {
    window.torqueBackendOnline = false
    toast.textContent = `Backend offline at ${url} — start FastAPI or update API URL in Settings.`
    toast.hidden = false
    return false
  }
}
await window.torqueHealthCheck(API_BASE_URL)

window.torqueChatFallback = async text => {
  const base = (localStorage.getItem(key) || API_BASE_URL).trim().replace(/\/+$/, '')
  try {
    const response = await fetch(`${base}/chat`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }), signal: AbortSignal.timeout(8000) })
    const result = await response.json()
    if (!response.ok) throw new Error(result.message || 'The backend rejected the request.')
    toast.textContent = result.message
    toast.hidden = false
  } catch (error) {
    toast.textContent = error instanceof Error ? error.message : `Backend offline at ${base} — update API URL in Settings.`
    toast.hidden = false
  }
}

export { API_BASE_URL }
