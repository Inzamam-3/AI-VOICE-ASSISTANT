import { useEffect, useRef, useState } from 'react'
import { Icon } from './Icons'
import { VoiceOrb } from './VoiceOrb'
import { requestJson } from './types'
import type { ContextData, Message, Stage } from './types'

interface Props {
  stage: Stage
  connected: boolean
  micEnabled: boolean
  messages: Message[]
  interim?: string
  track?: MediaStreamTrack
  error: string
  onConnect: () => void
  onDisconnect?: () => void
  onMic?: () => void
  onInterrupt?: () => void
  onRetry?: () => void
  onQuery?: (text: string) => void
}
const labels: Record<Stage, string> = {
  offline: 'Ready to connect', connecting: 'Connecting', waiting: 'Waiting for assistant',
  listening: 'Listening', transcribing: 'Transcribing', thinking: 'Thinking',
  speaking: 'Speaking', clarifying: 'Clarifying',
}
const prompts = ['What slots are open tomorrow?', 'Track order ORD-1001', 'What time is it?']

function Operations() {
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<'schedule' | 'deliveries'>('schedule')
  const [data, setData] = useState<ContextData>()
  const [error, setError] = useState('')
  useEffect(() => {
    if (!open) return
    let active = true
    const refresh = () => void requestJson<ContextData>('/api/context').then(result => {
      if (active) { setData(result); setError('') }
    }).catch(() => { if (active) setError('Operational records are temporarily unavailable.') })
    refresh()
    const timer = window.setInterval(refresh, 30000)
    return () => { active = false; window.clearInterval(timer) }
  }, [open])
  return <section className="drawer card">
    <button className="drawer-heading" onClick={() => setOpen(!open)} aria-expanded={open} aria-controls="operations-body">
      <span className="drawer-title"><span className="small-icon"><Icon name="layers"/></span>
        <span><strong>Operations</strong><small>Schedule and delivery records</small></span></span>
      <Icon name="chevron" className={open ? 'chevron open' : 'chevron'}/>
    </button>
    {open && <div id="operations-body" className="drawer-body">
      <div className="tabs" role="tablist" aria-label="Operational records">
        {(['schedule', 'deliveries'] as const).map(item =>
          <button key={item} role="tab" aria-selected={tab === item} onClick={() => setTab(item)}>{item}</button>)}
      </div>
      {error && <p className="data-error" role="status">{error}</p>}
      <div role="tabpanel" className="drawer-content">
        {tab === 'schedule' && data && <div className="records-grid">{data.schedule.map(day =>
          <div className="record" key={day.date}><strong>{day.date}</strong><small>Open slots</small>
            <p>{day.slots.join(' · ') || 'No open slots'}</p></div>)}</div>}
        {tab === 'deliveries' && data && <div className="records-grid">{data.deliveries.length === 0 && <p>No delivery records.</p>}
          {data.deliveries.map(order => <div className="record" key={order.order_id}>
            <strong>{order.order_id}</strong><small>{order.part_name}</small>
            <p>{order.status.replaceAll('_', ' ')} · {Number.isNaN(Date.parse(order.eta_iso)) ? 'ETA unavailable' : new Date(order.eta_iso).toLocaleString()}</p>
            <small>Updated {new Date(order.updated_at).toLocaleString()}</small></div>)}</div>}
      </div>
      {data && data.data_mode === 'demo' && <p className="checked">Demo records</p>}
    </div>}
  </section>
}

export function Workspace(props: Props) {
  const { stage, messages, interim, track, connected, micEnabled, error } = props
  const [draft, setDraft] = useState('')
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (messages.length || interim) end.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [messages, interim])
  const send = () => {
    if (connected && draft.trim()) { props.onQuery?.(draft.trim()); setDraft('') }
  }
  return <main className="workspace">
    <div className="page-intro">
      <div><div className="eyebrow accent">Operations workspace</div><h1>Voice console</h1>
        <p>Talk with your service assistant and check current operational records.</p></div>
    </div>
    <div className="console-grid">
      <section className="stage-card" aria-label="Voice stage">
        <div className="stage-top"><div><span className="stage-eyebrow">Audio session</span><h2>Voice stage</h2></div>
          <div className={`stage-status ${connected ? 'active' : ''}`} role="status"><span/>{labels[stage]}</div>
        </div>
        <div className="orb-wrap"><VoiceOrb track={track} stage={stage}/></div>
        <div className="stage-bottom">
          {error && <p className="stage-error" role="alert">{error}</p>}
          {!connected ? <div className="connect-row"><div><strong>Start a voice session</strong><small>Microphone access is requested on connect.</small></div>
            {stage === 'connecting' ? <button className="stage-control" onClick={props.onDisconnect}>Cancel</button> :
              <button className="primary" onClick={props.onConnect}><Icon name="mic"/>Connect</button>}</div>
          : <div className="control-row">
            <button className="stage-control" onClick={props.onMic} aria-label={micEnabled ? 'Mute microphone' : 'Enable microphone'}>
              <Icon name={micEnabled ? 'mic' : 'mute'}/>{micEnabled ? 'Mute' : 'Unmute'}</button>
            <button className="stage-control" onClick={props.onInterrupt}><Icon name="stop"/>Interrupt</button>
            <button className="stage-control" disabled={!messages.some(m => m.role === 'user')} onClick={props.onRetry}><Icon name="retry"/>Retry</button>
            <button className="stage-control disconnect" onClick={props.onDisconnect}><Icon name="power"/>Disconnect</button>
          </div>}
        </div>
      </section>
      <section className="transcript-card card" aria-label="Session transcript">
        <div className="panel-heading"><div><span className="eyebrow">Conversation</span><h2>Live transcript</h2></div>
          <span className={`live-badge ${connected ? 'on' : ''}`}><i/>{connected ? 'Live' : 'Offline'}</span></div>
        <div className="transcript-body" aria-live="polite" aria-relevant="additions text">
          {messages.length === 0 && !interim ? <div className="empty-state">
            <div className="empty-icon"><Icon name="wave"/></div>
            <strong>Your conversation starts here</strong><p>Speech and assistant responses will appear as the session runs.</p>
            <div className="prompt-list"><span className="eyebrow">Try asking</span>
              {prompts.map(prompt => <button key={prompt} onClick={() => connected ? props.onQuery?.(prompt) : setDraft(prompt)}>
                {prompt}<Icon name="send"/></button>)}</div>
          </div> : messages.map(message => <div className={`message ${message.role}`} key={message.id}>
            <div className="message-meta"><strong>{message.role === 'user' ? 'You' : 'Service Studio'}</strong></div><p>{message.text}</p></div>)}
          {interim && <div className="message user interim"><div className="message-meta"><strong>You · transcribing</strong></div><p>{interim}</p></div>}
          <div ref={end}/>
        </div>
        <form className="query-form" onSubmit={event => { event.preventDefault(); send() }}>
          <label className="sr-only" htmlFor="query">Type a question</label>
          <input id="query" value={draft} onChange={e => setDraft(e.target.value)} maxLength={500} placeholder={connected ? 'Type a question…' : 'Prepare a question…'}/>
          <button aria-label="Send question" disabled={!connected || !draft.trim()}><Icon name="send"/></button>
        </form>
        <div className="transcript-spacer"/>
      </section>
    </div>
    <Operations/>
  </main>
}
