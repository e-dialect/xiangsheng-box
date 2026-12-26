export default function sanitizeInitialGloss(value) {
  if (typeof value !== 'string') return '';
  const cleaned = Array.from(value, (ch) => {
    const code = ch.charCodeAt(0);
    return code <= 31 || code === 127 ? ' ' : ch;
  }).join('').replace(/\s+/gu, ' ').trim();
  return cleaned ? Array.from(cleaned).slice(0, 80).join('') : '';
}
