/* A small browser client. Voice recognition stays in the browser; text can use REST or WebSocket. */
const $ = (id) => document.getElementById(id)
const API_KEY = 'torque-api-base-url'
const API_DEFAULT = 'http://127.0.0.1:8000'
const GREETING = "Hi! I’m your Torque Studio vehicle assistant. What is the make and model of your car, and what problem are you experiencing today?"

const ui = {
  status: $('connection-status'), stage: $('stage-status'), transcriptStatus: $('transcript-status'),
  connect: $('connect-button'), mode: $('voice-mode'), orb: $('voice-orb'), messages: $('messages'),
  form: $('chat-form'), question: $('question'), mute: $('mute-button'), interrupt: $('interrupt-button'),
  side: $('side-panel'), solution: $('solution-content'), schedule: $('schedule-content'), settings: $('settings-content'),
  sideTitle: $('side-title'), sideEyebrow: $('side-eyebrow'), toast: $('toast'),
}

let backendOnline = false
let connected = false
let muted = false
let sessionId = ''
let recognition = null
let socket = null
let pendingReply = null
let localState = freshState()
let reviewText = ''
let toastTimer = 0

function freshState() {
  return { car_model: '', primary_issue: '', answers_collected: [], questions_asked: 0, stage: 'gathering_details' }
}

function apiBase() {
  const saved = (localStorage.getItem(API_KEY) || API_DEFAULT).trim().replace(/\/+$/, '')
  try {
    const parsed = new URL(saved)
    return ['http:', 'https:'].includes(parsed.protocol) && parsed.hostname ? saved : API_DEFAULT
  } catch { return API_DEFAULT }
}

function normalizeApiBase(value) {
  try {
    const parsed = new URL(value.trim())
    if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.hostname) return ''
    return parsed.toString().replace(/\/+$/, '')
  } catch { return '' }
}

function apiSocketUrl() {
  const address = new URL(apiBase())
  address.protocol = address.protocol === 'https:' ? 'wss:' : 'ws:'
  address.pathname = '/ws/voice'
  address.search = ''
  return address.toString()
}

async function request(path, options = {}) {
  const response = await fetch(`${apiBase()}${path}`, {
    ...options,
    signal: AbortSignal.timeout(options.timeout || 8000),
    headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.message || 'Please try again in a moment.')
  return data
}

async function checkBackend() {
  try {
    const health = await request('/health', { timeout: 3500 })
    backendOnline = health.status === 'ok'
  } catch {
    backendOnline = false
  }
  return backendOnline
}

function setStatus(label, orb = '') {
  for (const node of [ui.status, ui.stage, ui.transcriptStatus]) node.textContent = label
  ui.orb.classList.toggle('listening', orb === 'listening')
  ui.orb.classList.toggle('speaking', orb === 'speaking')
}

function friendlyToast(message) {
  ui.toast.textContent = message
  ui.toast.hidden = false
  window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => { ui.toast.hidden = true }, 3500)
}

function addMessage(role, text) {
  const welcome = ui.messages.querySelector('.welcome-card')
  if (welcome) welcome.remove()
  const message = document.createElement('article')
  message.className = `message ${role}`
  const label = document.createElement('div')
  label.className = 'message-meta'
  label.textContent = role === 'user' ? 'You' : 'Torque Studio'
  const content = document.createElement('p')
  content.textContent = text
  message.append(label, content)
  ui.messages.append(message)
  ui.messages.scrollTop = ui.messages.scrollHeight
}

function say(text) {
  if (muted || !('speechSynthesis' in window)) return
  window.speechSynthesis.cancel()
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = $('speech-locale').value
  utterance.rate = 0.97
  utterance.onstart = () => { setStatus('Speaking', 'speaking'); $('tts-state').textContent = 'Speaking' }
  utterance.onend = () => {
    $('tts-state').textContent = 'Ready'
    if (connected) setStatus('Listening', 'listening')
  }
  window.speechSynthesis.speak(utterance)
}

async function startConversation(withVoice) {
  if (connected) return
  connected = true
  sessionId = `local-${crypto.randomUUID()}`
  localState = freshState()
  setStatus('Connecting…')
  ui.connect.textContent = 'Disconnect'
  ui.mute.disabled = false
  ui.interrupt.disabled = false
  ui.mode.textContent = 'Starting a friendly chat…'
  addMessage('assistant', GREETING)
  if (withVoice) {
    startRecognition()
    say(GREETING)
  }

  if (await checkBackend()) {
    try {
      const session = await request('/session/start', { method: 'POST' })
      sessionId = session.session_id
      openSocket()
    } catch { backendOnline = false }
  }

  ui.mode.textContent = backendOnline ? 'Connected' : 'Connected · Local Mode'
  if (window.speechSynthesis?.speaking) setStatus('Speaking', 'speaking')
  else setStatus(backendOnline ? 'Connected' : 'Connected · Local Mode')
}

function stopConversation() {
  connected = false
  if (recognition) {
    recognition.onend = null
    try { recognition.stop() } catch { /* It may already be stopped. */ }
  }
  recognition = null
  socket?.close()
  socket = null
  pendingReply = null
  if ('speechSynthesis' in window) window.speechSynthesis.cancel()
  ui.connect.textContent = 'Connect'
  ui.mute.disabled = true
  ui.interrupt.disabled = true
  ui.mode.textContent = 'Ready when you are'
  setStatus('Ready')
}

function openSocket() {
  try {
    socket = new WebSocket(apiSocketUrl())
    socket.onmessage = (event) => {
      let data
      try { data = JSON.parse(event.data) } catch { return }
      if (data.type === 'reply' && pendingReply) {
        const resolve = pendingReply
        pendingReply = null
        resolve(data)
      }
    }
    socket.onerror = () => { socket?.close(); socket = null }
    socket.onclose = () => { socket = null }
  } catch { socket = null }
}

function startRecognition() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
  if (!SpeechRecognition) {
    ui.mode.textContent = backendOnline ? 'Connected · Type a question to chat' : 'Connected · Local text mode'
    return
  }
  recognition = new SpeechRecognition()
  recognition.continuous = true
  recognition.interimResults = true
  recognition.lang = $('speech-locale').value
  recognition.onstart = () => { $('mic-state').textContent = 'On'; if (!('speechSynthesis' in window) || !window.speechSynthesis.speaking) setStatus('Listening', 'listening') }
  recognition.onspeechstart = () => {
    if ($('barge-in').checked && 'speechSynthesis' in window && window.speechSynthesis.speaking) {
      window.speechSynthesis.cancel()
      $('tts-state').textContent = 'Interrupted'
    }
  }
  recognition.onresult = (event) => {
    let interim = ''
    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const result = event.results[index]
      const text = result[0].transcript.trim()
      if (!result.isFinal) { interim += text; continue }
      const confidence = Number(result[0].confidence || 1)
      if (confidence < 0.38) showReview(text)
      else void sendMessage(text)
    }
    if (interim) ui.mode.textContent = `Hearing: ${interim.slice(0, 90)}`
    else if (connected && !window.speechSynthesis?.speaking) ui.mode.textContent = backendOnline ? 'Listening…' : 'Listening · Local Mode'
  }
  recognition.onerror = (event) => {
    $('mic-state').textContent = event.error === 'not-allowed' ? 'Unavailable' : 'Ready'
    ui.mode.textContent = event.error === 'not-allowed' ? 'Text chat is ready' : 'Listening · Local Mode'
  }
  recognition.onend = () => {
    $('mic-state').textContent = 'Ready'
    if (connected) window.setTimeout(() => { try { recognition?.start() } catch { /* Browser may still be winding down. */ } }, 250)
  }
  try { recognition.start() } catch { ui.mode.textContent = 'Text chat is ready' }
}

function showReview(text) {
  reviewText = text
  $('heard-text').textContent = `I heard: “${text}”`
  $('review-chip').hidden = false
}

function detectIssue(text) {
  const value = text.toLowerCase().replace(/[’]/g, "'")
  if (/won't start|will not start|no start|starter|alternator|battery|clicking|crank/.test(value)) return 'starting'
  if (/brake|soft pedal|spongy|caliper|squeal|grind/.test(value)) return 'brakes'
  if (/overheat|coolant|temperature warning|hot engine/.test(value)) return 'overheating'
  if (/air conditioning|\ba\/c\b|\bac\b|heater/.test(value)) return 'air_conditioning'
  if (/noise|vibration|shaking|rattle|misfire|obd|alignment|suspension|relay/.test(value)) return 'noise_vibration'
  return ''
}

function detectModel(text) {
  const match = text.match(/\b(honda|hyundai|toyota|ford|kia|mazda|nissan|volkswagen|vw|bmw|audi|chevrolet|tata|maruti|suzuki|mahindra|skoda)\s+([a-z0-9-]+)/i)
  return match ? `${match[1][0].toUpperCase()}${match[1].slice(1)} ${match[2][0].toUpperCase()}${match[2].slice(1)}` : ''
}

function localReply(text) {
  if (/\b(slot|schedule|appointment)\b/i.test(text)) {
    const operations = { schedule: [{ day: 'tomorrow', slots: ['09:00 AM', '12:00 PM', '03:30 PM'] }], deliveries: [{ order_id: 'ORD-1001', part: 'Front brake pads', status: 'out for delivery', eta: 'today, about 45 minutes' }] }
    return { message: 'I can help with that. Tomorrow has sample openings at 9:00 AM, noon, and 3:30 PM. Would you like to check anything else?', stage: 'follow_up', operations }
  }
  const data = {
    starting: { questions: ['Do the dashboard lights come on, and do you hear a click when you turn the key?', 'Does the engine turn over, or does it stay silent?'], cause: 'A weak 12-volt battery or a starter connection is a common cause; a battery and starting-system test can narrow it down.', safety: 'If you smell fuel or see smoke, stop trying to start it and move away. Avoid repeated long cranking attempts.', tools: ['Owner’s manual', 'Flashlight'], tag: 'DIY observations, then mechanic if unresolved', checklist: ['Note whether it clicks or cranks', 'Check dash lights', 'Arrange a battery and starter test'] },
    brakes: { questions: ['Does the pedal sink toward the floor, or is there a brake warning light?', 'Do you hear grinding or squealing, and has stopping distance changed?'], cause: 'Worn brake parts or a hydraulic problem are possible; the brakes need an in-person inspection.', safety: 'If the pedal sinks, braking feels reduced, or a red brake warning is on, do not drive. Park safely and arrange a tow.', tools: ['Owner’s manual', 'Flashlight'], tag: 'Mechanic inspection; tow if braking is reduced', checklist: ['Check brake warning lights', 'Do not drive if pedal sinks', 'Request a brake and fluid inspection'] },
    overheating: { questions: ['Did the temperature rise while idling or driving, and is a warning light on?', 'Have you seen steam or a coolant leak after the engine cooled?'], cause: 'Low coolant, a leak, or a cooling fan or circulation fault may be involved.', safety: 'Pull over safely and switch the engine off. Never open a hot cooling-system cap; arrange a tow if it stays hot.', tools: ['Owner’s manual', 'Flashlight'], tag: 'Mechanic inspection', checklist: ['Stop safely and let the engine cool', 'Look at the cold reservoir only', 'Arrange a cooling-system check'] },
    air_conditioning: { questions: ['Is the air warm all the time, or only when the car is stopped?', 'Do you hear clicking, or notice a warning light or burning smell?'], cause: 'Airflow, a fan, or refrigerant-system trouble could explain weak cooling.', safety: 'If there is a burning smell or smoke, switch the system off and have it checked.', tools: ['Owner’s manual'], tag: 'DIY observations, then mechanic', checklist: ['Compare airflow at low and high fan', 'Note when cooling changes', 'Ask a shop to inspect the system'] },
    noise_vibration: { questions: ['When does it happen: at idle, while accelerating, braking, or over bumps?', 'Is a warning light on, and did it start after recent service?'], cause: 'The timing helps narrow it down; mounts, tires, suspension, or engine operation may be involved.', safety: 'If steering, braking, or vehicle control changes, stop safely and arrange an inspection.', tools: ['Owner’s manual', 'Flashlight'], tag: 'Mechanic inspection if persistent or severe', checklist: ['Note speed and conditions', 'Check warning lights', 'Request an inspection if it persists'] },
  }
  const state = localState
  state.car_model = detectModel(text) || state.car_model
  state.primary_issue = detectIssue(text) || state.primary_issue
  if (!state.primary_issue) return { message: 'What problem are you noticing, and when does it happen?', stage: 'gathering_details' }
  if (!state.car_model) return { message: 'What make and model is the car?', stage: 'gathering_details' }
  const issue = data[state.primary_issue]
  if (state.questions_asked > state.answers_collected.length) state.answers_collected.push(text)
  if (state.questions_asked < issue.questions.length) {
    const message = issue.questions[state.questions_asked++]
    return { message, stage: 'gathering_details' }
  }
  state.stage = 'follow_up'
  const solution = { car_model: state.car_model, likely_cause: issue.cause, safety: issue.safety, tools_needed: issue.tools, tag: issue.tag, checklist: issue.checklist, issue: state.primary_issue }
  return { message: `For your ${state.car_model}, ${issue.cause} Safety first: ${issue.safety} Next, ${issue.checklist.join('; ')}. Would you like to check anything else or see open service slots?`, solution, stage: 'follow_up' }
}

async function sendMessage(rawText) {
  const text = rawText.trim().slice(0, 500)
  if (!text) return
  if (!connected) await startConversation(false)
  $('review-chip').hidden = true
  addMessage('user', text)
  const localBackup = localReply(text)
  setStatus('Thinking')
  $('llm-state').textContent = backendOnline ? 'Working' : 'Local'
  try {
    let response
    if (socket?.readyState === WebSocket.OPEN) {
      response = await new Promise((resolve, reject) => {
        const timeout = window.setTimeout(() => { pendingReply = null; reject(new Error('Please try again.')) }, 8000)
        pendingReply = (data) => { window.clearTimeout(timeout); resolve(data) }
        socket.send(JSON.stringify({ session_id: sessionId, text }))
      })
    } else if (backendOnline) {
      response = await request('/chat', { method: 'POST', body: JSON.stringify({ session_id: sessionId, text }) })
    } else {
      response = localBackup
    }
    if (response.session_id) sessionId = response.session_id
    addMessage('assistant', response.message)
    if (response.solution) renderSolution(response.solution)
    if (response.operations) renderOperations(response.operations)
    setStatus(response.stage === 'gathering_details' ? 'Listening' : 'Connected')
    say(response.message)
  } catch {
    backendOnline = false
    const fallback = localBackup
    addMessage('assistant', fallback.message)
    if (fallback.solution) renderSolution(fallback.solution)
    ui.mode.textContent = 'Connected · Local Mode'
    setStatus(fallback.stage === 'gathering_details' ? 'Listening · Local Mode' : 'Connected · Local Mode')
    say(fallback.message)
  } finally {
    $('llm-state').textContent = 'Ready'
  }
}

function renderSolution(solution) {
  const rows = [
    ['Vehicle', solution.car_model || 'Your vehicle'], ['Likely cause', solution.likely_cause || 'Needs more inspection'],
    ['Safety', solution.safety || 'Use caution and get an inspection if symptoms continue'],
    ['DIY / Mechanic', solution.tag || 'Mechanic inspection'], ['Tools needed', (solution.tools_needed || []).join(', ') || 'None'],
  ]
  const grid = document.createElement('div')
  grid.className = 'solution-grid'
  for (const [label, value] of rows) {
    const cell = document.createElement('div')
    cell.className = 'solution-cell'
    const heading = document.createElement('strong')
    heading.textContent = label
    const body = document.createElement('span')
    body.textContent = value
    cell.append(heading, body)
    grid.append(cell)
  }
  const list = document.createElement('ul')
  for (const step of solution.checklist || []) {
    const item = document.createElement('li')
    item.textContent = step
    list.append(item)
  }
  ui.solution.replaceChildren(grid, list)
  openPanel('solution')
}

async function loadOperations() {
  try { renderOperations(await request('/ops')) }
  catch {
    renderOperations({ schedule: [{ day: 'tomorrow', slots: ['09:00 AM', '12:00 PM', '03:30 PM'] }], deliveries: [{ order_id: 'ORD-1001', part: 'Front brake pads', status: 'out for delivery', eta: 'today, about 45 minutes' }] })
  }
}

function renderOperations(data) {
  const schedule = document.createElement('div')
  for (const day of data.schedule || []) {
    const item = document.createElement('p')
    item.textContent = `${day.day || day.date}: ${(day.slots || []).join(' · ') || 'No open sample slots'}`
    schedule.append(item)
  }
  const deliveries = document.createElement('div')
  for (const order of data.deliveries || []) {
    const item = document.createElement('p')
    item.textContent = `${order.order_id}: ${order.part || order.part_name} · ${order.status} · ${order.eta || order.eta_iso}`
    deliveries.append(item)
  }
  ui.schedule.replaceChildren()
  const heading = document.createElement('h3')
  heading.textContent = 'Open service slots'
  const deliveryHeading = document.createElement('h3')
  deliveryHeading.textContent = 'Delivery ETAs'
  ui.schedule.append(heading, schedule, deliveryHeading, deliveries)
}

function openPanel(name) {
  ui.side.hidden = false
  ui.solution.hidden = name !== 'solution'
  ui.schedule.hidden = name !== 'schedule'
  ui.settings.hidden = name !== 'settings'
  ui.sideTitle.textContent = name === 'solution' ? 'Custom Solution' : name === 'schedule' ? 'Schedule / ETA' : 'Settings'
  ui.sideEyebrow.textContent = name === 'settings' ? 'Your preferences' : 'Torque Studio'
  if (name === 'schedule') void loadOperations()
}

function closePanel() { ui.side.hidden = true }

async function sendPrompt(text) {
  ui.question.value = text
  await sendMessage(text)
  ui.question.value = ''
}

function chooseTheme(name) {
  document.body.classList.remove('theme-slate', 'theme-midnight')
  if (name !== 'obsidian') document.body.classList.add(`theme-${name}`)
  localStorage.setItem('torque-theme', name)
}

ui.connect.addEventListener('click', () => connected ? stopConversation() : void startConversation(true))
ui.form.addEventListener('submit', (event) => {
  event.preventDefault()
  const text = ui.question.value.trim()
  if (text) { void sendMessage(text); ui.question.value = '' }
})
ui.messages.addEventListener('click', (event) => {
  const button = event.target.closest('[data-prompt]')
  if (button) void sendPrompt(button.dataset.prompt)
})
$('solution-tab').addEventListener('click', () => openPanel('solution'))
$('schedule-tab').addEventListener('click', () => openPanel('schedule'))
$('settings-tab').addEventListener('click', () => openPanel('settings'))
$('close-panel').addEventListener('click', closePanel)
ui.mute.addEventListener('click', () => {
  muted = !muted
  ui.mute.textContent = muted ? 'Unmute voice' : 'Mute voice'
  if (muted) window.speechSynthesis?.cancel()
})
ui.interrupt.addEventListener('click', () => {
  window.speechSynthesis?.cancel()
  $('tts-state').textContent = 'Interrupted'
  setStatus(connected ? 'Listening' : 'Ready', connected ? 'listening' : '')
})
$('confirm-heard').addEventListener('click', () => { $('review-chip').hidden = true; void sendMessage(reviewText) })
$('edit-heard').addEventListener('click', () => { $('review-chip').hidden = true; ui.question.value = reviewText; ui.question.focus() })
$('rehear').addEventListener('click', () => { $('review-chip').hidden = true; try { recognition?.start() } catch { /* Already listening. */ } })
$('speech-locale').addEventListener('change', () => { localStorage.setItem('torque-speech-locale', $('speech-locale').value); if (recognition) recognition.lang = $('speech-locale').value })
$('theme-select').addEventListener('change', (event) => chooseTheme(event.target.value))
$('test-api').addEventListener('click', async () => {
  const value = normalizeApiBase($('api-url').value)
  if (!value) { $('settings-feedback').textContent = 'Please enter a full web address, then try again.'; return }
  localStorage.setItem(API_KEY, value)
  const okay = await checkBackend()
  $('settings-feedback').textContent = okay ? 'Connection looks good.' : 'Not ready yet. Check the address and try again.'
})
$('save-api').addEventListener('click', async () => {
  const value = normalizeApiBase($('api-url').value)
  if (!value) { $('settings-feedback').textContent = 'Please enter a full web address, then try again.'; return }
  localStorage.setItem(API_KEY, value)
  backendOnline = await checkBackend()
  $('settings-feedback').textContent = 'Saved on this device.'
  if (connected && backendOnline) openSocket()
})
document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closePanel() })

const savedTheme = localStorage.getItem('torque-theme') || 'obsidian'
$('theme-select').value = savedTheme
chooseTheme(savedTheme)
$('speech-locale').value = localStorage.getItem('torque-speech-locale') || 'en-US'
$('api-url').value = apiBase()
void checkBackend()
