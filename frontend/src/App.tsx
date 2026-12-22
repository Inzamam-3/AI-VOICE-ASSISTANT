import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Icon } from './Icons'
import { ConnectionPanel } from './ConnectionPanel'
import { Workspace } from './Workspace'
import { jsonBody, requestJson, RequestError } from './types'
import type { SessionToken, Transport } from './types'
import './App.css'

const SessionRoom = lazy(() => import('./SessionRoom'))

export default function App() {
  const [session, setSession] = useState<SessionToken>()
  const [microphone, setMicrophone] = useState<MediaStreamTrack>()
  const [transport, setTransport] = useState<Transport>('offline')
  const [notice, setNotice] = useState('')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const mic = useRef<MediaStreamTrack>()
  const generation = useRef(0)
  const closing = useRef(false)
  const handled = useRef(false)
  const attempts = useRef(0)
  const retryTimer = useRef<number>()
  const stableTimer = useRef<number>()
  useEffect(() => () => {
    generation.current++
    window.clearTimeout(retryTimer.current); window.clearTimeout(stableTimer.current)
    mic.current?.stop()
  }, [])

  const connect = async (retry = false) => {
    if (!retry) attempts.current = 0
    const current = ++generation.current
    closing.current = false; handled.current = false
    setNotice(''); setTransport(retry ? 'reconnecting' : 'connecting')
    // Start permission, room creation and provider validation together.
    if (!mic.current || mic.current.readyState !== 'live') {
      if (!navigator.mediaDevices?.getUserMedia) {
        setTransport('offline')
        setNotice('Microphone access requires localhost or a supported secure browser context.')
        return
      }
      void navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
        .then(stream => {
          const track = stream.getAudioTracks()[0]
          if (!track) { stream.getTracks().forEach(t => t.stop()); throw new Error('No microphone track') }
          if (current !== generation.current || closing.current) { track.stop(); return }
          mic.current = track; setMicrophone(track)
        }).catch(() => {
          if (current === generation.current) setNotice('Microphone access failed. Check browser permissions and enable it in the session.')
        })
    } else setMicrophone(mic.current)
    void requestJson<{ ok: boolean }>('/api/connection/test', jsonBody({})).catch(err => {
      if (current !== generation.current) return
      setNotice(err instanceof Error ? err.message : 'The provider could not be checked.')
      if (err instanceof RequestError && [400, 401, 403, 429].includes(err.status)) {
        closing.current = true; generation.current++
        mic.current?.stop(); mic.current = undefined; setMicrophone(undefined)
        setSession(undefined); setTransport('offline')
      }
    })
    void requestJson<{ ok: boolean }>('/api/session/check', jsonBody({})).catch(err => {
      if (current !== generation.current) return
      closing.current = true; generation.current++
      mic.current?.stop(); mic.current = undefined; setMicrophone(undefined)
      setSession(undefined); setTransport('offline')
      setNotice(err instanceof Error ? err.message : 'The voice service could not be checked.')
    })
    try {
      const token = await requestJson<SessionToken>('/api/getToken?name=Guest')
      if (current !== generation.current) return
      if (!token.token || !token.url) throw new Error('The session service returned an incomplete response.')
      setSession(token)
    } catch (err) {
      if (current !== generation.current) return
      generation.current++; mic.current?.stop(); mic.current = undefined; setMicrophone(undefined)
      setTransport('offline')
      setNotice(err instanceof Error ? err.message : 'Could not start the session.')
    }
  }
  const disconnect = () => {
    closing.current = true; generation.current++
    window.clearTimeout(retryTimer.current); window.clearTimeout(stableTimer.current)
    mic.current?.stop(); mic.current = undefined; setMicrophone(undefined)
    setSession(undefined); setTransport('offline'); setNotice('')
  }
  const dropped = () => {
    if (closing.current || handled.current) return
    handled.current = true
    window.clearTimeout(stableTimer.current)
    setSession(undefined)
    if (attempts.current >= 3) {
      setTransport('offline'); setNotice('The session ended. Select Connect to try again.')
      mic.current?.stop(); mic.current = undefined; setMicrophone(undefined)
      return
    }
    const delay = [1000, 3000, 7000][attempts.current++]
    setTransport('reconnecting'); setNotice('Connection interrupted. Reconnecting…')
    retryTimer.current = window.setTimeout(() => void connect(true), delay)
  }
  const onConnected = () => {
    window.clearTimeout(stableTimer.current)
    stableTimer.current = window.setTimeout(() => { attempts.current = 0 }, 60000)
  }
  return <>
    <header className="topbar">
      <div className="brand"><span className="brand-mark"><Icon name="wave"/></span>
        <span>Service Studio</span><span className="brand-divider"/><span className="brand-sub">Voice operations</span></div>
      <div className="header-actions">
        <span className={`connection-pill ${transport}`} role="status"><i/>{{
          offline: 'Offline', connecting: 'Connecting', connected: 'Connected', reconnecting: 'Reconnecting',
        }[transport]}</span>
        <button className="settings-toggle" aria-expanded={settingsOpen} onClick={() => setSettingsOpen(!settingsOpen)}>Settings</button>
      </div>
    </header>
    {settingsOpen && <div className="settings-container"><ConnectionPanel onSaved={() => {
      if (session) setNotice('Settings saved. Reconnect to use them.')
    }}/></div>}
    {session ? <Suspense fallback={<Workspace stage="connecting" connected={false} micEnabled={false}
      messages={[]} error={notice} onConnect={() => void connect()} onDisconnect={disconnect}/>}>
      <SessionRoom session={session} microphone={microphone} onDisconnect={disconnect} onConnected={onConnected}
        onDrop={dropped} onTransport={setTransport} notice={notice}/>
    </Suspense> :
      <Workspace stage={transport === 'offline' ? 'offline' : 'connecting'} connected={false} micEnabled={false}
        messages={[]} error={notice} onConnect={() => void connect()} onDisconnect={disconnect} />}
  </>
}
