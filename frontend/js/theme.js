const palettes = [
  { name: 'Obsidian', bg: '#141214', accent: '#5B1A24', gold: '#D8B26E', surface: '#1E1A1D', raised: '#2A2428', line: '#41383D' },
  { name: 'Slate', bg: '#172027', accent: '#A83245', gold: '#51C3B2', surface: '#202C34', raised: '#2C3942', line: '#46545E' },
  { name: 'Midnight', bg: '#151727', accent: '#A65B35', gold: '#8AD6B8', surface: '#1F2233', raised: '#2B2E40', line: '#45485B' },
]

function applyPalette(index) {
  const palette = palettes[index] || palettes[0]
  const root = document.documentElement
  root.style.setProperty('--bg', palette.bg)
  root.style.setProperty('--accent', palette.accent)
  root.style.setProperty('--primary-hover', palette.accent)
  root.style.setProperty('--gold', palette.gold)
  root.style.setProperty('--surface', palette.surface)
  root.style.setProperty('--surface-raised', palette.raised)
  root.style.setProperty('--line', palette.line)
  root.style.background = palette.bg
  document.body.style.background = palette.bg
  localStorage.setItem('torque-theme', String(index))
}

applyPalette(Number(localStorage.getItem('torque-theme') || 0))
const observer = new MutationObserver(() => {
  syncBadges()
  const header = document.querySelector('.header-actions')
  if (header && !header.querySelector('[data-console-nav]')) {
    const solutionButton = document.createElement('button')
    solutionButton.className = 'settings-toggle'
    solutionButton.textContent = 'Open Custom Solution'
    solutionButton.dataset.consoleNav = 'true'
    solutionButton.addEventListener('click', () => { location.hash = 'custom-solution' })
    const opsButton = document.createElement('button')
    opsButton.className = 'settings-toggle'
    opsButton.textContent = 'Schedule/ETA'
    opsButton.dataset.consoleNav = 'true'
    opsButton.addEventListener('click', () => {
      const drawer = document.querySelector('.drawer')
      if (!drawer) return
      drawer.classList.add('open')
      const heading = drawer.querySelector('.drawer-heading')
      if (heading?.getAttribute('aria-expanded') !== 'true') heading?.click()
    })
    header.prepend(solutionButton, opsButton)
  }
  const solutionPanel = document.querySelector('.solution-workspace')
  if (solutionPanel) solutionPanel.id = 'custom-solution'
  const drawer = document.querySelector('.drawer')
  if (drawer && !drawer.querySelector('[data-close-drawer]')) {
    const close = document.createElement('button')
    close.className = 'settings-toggle'
    close.textContent = 'Close'
    close.dataset.closeDrawer = 'true'
    close.addEventListener('click', () => {
      const heading = drawer.querySelector('.drawer-heading')
      if (heading?.getAttribute('aria-expanded') === 'true') heading.click()
      drawer.classList.remove('open')
    })
    drawer.prepend(close)
  }
  const panel = document.querySelector('.settings-container .settings-panel')
  if (!panel || panel.querySelector('[data-theme-picker]')) return
  const section = document.createElement('section')
  section.className = 'settings-panel card'
  section.dataset.themePicker = 'true'
  section.setAttribute('aria-label', 'Color theme')
  section.innerHTML = '<div class="settings-heading"><div><span class="eyebrow">Appearance</span><h2>Color preset</h2></div></div><div class="settings-actions" role="group" aria-label="Color presets"></div>'
  const buttons = section.querySelector('[role="group"]')
  palettes.forEach((palette, index) => {
    const button = document.createElement('button')
    button.className = 'secondary'
    button.textContent = palette.name
    button.addEventListener('click', () => applyPalette(index))
    buttons.append(button)
  })
  panel.parentElement.append(section)
})
observer.observe(document.body, { childList: true, characterData: true, attributes: true, subtree: true, attributeFilter: ['class', 'data-stage'] })
setInterval(syncBadges, 350)

function syncBadges() {
  const top = document.querySelector('.connection-pill')
  const stage = document.querySelector('.stage-status')
  const live = document.querySelector('.live-badge')
  const card = document.querySelector('.stage-card')
  if (!top || !stage || !live || !card) return
  const phase = card.dataset.stage || 'offline'
  const error = Boolean(document.querySelector('.stage-error[role="alert"]'))
  let label = 'Ready'
  if (error) label = 'Error'
  else if (phase === 'offline' && window.torqueBackendOnline === false) label = 'Backend offline'
  else if (phase === 'connecting' || phase === 'reconnecting') label = 'Connecting'
  else if (phase === 'listening') label = 'Listening'
  else if (phase === 'thinking' || phase === 'transcribing' || phase === 'waiting') label = 'Thinking'
  else if (phase === 'speaking') label = 'Speaking'
  else if (phase === 'clarifying') label = 'Confirm speech'
  for (const badge of [top, stage, live]) {
    if (badge.dataset.syncedLabel !== label || !badge.textContent.trim().endsWith(label)) {
      badge.dataset.syncedLabel = label
      badge.setAttribute('aria-label', label)
      const indicator = badge.querySelector('i, span')
      badge.textContent = label
      if (indicator) badge.prepend(indicator)
    }
  }
}
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    document.querySelector('.drawer.open')?.classList.remove('open')
    if (location.hash === '#custom-solution') history.replaceState(null, '', location.pathname + location.search)
  }
})

document.addEventListener('click', event => {
  const target = event.target instanceof Element ? event.target : null
  const prompt = target?.closest('.prompt-list button')
  if (prompt && (window.torqueBackendOnline !== true || document.querySelector('.stage-card')?.dataset.stage === 'offline')) {
    const text = prompt.innerText.trim()
    if (text) void window.torqueChatFallback?.(text)
  }
  const test = target?.closest('.settings-panel[aria-label="Backend settings"] button')
  if (test?.textContent?.includes('Test Connection')) {
    const input = test.closest('.settings-panel')?.querySelector('input[type="url"]')
    if (input) window.setTimeout(() => void window.torqueHealthCheck?.(input.value), 0)
  }
})
document.addEventListener('keydown', event => {
  const input = event.target
  if (event.key !== 'Enter' || !(input instanceof HTMLInputElement) || input.id !== 'query') return
  if (window.torqueBackendOnline === true && document.querySelector('.stage-card')?.dataset.stage !== 'offline') return
  const text = input.value.trim()
  if (!text) return
  event.preventDefault()
  void window.torqueChatFallback?.(text)
})
