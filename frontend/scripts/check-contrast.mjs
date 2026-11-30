// Reads the palette from src/styles/tokens.css so the numbers cannot drift from
// what ships, and fails when a text pair drops below WCAG AA (4.5:1).
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const css = readFileSync(path.join(here, '..', 'src', 'styles', 'tokens.css'), 'utf8')

function readBlock(selector) {
  const start = css.indexOf(selector)
  if (start === -1) throw new Error(`token block not found: ${selector}`)
  const open = css.indexOf('{', start)
  const close = css.indexOf('}', open)
  const body = css.slice(open + 1, close)
  const tokens = {}
  for (const match of body.matchAll(/--([a-z-]+):\s*(#[0-9a-fA-F]{6})/g)) {
    tokens[match[1]] = match[2]
  }
  return tokens
}

function channel(value) {
  const c = value / 255
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}

function luminance(hex) {
  const r = channel(parseInt(hex.slice(1, 3), 16))
  const g = channel(parseInt(hex.slice(3, 5), 16))
  const b = channel(parseInt(hex.slice(5, 7), 16))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a, b) {
  const la = luminance(a)
  const lb = luminance(b)
  const [high, low] = la > lb ? [la, lb] : [lb, la]
  return (high + 0.05) / (low + 0.05)
}

const themes = {
  light: readBlock(':root'),
  dark: readBlock("[data-theme='dark']"),
}

// Text: WCAG AA 4.5:1. Non-text marks (rules, fills, icons): 3:1 (1.4.11).
// The brand ochre is a graphic tone: it is never used as a background for body
// text (primary buttons are ink), hence it appears only in the graphic set.
const TEXT_PAIRS = [
  ['ink', 'paper'],
  ['ink-soft', 'paper'],
  ['muted', 'paper'],
  ['ochre-text', 'paper'],
  ['sage-text', 'paper'],
  ['teal', 'paper'],
  ['danger', 'paper'],
  ['ink', 'surface'],
  ['muted', 'surface'],
  ['paper', 'ink'],
]

// Control boundaries are meaningful (1.4.11); hairlines used as decoration are
// deliberately excluded and rely on proximity and spacing instead.
const GRAPHIC_PAIRS = [
  ['ochre', 'paper'],
  ['sage', 'paper'],
  ['field-line', 'paper'],
]

let failures = 0
const rows = []

for (const [themeName, tokens] of Object.entries(themes)) {
  const check = (pairs, minimum, kind) => {
    for (const [fg, bg] of pairs) {
      if (!tokens[fg] || !tokens[bg]) {
        throw new Error(`${themeName}: missing token ${fg} or ${bg}`)
      }
      const ratio = contrast(tokens[fg], tokens[bg])
      const ok = ratio >= minimum
      if (!ok) failures += 1
      rows.push({
        theme: themeName,
        pair: `${fg} on ${bg}`,
        kind,
        colors: `${tokens[fg]} / ${tokens[bg]}`,
        ratio: ratio.toFixed(2),
        result: ok ? 'pass' : 'FAIL',
      })
    }
  }

  check(TEXT_PAIRS, 4.5, 'text')
  check(GRAPHIC_PAIRS, 3.0, 'graphic')
}

console.table(rows)
if (failures > 0) {
  console.error(`\n${failures} pair(s) below the required minimum`)
  process.exit(1)
}
console.log('\nText pairs pass WCAG AA (4.5:1); graphic pairs pass 3:1.')
