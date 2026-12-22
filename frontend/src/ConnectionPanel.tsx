import { useEffect, useState } from 'react'
import { jsonBody, requestJson } from './types'
import type { ConnectionInput, ConnectionSettings } from './types'

export function ConnectionPanel({ onSaved }: { onSaved: () => void }) {
  const [settings, setSettings] = useState<ConnectionSettings>()
  const [key, setKey] = useState('')
  const [clearKey, setClearKey] = useState(false)
  const [message, setMessage] = useState('')
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    void requestJson<ConnectionSettings>('/api/connection').then(setSettings).catch(err => {
      setFailed(true); setMessage(err instanceof Error ? err.message : 'Settings could not be loaded.')
    })
  }, [])
  const submit = async (save: boolean) => {
    if (!settings || busy) return
    setBusy(true); setMessage(''); setFailed(false)
    const input: ConnectionInput = { base_url: settings.base_url, model: settings.model, api_key: key, clear_key: clearKey }
    try {
      await requestJson(save ? '/api/connection' : '/api/connection/test', {
        ...jsonBody(input), method: save ? 'PUT' : 'POST',
      })
      setMessage(save ? 'Settings saved. Reconnect to use them.' : 'Connection is working.')
      if (save) {
        setKey(''); setClearKey(false)
        setSettings(await requestJson<ConnectionSettings>('/api/connection'))
        onSaved()
      }
    } catch (err) { setFailed(true); setMessage(err instanceof Error ? err.message : 'Connection failed.') }
    finally { setBusy(false) }
  }
  return <section className="settings-panel card" aria-label="Connection settings">
    <div className="settings-heading"><div><span className="eyebrow">Configuration</span><h2>Connection settings</h2></div></div>
    {settings && <form onSubmit={e => { e.preventDefault(); void submit(true) }}>
      <div className="settings-fields">
        <label>API base URL<input required type="url" value={settings.base_url}
          onChange={e => setSettings({ ...settings, base_url: e.target.value })} placeholder="http://127.0.0.1:11434/v1"/></label>
        <label>Model<input required value={settings.model} onChange={e => setSettings({ ...settings, model: e.target.value })}/></label>
        <label>API key<input type="password" autoComplete="new-password" value={key} onChange={e => setKey(e.target.value)}
          placeholder={settings.key_configured ? '••••••••  Saved key' : 'Optional for local models'}/></label>
      </div>
      {settings.key_configured && <label className="clear-key"><input type="checkbox" checked={clearKey} onChange={e => setClearKey(e.target.checked)}/> Remove saved key</label>}
      <div className="settings-actions">
        <button type="button" className="secondary" disabled={busy} onClick={() => void submit(false)}>Test Connection</button>
        <button className="primary" disabled={busy}>{busy ? 'Checking…' : 'Save settings'}</button>
      </div>
    </form>}
    {message && <p className={failed ? 'data-error' : 'success-message'} role="status">{message}</p>}
  </section>
}
