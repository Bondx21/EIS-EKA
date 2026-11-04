const paths: Record<string, string> = {
  ask: 'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2Z M7 9h10 M7 13h6',
  library: 'M4 4h4v16H4Z M10 4h4v16h-4Z M16 5l3-1 4 15-3 1Z',
  department: 'M3 21V9l9-5 9 5v12 M8 21v-7h8v7 M8 10h.01 M16 10h.01 M12 8h.01',
  history: 'M3 11a9 9 0 1 1 2 7 M3 4v7h7 M12 7v5l3 2',
  access: 'M12 3l8 3v6c0 5-4 8-8 10-4-2-8-5-8-10V6Z M9 12l2 2 4-4',
  analytics: 'M4 20h17 M7 16V9 M12 16V4 M17 16v-5',
  settings: 'M9 4l1-2h4l1 2 2 1 2-.1 2 3-1 2v3l1 2-2 3-2-.1-2 1-1 2h-4l-1-2-2-1-2 .1-2-3 1-2v-3l-1-2 2-3 2 .1Z M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z',
  menu: 'M4 6h16 M4 12h16 M4 18h16',
  'chevron-left': 'M15 5l-7 7 7 7',
  'chevron-right': 'M9 5l7 7-7 7',
  'chevron-down': 'M5 9l7 7 7-7',
  'chevron-up': 'M5 15l7-7 7 7',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z M12 2v2 M12 20v2 M2 12h2 M20 12h2 M5 5l1.5 1.5 M17.5 17.5L19 19 M19 5l-1.5 1.5 M6.5 17.5L5 19',
  moon: 'M20.8 13A9 9 0 0 1 11 3.2 9 9 0 1 0 20.8 13Z',
  monitor: 'M3 4h18v13H3Z M8 21h8 M12 17v4',
  plus: 'M12 5v14 M5 12h14',
  send: 'M3 11l18-8-8 18-3-8-7-2Z M10 13L21 3',
  copy: 'M9 9h11v12H9Z M15 5V3H3v12h2',
  check: 'M5 12l4 4L19 6',
  close: 'M6 6l12 12 M18 6L6 18',
  search: 'M10.5 3a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15Z M16 16l5 5',
  refresh: 'M20 7a9 9 0 0 0-15-2L2 8 M2 3v5h5 M4 17a9 9 0 0 0 15 2l3-3 M22 21v-5h-5',
  file: 'M5 3h9l5 5v13H5Z M14 3v6h5 M8 13h8 M8 17h5',
  book: 'M12 5C8 2 4 3 2 4v15c3-1 7-1 10 2 3-3 7-3 10-2V4c-2-1-6-2-10 1Z M12 5v16',
  'arrow-up-right': 'M7 17L17 7 M7 7h10v10',
  alert: 'M12 3l10 18H2Z M12 9v5 M12 17h.01',
  'check-circle': 'M22 11a10 10 0 1 1-5-8 M8 11l4 4L22 5',
  info: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Z M12 11v6 M12 7h.01',
  clock: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Z M12 6v6l4 2',
  trash: 'M3 6h18 M9 6V3h6v3 M5 6l1 15h12l1-15 M10 10v7 M14 10v7',
  'thumbs-up': 'M7 10v11H3V10Z M7 10l6-8h1v6h5a2 2 0 0 1 2 2l-2 9a2 2 0 0 1-2 2H7',
  'thumbs-down': 'M7 14V3H3v11Z M7 14l6 8h1v-6h5a2 2 0 0 0 2-2l-2-9a2 2 0 0 0-2-2H7',
  shield: 'M12 3l8 3v6c0 5-4 8-8 10-4-2-8-5-8-10V6Z',
  layers: 'M12 3L2 8l10 5 10-5Z M2 12l10 5 10-5 M2 16l10 5 10-5',
  server: 'M3 3h18v7H3Z M3 14h18v7H3Z M7 6.5h.01 M7 17.5h.01 M11 6.5h7 M11 17.5h7',
  sparkles: 'M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z M20 2v4 M18 4h4',
  download: 'M12 3v12 M7 10l5 5 5-5 M3 16v5h18v-5',
  chart: 'M4 20h17 M7 16V9 M12 16V4 M17 16v-5',
  'arrow-right': 'M4 12h16 M14 6l6 6-6 6',
  globe: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Z M2 12h20 M12 2c5 5 5 15 0 20-5-5-5-15 0-20Z',
  database: 'M21 6c0 2-4 4-9 4S3 8 3 6s4-4 9-4 9 2 9 4Z M3 6v6c0 2 4 4 9 4s9-2 9-4V6 M3 12v6c0 2 4 4 9 4s9-2 9-4v-6',
}

export function Icon({ name, size = 20, className }: { name: string; size?: number; className?: string }) {
  return <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={paths[name] ?? paths.file} /></svg>
}

/** EKA's original linked-rail mark: an E joins the angular knowledge/assembly motif. */
export function Logo({ size = 38, className }: { size?: number; className?: string }) {
  return <svg className={className} width={size} height={size} viewBox="0 0 40 40" fill="none" aria-hidden="true" focusable="false">
    <path d="M10 1h20a9 9 0 0 1 9 9v20a9 9 0 0 1-9 9H10a9 9 0 0 1-9-9V10a9 9 0 0 1 9-9Z" fill="var(--logo-bg, #d1d1d6)" />
    <path d="M9 12h10M9 20h8M9 28h10M9 12v16" stroke="var(--logo-line, #242426)" strokeWidth="2.6" strokeLinecap="square" />
    <path d="M23 12v16M31 12l-8 8 8 8M23 20h8" stroke="var(--logo-line, #242426)" strokeWidth="2.6" strokeLinecap="square" strokeLinejoin="miter" />
    <path d="M19 12h4M17 20h6M19 28h4" stroke="var(--logo-details, #52525b)" strokeWidth="1.2" />
    <circle cx="31" cy="20" r="2.2" fill="var(--logo-line, #242426)" />
  </svg>
}
