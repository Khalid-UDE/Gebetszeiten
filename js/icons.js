// Gemeinsame Symbole als SVG (keine Emoji – iOS zeigt ⏸/▶ sonst als bunte Emoji-Kacheln).
const svg = (size, body, filled = true) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" ${filled ? 'fill="currentColor"' : 'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'} aria-hidden="true" focusable="false">${body}</svg>`;
const PLAY = '<path d="M8 5.5v13l11-6.5z"/>', PAUSE = '<path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z"/>';

export const ICON = {
  play: svg(22, PLAY),
  pause: svg(22, PAUSE),
  playSm: svg(18, PLAY),
  pauseSm: svg(18, PAUSE),
  prev: svg(20, '<path d="M6 5v14M18 6l-9 6 9 6z"/>', false),
  next: svg(20, '<path d="M18 5v14M6 6l9 6-9 6z"/>', false),
  // Dauerschleife: Rahmen mit Pfeil; loop1 mit einer 1 darin (nur dieser Vers)
  loop: svg(22, '<path d="M9 18H7a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4v5a4 4 0 0 1-4 4h-3.5M16.5 14.8L13.3 18l3.2 3.2"/>', false),
  loop1: svg(22, '<path d="M9 18H7a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4h1M16 5h1a4 4 0 0 1 4 4v5a4 4 0 0 1-4 4h-3.5M16.5 14.8L13.3 18l3.2 3.2M10.6 6.2L12.5 4.8v8"/>', false),
  moon: svg(18, '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>', false),
  mark: svg(18, '<path d="M6.5 3.5h11v17l-5.5-4-5.5 4z"/>', false),
  markOn: svg(18, '<path d="M6.5 3.5h11v17l-5.5-4-5.5 4z"/>'),
  check: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'
};
