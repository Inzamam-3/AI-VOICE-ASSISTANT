import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const vite = await createServer({
  server: { middlewareMode: true },
  appType: 'custom',
})

try {
  const { Workspace } = await vite.ssrLoadModule('/src/Workspace.tsx')
  for (const connected of [false, true]) {
    const markup = renderToStaticMarkup(createElement(Workspace, {
      stage: connected ? 'listening' : 'offline',
      connected,
      micEnabled: connected,
      messages: connected ? [{ id: '1', role: 'agent', text: 'The recorded ETA is 02:00 PM.' }] : [],
      error: '',
      onConnect() {},
    }))
    assert.doesNotMatch(markup, /youtube|youtu\.be|timestamp|chapter|video|\b\d{1,2}:\d{2}:\d{2}\b/i)
  }
  console.log('Rendered workspace has no media attribution or timecodes.')
} finally {
  await vite.close()
}
