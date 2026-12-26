/* Small browser client: Python owns grounded advice; Web Speech powers the local voice. */
const $ = (id) => document.getElementById(id)
const API_KEY = 'torque-api-base-url'
const API_DEFAULT = 'http://127.0.0.1:8000'
const GREETING = "Hi! I’m your Torque Studio vehicle assistant. What is the make and model of your car, and what problem are you experiencing today?"

const ui = {
  status: $('connection-status'), stage: $('stage-status'), transcriptStatus: $('transcript-status'),
  connect: $('connect-button'), newSession: $('new-session-button'), mode: $('voice-mode'), orb: $('voice-orb'),
  messages: $('messages'), form: $('chat-form'), question: $('question'), mute: $('mute-button'),
  interrupt: $('interrupt-button'), side: $('side-panel'), solution: $('solution-content'),
  schedule: $('schedule-content'), settings: $('settings-content'), sideTitle: $('side-title'),
  sideEyebrow: $('side-eyebrow'), solutionTab: $('solution-tab'),
}

const LOCAL_ISSUES = {
  brakes: {
    label: 'Brake concern',
    questions: ['Does the brake pedal sink toward the floor, or feel soft on the first press?', 'Is a brake warning light on, do you hear squealing or grinding, or see fluid under the car?'],
    cause: 'Worn brake parts, low fluid, or a hydraulic fault are possible; the brakes need an in-person inspection.',
    safety: 'Do not drive if the pedal sinks, braking is reduced, or a red brake warning is on. Park safely and arrange roadside assistance or a tow.',
    safety_level: 'Stop driving if braking is reduced', tag: 'Mechanic inspection; tow if braking is reduced',
    checklist: ['Check for a brake warning light', 'Do not drive if the pedal sinks or braking is weak', 'Request a brake and fluid inspection'],
  },
  no_start: {
    label: 'Starting problem',
    questions: ['Do the dashboard lights come on, and do you hear a click when you try to start it?', 'Does the engine turn over, or does it stay silent?'],
    cause: 'A weak battery, loose connection, or starter fault could prevent the engine from starting.',
    safety: 'If you smell fuel or see smoke, stop trying to start it and move away. Avoid repeated long cranking attempts.',
    safety_level: 'Avoid repeated cranking; stop if fuel smell or smoke appears', tag: 'DIY observations, then mechanic if unresolved',
    checklist: ['Note whether it clicks or cranks', 'Check dashboard lights', 'Arrange a battery and starter test'],
  },
  battery: {
    label: 'Battery or charging concern',
    questions: ['Are the dashboard lights dim, and does the engine click when you try to start?', 'Has a battery or charging warning light appeared while driving?'],
    cause: 'A weak battery or charging-system issue is possible and needs a battery and alternator test.',
    safety: 'If the car stalls in traffic, move to a safe place and arrange assistance.',
    safety_level: 'Arrange a battery and charging-system check', tag: 'DIY observations, then mechanic test',
    checklist: ['Note warning lights and dim lamps', 'Avoid jump-starting a damaged battery', 'Request a battery and charging test'],
  },
  overheating: {
    label: 'Overheating concern',
    questions: ['Did the temperature rise while idling or driving, and is a warning light on?', 'Have you seen steam or a coolant leak after the engine cooled?'],
    cause: 'Low coolant, a leak, or a cooling fan or circulation fault may be involved.',
    safety: 'Pull over safely and switch the engine off. Never open a hot cooling-system cap; arrange a tow if it stays hot.',
    safety_level: 'Stop safely and switch off an overheating engine', tag: 'Mechanic inspection',
    checklist: ['Stop safely and let the engine cool', 'Look at the cold reservoir only', 'Arrange a cooling-system check'],
  },
  ac: {
    label: 'Air conditioning concern',
    questions: ['Is the air warm all the time, or only when the car is stopped?', 'Do you hear clicking, notice a warning light, or smell something burning?'],
    cause: 'Airflow, a fan, or refrigerant-system trouble could explain weak cooling.',
    safety: 'If there is a burning smell or smoke, switch the system off and have it checked.',
    safety_level: 'Switch off the system if there is smoke or a burning smell', tag: 'DIY observations, then mechanic',
    checklist: ['Compare airflow at low and high fan', 'Note when cooling changes', 'Ask a shop to inspect the system'],
  },
  noise_vibration: {
    label: 'Noise or vibration',
    questions: ['When does it happen: at idle, while accelerating, braking, or over bumps?', 'Is a warning light on, and did it start after recent service?'],
    cause: 'The timing helps narrow it down; mounts, tires, suspension, or engine operation may be involved.',
    safety: 'If steering, braking, or vehicle control changes, stop in a safe place and arrange an inspection.',
    safety_level: 'Stop if steering, braking, or vehicle control changes', tag: 'Mechanic inspection if persistent or severe',
    checklist: ['Note speed and conditions', 'Check warning lights', 'Request an inspection if it persists'],
  },
  steering_suspension: {
    label: 'Steering or suspension concern',
    questions: ['Does the car pull to one side, or is the steering wheel hard to turn?', 'Did this start after a pothole, tire change, or recent repair?'],
    cause: 'Tire pressure, alignment, or a steering and suspension part may need inspection.',
    safety: 'If steering becomes difficult or the vehicle feels unstable, stop somewhere safe and arrange help.',
    safety_level: 'Stop if steering or stability is affected', tag: 'Mechanic inspection',
    checklist: ['Check tire pressures when cold', 'Note when the pull or noise happens', 'Request an alignment and suspension check'],
  },
  transmission: {
    label: 'Transmission concern',
    questions: ['Does it happen when shifting, accelerating, or selecting reverse?', 'Is there a warning light, burning smell, or fluid leak?'],
    cause: 'A clutch, fluid, or transmission control issue is possible and requires diagnosis.',
    safety: 'If the car loses drive or shifts unpredictably, avoid driving and arrange an inspection.',
    safety_level: 'Avoid driving if it loses drive or shifts unpredictably', tag: 'Mechanic inspection',
    checklist: ['Note the gear and conditions', 'Look for warning lights or a leak from a safe distance', 'Arrange a transmission inspection'],
  },
  general: {
    label: 'Vehicle symptom',
    questions: ['When does it happen: while parked, starting, driving, or braking?', 'Is a warning light on, or has anything changed since it began?'],
    cause: 'The symptom needs a little more detail before a likely cause can be narrowed down.',
    safety: 'If braking, steering, smoke, fuel smell, or engine temperature seems unsafe, stop and arrange professional help.',
    safety_level: 'Use caution; stop if a safety system or vehicle control is affected', tag: 'Mechanic inspection if the symptom persists',
    checklist: ['Note when the symptom happens', 'Check the dashboard for warning lights', 'Arrange an inspection if it continues'],
  },
}

let backendOnline = false
let connected = false
let muted = false
let sessionId = ''
let recognition = null
let micStream = null
let recognitionPausedForSpeech = false
let recognitionResumeTimer = 0
let speechDebounceTimer = 0
let pendingSpeechText = ''
let socket = null
let pendingReply = null
let localState = freshState()
let reviewText = ''
let lastFinalText = ''
let lastFinalAt = 0
let sending = false

function freshState() {
  return { car_model: null, issue_category: null, primary_issue_text: null, stage: 'ask_vehicle_and_issue', followup_index: 0, answers: [], asked_questions: [], last_reply: '', custom_solution: null }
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
  try { backendOnline = (await request('/health', { timeout: 3500 })).status === 'ok' }
  catch { backendOnline = false }
  return backendOnline
}

function setStatus(label, orb = '') {
  for (const node of [ui.status, ui.stage, ui.transcriptStatus]) node.textContent = label
  ui.orb.classList.toggle('listening', orb === 'listening')
  ui.orb.classList.toggle('speaking', orb === 'speaking')
}

async function requestMicrophone() {
  if (!navigator.mediaDevices?.getUserMedia || micStream) return
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    })
    if (connected) micStream = stream
    else stream.getTracks().forEach((track) => track.stop())
  } catch {
    $('mic-state').textContent = 'Unavailable'
  }
}

function addMessage(role, text) {
  ui.messages.querySelector('.welcome-card')?.remove()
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

function pauseRecognitionForSpeech() {
  if (!recognition) return
  recognitionPausedForSpeech = true
  window.clearTimeout(recognitionResumeTimer)
  try { recognition.stop() } catch { /* Recognition may already be stopped. */ }
  recognitionResumeTimer = window.setTimeout(resumeRecognition, 14000)
}

function resumeRecognition() {
  window.clearTimeout(recognitionResumeTimer)
  if (!connected || !recognition) return
  recognitionPausedForSpeech = false
  window.setTimeout(() => {
    if (!connected || !recognition || recognitionPausedForSpeech) return
    try { recognition.start() } catch { /* A browser may already be restarting it. */ }
  }, 220)
}

function say(text) {
  if (muted || !('speechSynthesis' in window)) return
  pauseRecognitionForSpeech()
  window.speechSynthesis.cancel()
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = $('speech-locale').value
  utterance.rate = 0.97
  utterance.onstart = () => { setStatus('Speaking', 'speaking'); $('tts-state').textContent = 'Speaking' }
  utterance.onend = () => {
    $('tts-state').textContent = 'Ready'
    if (connected) resumeRecognition()
  }
  utterance.onerror = () => { $('tts-state').textContent = 'Ready'; if (connected) resumeRecognition() }
  window.speechSynthesis.speak(utterance)
}

async function startConversation(withVoice) {
  if (connected) return
  const isNew = !sessionId
  connected = true
  if (isNew) localState = freshState()
  setStatus('Connecting…')
  ui.connect.textContent = 'Disconnect'
  ui.mute.disabled = false
  ui.interrupt.disabled = false
  ui.mode.textContent = 'Starting a friendly chat…'
  if (isNew) addMessage('assistant', GREETING)
  if (!sessionId) sessionId = `local-${crypto.randomUUID()}`
  if (withVoice) {
    void requestMicrophone()
    startRecognition()
  }
  if (withVoice) say(isNew ? GREETING : 'Welcome back. We can continue where we left off.')

  if (await checkBackend()) {
    if (isNew) {
      try { sessionId = (await request('/session/start', { method: 'POST' })).session_id }
      catch { backendOnline = false }
    }
    if (backendOnline && !sessionId.startsWith('local-')) openSocket()
  }
  const liveBackendSession = backendOnline && !sessionId.startsWith('local-')
  ui.mode.textContent = liveBackendSession ? 'Connected' : 'Connected · Local Mode'
  if (window.speechSynthesis?.speaking) setStatus('Speaking', 'speaking')
  else setStatus(liveBackendSession ? 'Connected' : 'Connected · Local Mode')
}

function stopConversation() {
  connected = false
  window.clearTimeout(recognitionResumeTimer)
  recognitionPausedForSpeech = false
  if (recognition) {
    recognition.onend = null
    try { recognition.stop() } catch { /* It may already be stopped. */ }
  }
  recognition = null
  micStream?.getTracks().forEach((track) => track.stop())
  micStream = null
  window.clearTimeout(speechDebounceTimer)
  pendingSpeechText = ''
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

async function newSession() {
  stopConversation()
  sessionId = ''
  localState = freshState()
  lastFinalText = ''
  ui.messages.replaceChildren()
  ui.solutionTab.classList.remove('has-solution')
  await startConversation(true)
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
  recognition.maxAlternatives = 3
  recognition.lang = $('speech-locale').value
  try {
    if (typeof SpeechRecognitionPhrase !== 'undefined' && 'phrases' in recognition) {
      const phrases = ['Honda', 'Hyundai', 'Toyota', 'Maruti', 'Tata', 'Kia', 'BMW', 'Audi', 'Ford',
        'brake', 'engine', 'starter', 'battery', 'coolant', 'steering', 'gear', 'AC', 'overheating', 'suspension']
      recognition.phrases = phrases.map((phrase) => new SpeechRecognitionPhrase(phrase, 5))
    }
  } catch { /* Phrase biasing is experimental and optional. */ }
  recognition.onstart = () => {
    $('mic-state').textContent = 'On'
    if (!window.speechSynthesis?.speaking) setStatus('Listening', 'listening')
  }
  recognition.onspeechstart = () => {
    if ($('barge-in').checked && window.speechSynthesis?.speaking) {
      window.speechSynthesis.cancel()
      $('tts-state').textContent = 'Interrupted'
      resumeRecognition()
    }
  }
  recognition.onresult = (event) => {
    let interim = ''
    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const result = event.results[index]
      const alternatives = Array.from({ length: result.length }, (_, choice) => result[choice])
      const automotiveWords = /\b(brake|brakes|engine|starter|battery|coolant|steering|gear|ac|honda|hyundai|toyota|maruti|tata|kia|bmw|audi|ford)\b/i
      const preferred = alternatives.find((choice) => automotiveWords.test(choice.transcript)) || alternatives[0] || { transcript: '', confidence: 0 }
      const text = preferred.transcript.trim()
      if (!result.isFinal) { interim += text; continue }
      const confidence = Number(preferred.confidence || 1)
      if (confidence < 0.38) {
        window.clearTimeout(speechDebounceTimer)
        pendingSpeechText = ''
        showReview(text)
        continue
      }
      pendingSpeechText = `${pendingSpeechText} ${text}`.trim()
      window.clearTimeout(speechDebounceTimer)
      speechDebounceTimer = window.setTimeout(() => {
        const transcript = pendingSpeechText.trim()
        pendingSpeechText = ''
        const stamp = Date.now()
        const normalized = transcript.toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim()
        if (!normalized || (normalized === lastFinalText && stamp - lastFinalAt < 1500)) return
        lastFinalText = normalized
        lastFinalAt = stamp
        void sendMessage(transcript)
      }, 1200)
    }
    if (interim) ui.mode.textContent = `Hearing: ${interim.slice(0, 90)}`
    else if (connected && !window.speechSynthesis?.speaking) ui.mode.textContent = backendOnline ? 'Listening…' : 'Listening · Local Mode'
  }
  recognition.onerror = (event) => {
    $('mic-state').textContent = event.error === 'not-allowed' ? 'Unavailable' : 'Ready'
    ui.mode.textContent = event.error === 'not-allowed' ? 'Text chat is ready' : 'Listening · Local Mode'
    if (event.error === 'no-speech' && connected && !recognitionPausedForSpeech) {
      window.setTimeout(() => { try { recognition?.start() } catch { /* onend also retries safely. */ } }, 300)
    }
  }
  recognition.onend = () => {
    $('mic-state').textContent = 'Ready'
    if (connected && !recognitionPausedForSpeech && !window.speechSynthesis?.speaking) {
      window.setTimeout(() => { try { recognition?.start() } catch { /* Browser may still be winding down. */ } }, 250)
    }
  }
  try { recognition.start() } catch { ui.mode.textContent = 'Text chat is ready' }
}

function showReview(text) {
  reviewText = text
  $('heard-text').textContent = `I heard: “${text}”`
  $('review-chip').hidden = false
}

function detectIssue(text) {
  const value = text.toLowerCase().replace(/[’']/g, ' ').replace(/[^a-z0-9/ ]/g, ' ').replace(/\s+/g, ' ')
  if (/\b(brake|brakes|break|breaks|breaking|braking|pedal)\b/.test(value)) return 'brakes'
  if (/\b(battery|batry|battry|alternator|dim lights)\b/.test(value)) return 'battery'
  if (/won t start|wont start|not starting|no start|\b(start|starter|crank|cranking|ignition)\b/.test(value)) return 'no_start'
  if (/overheat|hot|temperature|coolant|cool ant|coolent|radiator|steam/.test(value)) return 'overheating'
  if (/air conditioning|aircon|air con|not cooling|warm air|a\/c|\bac\b/.test(value)) return 'ac'
  if (/tyre|tire|staring|steering|alignment|pulling|suspension/.test(value)) return 'steering_suspension'
  if (/gear|clutch|transmission|slipping/.test(value)) return 'transmission'
  if (/noise|sound|squeal|grind|click|rattle|vibration|shaking|misfire|obd/.test(value)) return 'noise_vibration'
  return ''
}

function detectModel(text) {
  const match = text.match(/\b(honda|hyundai|toyota|ford|kia|mazda|nissan|volkswagen|vw|bmw|audi|chevrolet|tata|maruti|suzuki|mahindra|skoda)\s+([a-z0-9-]+)/i)
  if (match) return `${match[1][0].toUpperCase()}${match[1].slice(1)} ${match[2][0].toUpperCase()}${match[2].slice(1)}`
  const brand = text.match(/\b(honda|hyundai|toyota|ford|kia|mazda|nissan|volkswagen|vw|bmw|audi|chevrolet|tata|maruti|suzuki|mahindra|skoda)\b/i)
  return brand ? brand[1][0].toUpperCase() + brand[1].slice(1) : ''
}

function localFollowup(index) {
  const issue = LOCAL_ISSUES[localState.issue_category] || LOCAL_ISSUES.general
  localState.followup_index = index + 1
  localState.stage = index === 0 ? 'followup_1' : 'followup_2'
  const question = issue.questions[index]
  if (!localState.asked_questions.includes(question)) localState.asked_questions.push(question)
  return { message: question, stage: localState.stage }
}

function localDiagnosis() {
  const issue = LOCAL_ISSUES[localState.issue_category] || LOCAL_ISSUES.general
  let cause = issue.cause
  const answers = localState.answers.join(' ').toLowerCase()
  if (localState.issue_category === 'brakes' && /sink|floor|warning|light/.test(answers)) {
    cause = 'A brake hydraulic fault or low fluid is possible, especially with the pedal sinking or a warning light. An in-person brake inspection is needed.'
  }
  const model = localState.car_model || 'your vehicle'
  const custom_solution = {
    title: `${model} · ${issue.label}`, car_model: localState.car_model || 'Not provided',
    issue: localState.primary_issue_text || issue.label, likely_cause: cause,
    safety_level: issue.safety_level, diy_or_mechanic: issue.tag, checklist: issue.checklist,
  }
  localState.custom_solution = custom_solution
  localState.stage = 'diagnosis_complete'
  return {
    message: `For ${model}, ${cause} Safety: ${issue.safety} Next steps: ${issue.checklist.join('; ')}. Would you like open service slots or help with another issue?`,
    stage: localState.stage, custom_solution,
  }
}

function localReply(text) {
  const normalized = text.toLowerCase().replace(/[’']/g, ' ').replace(/[^a-z0-9/ ]/g, ' ').replace(/\s+/g, ' ').trim()
  if (/\b(slot|slots|appointment|book|schedule|tomorrow|delivery|eta)\b/.test(normalized)) {
    const operations = { schedule: [{ day: 'tomorrow', slots: ['09:00 AM', '12:00 PM', '03:30 PM'] }], deliveries: [{ order_id: 'ORD-1001', part: 'Front brake pads', status: 'out for delivery', eta: 'today, about 45 minutes' }] }
    const message = 'Tomorrow has sample service openings at 9:00 AM, noon, and 3:30 PM. I can still help with your current vehicle issue.'
    const alternate = 'Those are the current sample openings. Would another day be more useful?'
    return { message: localState.last_reply === message ? alternate : message, stage: localState.stage, operations }
  }
  if (/\b(start over|new car|reset|different car)\b/.test(normalized)) {
    localState = freshState()
    return { message: GREETING, stage: localState.stage }
  }
  const category = detectIssue(text)
  const model = detectModel(text)
  if (model) localState.car_model = model
  let result
  if (localState.stage === 'ask_vehicle_and_issue') {
    if (category) {
      localState.issue_category = category
      localState.primary_issue_text = text
      result = localState.car_model ? localFollowup(0) : { message: 'What make and model is the car? You can share it later too.', stage: (localState.stage = 'ask_vehicle') }
    } else if (localState.car_model) {
      result = { message: `Got it. You’re checking a ${localState.car_model}. What problem or symptom are you noticing today?`, stage: (localState.stage = 'ask_issue') }
    } else {
      localState.issue_category = 'general'
      localState.primary_issue_text = text
      result = { message: 'What make and model is the car? You can still describe the symptom while we continue.', stage: (localState.stage = 'ask_vehicle') }
    }
  } else if (localState.stage === 'ask_issue') {
    localState.primary_issue_text = text
    localState.issue_category = category || 'general'
    result = localFollowup(0)
  } else if (localState.stage === 'ask_vehicle') {
    localState.issue_category ||= category || 'general'
    localState.primary_issue_text ||= text
    result = localFollowup(0)
  } else if (localState.stage === 'followup_1') {
    localState.answers.push(text)
    result = localFollowup(1)
  } else if (localState.stage === 'followup_2') {
    localState.answers.push(text)
    result = localDiagnosis()
  } else if (/cost|price|estimate/.test(normalized)) {
    result = { message: 'Costs depend on the inspection findings and parts. Ask the service shop for a written estimate before approving work.', stage: localState.stage }
  } else if (category) {
    localState.issue_category = category
    localState.primary_issue_text = text
    localState.answers = []
    localState.asked_questions = []
    localState.followup_index = 0
    localState.custom_solution = null
    result = localFollowup(0)
  } else {
    result = { message: 'I’m here to help. Would you like more detail on the checks, open service slots, or help with another symptom?', stage: localState.stage }
  }
  if (result.message.trim().toLowerCase() === localState.last_reply.trim().toLowerCase()) {
    if (result.operations) result.message = 'Those are the current sample openings. Would you like help choosing one?'
    else if (localState.stage === 'followup_1') result = localFollowup(1)
    else if (localState.stage === 'followup_2') result = localDiagnosis()
    else result.message = 'I’m ready to keep helping. Would you like more detail, service slots, or a fresh symptom check?'
  }
  localState.last_reply = result.message
  return result
}

function syncLocalState(state) {
  if (!state) return
  for (const key of ['car_model', 'issue_category', 'primary_issue_text', 'stage', 'followup_index', 'answers', 'asked_questions', 'last_reply', 'custom_solution']) {
    if (state[key] !== undefined) localState[key] = state[key]
  }
}

async function sendMessage(rawText) {
  const text = rawText.trim().slice(0, 500)
  if (!text || sending) return
  sending = true
  try {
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
      } else if (backendOnline && !sessionId.startsWith('local-')) {
        response = await request('/chat', { method: 'POST', body: JSON.stringify({ session_id: sessionId, text }) })
      } else response = localBackup
      if (response.session_id) sessionId = response.session_id
      syncLocalState(response.state)
      addMessage('assistant', response.message)
      const solution = response.custom_solution || response.solution
      if (solution && solution.checklist?.length) renderSolution(solution)
      if (response.operations) renderOperations(response.operations)
      setStatus(['followup_1', 'followup_2', 'ask_issue', 'ask_vehicle'].includes(response.stage) ? 'Listening' : 'Connected')
      say(response.message)
    } catch {
      backendOnline = false
      addMessage('assistant', localBackup.message)
      if (localBackup.custom_solution) renderSolution(localBackup.custom_solution)
      if (localBackup.operations) renderOperations(localBackup.operations)
      ui.mode.textContent = 'Connected · Local Mode'
      setStatus(['followup_1', 'followup_2', 'ask_issue', 'ask_vehicle'].includes(localBackup.stage) ? 'Listening · Local Mode' : 'Connected · Local Mode')
      say(localBackup.message)
    } finally {
      $('llm-state').textContent = 'Ready'
    }
  } finally { sending = false }
}

function renderSolution(solution) {
  const rows = [
    ['Vehicle', solution.car_model || 'Your vehicle'], ['Likely cause', solution.likely_cause || 'Needs more inspection'],
    ['Safety', solution.safety_level || solution.safety || 'Use caution and get an inspection if symptoms continue'],
    ['DIY / Mechanic', solution.diy_or_mechanic || solution.tag || 'Mechanic inspection'],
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
  const title = document.createElement('h3')
  title.textContent = solution.title || solution.issue || 'Custom Solution'
  const list = document.createElement('ul')
  for (const step of solution.checklist || []) {
    const item = document.createElement('li')
    item.textContent = step
    list.append(item)
  }
  ui.solution.replaceChildren(title, grid, list)
  ui.solutionTab.classList.add('has-solution')
  ui.solutionTab.setAttribute('aria-label', 'Open Custom Solution; checklist ready')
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
ui.newSession.addEventListener('click', () => void newSession())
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
  resumeRecognition()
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
  $('settings-feedback').textContent = await checkBackend() ? 'Connection looks good.' : 'Not ready yet. Check the address and try again.'
})
$('save-api').addEventListener('click', async () => {
  const value = normalizeApiBase($('api-url').value)
  if (!value) { $('settings-feedback').textContent = 'Please enter a full web address, then try again.'; return }
  localStorage.setItem(API_KEY, value)
  backendOnline = await checkBackend()
  $('settings-feedback').textContent = 'Saved on this device.'
  if (connected && backendOnline && !sessionId.startsWith('local-')) openSocket()
})
document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closePanel() })

const savedTheme = localStorage.getItem('torque-theme') || 'obsidian'
$('theme-select').value = savedTheme
chooseTheme(savedTheme)
$('speech-locale').value = localStorage.getItem('torque-speech-locale') || 'en-US'
$('api-url').value = apiBase()
void checkBackend()
