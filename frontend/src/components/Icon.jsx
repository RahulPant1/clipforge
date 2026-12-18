const paths = {
  clips: 'M4 4h16v16H4z M4 9h16 M8 4l3 5m3-5 3 5 M10 12l5 2.5-5 2.5z',
  create: 'M4 20l-1-3L16 4l4 4L7 21z M12 8l4 4 M5 3v5M2.5 5.5h5 M18 15v6m-3-3h6',
  voice: 'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 10v2a7 7 0 0 0 14 0v-2 M12 19v3m-4 0h8',
  social: 'M3 9h5l12-5v15L8 14H3z M8 9v5 M5 14l2 6h4l-2-5',
  home: 'M3 10l9-7 9 7v11h-7v-7h-4v7H3z',
  activity: 'M2 12h5l3-9 4 18 3-9h5',
  settings: 'M3 7h4m4 0h10M3 17h10m4 0h4 M7 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M13 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  scissors: 'M8 8l13 12 M8 16L21 4 M3 6a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M3 18a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
}

export default function Icon({ name, size = 18 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="nav-icon">
    <path d={paths[name]} />
  </svg>
}
