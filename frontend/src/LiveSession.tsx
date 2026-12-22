import { useCallback, useEffect, useRef, useState } from 'react'
import { RoomAudioRenderer, StartAudio, useConnectionState, useLocalParticipant, useRoomContext, useTracks } from '@livekit/components-react'
import { ConnectionState, RoomEvent, Track } from 'livekit-client'
import { Workspace } from './Workspace'
import type { Message, Stage, Transport } from './types'

const stages = new Set<Stage>(['listening', 'transcribing', 'thinking', 'speaking', 'clarifying'])
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object'

export function LiveSession({ microphone, onDisconnect, onTransport, onStalled, notice }: {
  microphone?: MediaStreamTrack; onDisconnect: () => void; onTransport: (state: Transport) => void;
  onStalled: () => void; notice: string
}) {
  const room = useRoomContext()
  const connection = useConnectionState(room)
  const { localParticipant, isMicrophoneEnabled, microphoneTrack } = useLocalParticipant()
  const tracks = useTracks([Track.Source.Microphone], { onlySubscribed: true })
  const [stage, setStage] = useState<Stage>('waiting')
  const [messages, setMessages] = useState<Message[]>([])
  const [interim, setInterim] = useState('')
  const [error, setError] = useState('')
  const published = useRef<MediaStreamTrack>()
  const stalled = useRef(onStalled)
  useEffect(() => { stalled.current = onStalled }, [onStalled])
  useEffect(() => {
    if (connection !== ConnectionState.Connected || stage !== 'waiting') return
    const timer = window.setTimeout(() => stalled.current(), 120000)
    return () => window.clearTimeout(timer)
  }, [connection, stage])
  useEffect(() => {
    onTransport(connection === ConnectionState.Connected ? 'connected' :
      connection === ConnectionState.Reconnecting ? 'reconnecting' : 'connecting')
  }, [connection, onTransport])
  useEffect(() => {
    if (!microphone || connection !== ConnectionState.Connected || published.current === microphone) return
    published.current = microphone
    void localParticipant.publishTrack(microphone, { source: Track.Source.Microphone }).catch(() => {
      published.current = undefined
      setError('Microphone could not be enabled. Try unmuting.')
    })
  }, [microphone, connection, localParticipant])
  useEffect(() => {
    const receive = (bytes: Uint8Array, _participant: unknown, _kind: unknown, topic?: string) => {
      if (topic !== 'telemetry') return
      try {
        const event: unknown = JSON.parse(new TextDecoder().decode(bytes))
        if (!object(event) || !object(event.data)) return
        const data = event.data
        if (event.type === 'stage' && typeof data.stage === 'string' && stages.has(data.stage as Stage)) {
          setStage(data.stage as Stage)
          if (data.stage === 'listening' || data.stage === 'clarifying') setInterim('')
        } else if (event.type === 'transcript' && typeof data.text === 'string' &&
          (data.role === 'user' || data.role === 'agent')) {
          if (data.is_final === false) { setInterim(data.text); return }
          setInterim('')
          const message: Message = { id: String(data.id), role: data.role, text: data.text }
          setMessages(previous => previous.some(m => m.id === message.id) ? previous : [...previous, message].slice(-100))
        }
      } catch { /* Ignore malformed session events. */ }
    }
    room.on(RoomEvent.DataReceived, receive)
    return () => { room.off(RoomEvent.DataReceived, receive) }
  }, [room])
  const control = useCallback(async (action: string, text?: string) => {
    try {
      setError('')
      await localParticipant.publishData(new TextEncoder().encode(JSON.stringify({ action, text })),
        { reliable: true, topic: 'control' })
    } catch { setError('Could not send the command. Please try again.') }
  }, [localParticipant])
  const toggleMic = async () => {
    try { await localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled); setError('') }
    catch { setError('Microphone access failed. Check browser permissions and try again.') }
  }
  const remote = tracks.find(t => t.participant.identity !== localParticipant.identity)?.publication.track?.mediaStreamTrack
  const track = stage === 'speaking' ? remote : microphoneTrack?.track?.mediaStreamTrack
  const connected = connection === ConnectionState.Connected
  return <>
    <RoomAudioRenderer/><StartAudio label="Enable assistant audio"/>
    <Workspace stage={connected ? stage : 'connecting'} connected={connected} micEnabled={isMicrophoneEnabled}
      messages={messages} interim={interim} track={track} error={error || notice}
      onConnect={() => {}} onDisconnect={onDisconnect} onMic={() => void toggleMic()}
      onInterrupt={() => void control('interrupt')} onRetry={() => void control('retry_last')}
      onQuery={text => void control('text_query', text)} />
  </>
}
