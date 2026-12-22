import { useEffect, useRef } from 'react'
import type { Stage } from './types'

type Point = readonly [number, number, number]
const spherePoint = (a: number, b: number): Point =>
  [Math.cos(a) * Math.cos(b), Math.sin(b), Math.sin(a) * Math.cos(b)]
const curves: Point[][] = [
  ...Array.from({ length: 17 }, (_, j) => Array.from({ length: 121 }, (_, k) =>
    spherePoint(k / 120 * Math.PI * 2, (j - 8) / 10 * Math.PI / 2))),
  ...Array.from({ length: 32 }, (_, j) => Array.from({ length: 61 }, (_, k) =>
    spherePoint(j / 32 * Math.PI * 2, (k / 60 - .5) * Math.PI))),
]

/** A projected wire sphere and waveform, driven by the selected LiveKit audio track. */
export function VoiceOrb({ track, stage }: { track?: MediaStreamTrack; stage: Stage }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const stageRef = useRef(stage)
  useEffect(() => { stageRef.current = stage }, [stage])
  useEffect(() => {
    const el = canvas.current
    if (!el) return
    const ctx = el.getContext('2d')
    if (!ctx) return
    let audio: AudioContext | undefined
    let analyser: AnalyserNode | undefined
    let input: MediaStreamAudioSourceNode | undefined
    let samples = new Uint8Array(1024)
    samples.fill(128)
    if (track && track.readyState === 'live') {
      try {
        audio = new AudioContext()
        analyser = audio.createAnalyser()
        analyser.fftSize = 1024
        input = audio.createMediaStreamSource(new MediaStream([track]))
        input.connect(analyser)
        void audio.resume().catch(() => {})
      } catch { /* The stage remains available if audio analysis is unsupported. */ }
    }
    let width = 0, height = 0, frame = 0, lastDraw = 0
    const resize = () => {
      const rect = el.getBoundingClientRect()
      width = rect.width; height = rect.height
      const ratio = Math.min(window.devicePixelRatio || 1, 2)
      el.width = Math.round(width * ratio); el.height = Math.round(height * ratio)
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    }
    const observer = new ResizeObserver(resize)
    observer.observe(el); resize()
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const draw = (ms: number) => {
      if (!width || !height || ms - lastDraw < 32) { frame = requestAnimationFrame(draw); return }
      lastDraw = ms
      if (analyser) analyser.getByteTimeDomainData(samples)
      let energy = 0
      for (const sample of samples) energy += ((sample - 128) / 128) ** 2
      const level = Math.min(1, Math.sqrt(energy / samples.length) * 5)
      const x = width / 2, y = height * .45
      const r = Math.min(width * .25, height * .32) * (1 + level * .09)
      const t = reduced ? 0 : ms / 1000
      ctx.clearRect(0, 0, width, height)
      const halo = ctx.createRadialGradient(x, y, r * .2, x, y, r * 2.3)
      halo.addColorStop(0, 'rgba(39, 215, 185, .28)')
      halo.addColorStop(.55, 'rgba(25, 175, 173, .10)')
      halo.addColorStop(1, 'rgba(16, 72, 92, 0)')
      ctx.fillStyle = halo; ctx.fillRect(0, 0, width, height)
      for (let i = 0; i < 4; i++) {
        ctx.beginPath()
        ctx.ellipse(x, y + r * .12, r * (1.26 + i * .28), r * (.36 + i * .13), -.12, 0, Math.PI * 2)
        ctx.strokeStyle = `rgba(95, 220, 208, ${.19 - i * .035})`
        ctx.lineWidth = 1; ctx.stroke()
      }
      const sphere = ctx.createRadialGradient(x - r * .45, y - r * .6, r * .03, x + r * .15, y + r * .1, r * 1.25)
      sphere.addColorStop(0, '#b7ffe0'); sphere.addColorStop(.17, '#50dfb4')
      sphere.addColorStop(.48, '#139c98'); sphere.addColorStop(.78, '#12637c'); sphere.addColorStop(1, '#18364f')
      ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fillStyle = sphere; ctx.fill()
      ctx.save(); ctx.clip()
      const angle = t * .12 + (stageRef.current === 'speaking' ? .25 : 0)
      const cos = Math.cos(angle), sin = Math.sin(angle)
      const line = (points: Point[]) => {
        ctx.beginPath()
        let drawing = false
        for (const [xx, yy, zz] of points) {
          const rx = xx * cos - zz * sin, rz = xx * sin + zz * cos
          const z = rz * .97 + yy * .24
          if (z < 0) { drawing = false; continue }
          const px = x + r * rx, py = y + r * (yy * .97 - rz * .24)
          if (drawing) ctx.lineTo(px, py); else ctx.moveTo(px, py)
          drawing = true
        }
        ctx.strokeStyle = 'rgba(193, 255, 231, .32)'; ctx.lineWidth = .8; ctx.stroke()
      }
      for (const curve of curves) line(curve)
      ctx.restore()
      ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2)
      ctx.strokeStyle = 'rgba(170, 255, 225, .6)'; ctx.lineWidth = 1; ctx.stroke()
      const base = height * .91, span = width * .68
      ctx.beginPath()
      for (let i = 0; i < 160; i++) {
        const value = (samples[Math.floor(i / 160 * samples.length)] - 128) / 128
        const px = x - span / 2 + i / 159 * span
        const py = base + value * 28 * Math.sin(i / 159 * Math.PI)
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py)
      }
      ctx.strokeStyle = 'rgba(111, 242, 197, .8)'; ctx.lineWidth = 1.5; ctx.stroke()
      frame = requestAnimationFrame(draw)
    }
    frame = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(frame); observer.disconnect(); input?.disconnect()
      if (audio) void audio.close().catch(() => {})
    }
  }, [track])
  return <canvas ref={canvas} className="orb-canvas" aria-hidden="true" />
}
