import { LiveKitRoom } from '@livekit/components-react'
import { LiveSession } from './LiveSession'
import type { SessionToken, Transport } from './types'

export default function SessionRoom({ session, microphone, onDisconnect, onConnected, onDrop, onTransport, notice }: {
  session: SessionToken; microphone?: MediaStreamTrack; onDisconnect: () => void; onConnected: () => void
  onDrop: () => void; onTransport: (state: Transport) => void; notice: string
}) {
  return <LiveKitRoom serverUrl={session.url} token={session.token} connect audio={false} video={false}
    onConnected={onConnected} onError={onDrop} onDisconnected={onDrop}>
    <LiveSession microphone={microphone} onDisconnect={onDisconnect} onTransport={onTransport}
      onStalled={onDrop} notice={notice}/>
  </LiveKitRoom>
}
