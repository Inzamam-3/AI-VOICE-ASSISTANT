import type { SVGProps } from 'react'

type Name = 'wave' | 'mic' | 'mute' | 'stop' | 'retry' | 'link' | 'chevron' | 'send' | 'clock' | 'layers' | 'headphones' | 'power' | 'check'
const paths: Record<Name, React.ReactNode> = {
  wave: <><path d="M3 12h2l2-5 3 11 4-15 3 13 2-4h2" /></>,
  mic: <><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4m-4 0h8"/></>,
  mute: <><path d="M9 9V5a3 3 0 0 1 6 0v7M6 11a6 6 0 0 0 10 5m3-5a7 7 0 0 1-.6 3M12 18v4m-4 0h8M3 3l18 18"/></>,
  stop: <rect x="5" y="5" width="14" height="14" rx="3"/>,
  retry: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5"/></>,
  link: <><path d="m10 13 4-4m-6 6-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m2 3 1-1a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0" transform="translate(2 0)"/></>,
  chevron: <path d="m6 9 6 6 6-6"/>,
  send: <><path d="M4 12h15m-6-6 6 6-6 6"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  layers: <><path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5m-18 4 9 5 9-5"/></>,
  headphones: <><path d="M3 13v-2a9 9 0 0 1 18 0v2M3 13h3v7H4a2 2 0 0 1-2-2v-3a2 2 0 0 1 1-2Zm18 0h-3v7h2a2 2 0 0 0 2-2v-3a2 2 0 0 0-1-2Z"/></>,
  power: <><path d="M12 2v10m-5-8a9 9 0 1 0 10 0"/></>,
  check: <path d="m4 12 5 5L20 6"/>,
}
export function Icon({ name, ...props }: SVGProps<SVGSVGElement> & { name: Name }) {
  return <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name]}</svg>
}
