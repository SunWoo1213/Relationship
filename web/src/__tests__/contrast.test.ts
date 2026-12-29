import { readFileSync } from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'

type Rgb = readonly [number, number, number]

interface Pair {
  use: string
  fg: string
  bg: string
  min: 4.5 | 3
  failsToday?: true
}

const TEXT = 4.5
const NON_TEXT = 3

const PAIRS: readonly Pair[] = [
  { use: 'body text', fg: 'foreground', bg: 'background', min: TEXT },
  { use: 'text on card surfaces (chat input, notice panel)', fg: 'foreground', bg: 'card', min: TEXT },
  { use: 'Card text', fg: 'card-foreground', bg: 'card', min: TEXT },
  { use: 'raw utterance box, MCP token code', fg: 'foreground', bg: 'muted', min: TEXT },
  { use: 'push banner, highlighted briefing card', fg: 'foreground', bg: 'accent', min: TEXT },
  { use: 'muted text on page', fg: 'muted-foreground', bg: 'background', min: TEXT },
  { use: 'muted text in cards, chat placeholder', fg: 'muted-foreground', bg: 'card', min: TEXT },
  { use: 'push banner close, hovered person card', fg: 'muted-foreground', bg: 'accent', min: TEXT, failsToday: true },
  { use: 'sidebar person meta, logout', fg: 'muted-foreground', bg: 'sidebar', min: TEXT },
  { use: 'sidebar person meta on hovered row', fg: 'muted-foreground', bg: 'sidebar-accent', min: TEXT, failsToday: true },
  { use: 'text links', fg: 'primary', bg: 'background', min: TEXT },
  { use: 'primary button, my chat bubble', fg: 'primary-foreground', bg: 'primary', min: TEXT },
  { use: 'secondary badge', fg: 'secondary-foreground', bg: 'secondary', min: TEXT },
  { use: 'sidebar text', fg: 'sidebar-foreground', bg: 'sidebar', min: TEXT },
  { use: 'current or hovered sidebar link', fg: 'sidebar-foreground', bg: 'sidebar-accent', min: TEXT },
  { use: 'error line on page', fg: 'destructive', bg: 'background', min: TEXT },
  { use: 'error line in notice panel', fg: 'destructive', bg: 'card', min: TEXT },
  { use: 'logout error in sidebar', fg: 'destructive', bg: 'sidebar', min: TEXT },
  { use: 'repeated-pattern icon and rule', fg: 'warning', bg: 'card', min: NON_TEXT, failsToday: true },
  { use: 'auth and chat input boundary today', fg: 'border', bg: 'background', min: NON_TEXT, failsToday: true },
  { use: 'input boundary on page', fg: 'input', bg: 'background', min: NON_TEXT, failsToday: true },
  { use: 'input boundary on card', fg: 'input', bg: 'card', min: NON_TEXT, failsToday: true },
  { use: 'input boundary on white field', fg: 'input', bg: '#ffffff', min: NON_TEXT, failsToday: true },
  { use: 'solid focus outline on page', fg: 'ring', bg: 'background', min: NON_TEXT, failsToday: true },
  { use: 'solid focus outline on card', fg: 'ring', bg: 'card', min: NON_TEXT, failsToday: true },
]

function readRootTokens(css: string): Map<string, string> {
  const block = /^:root\s*\{([^}]*)\}/m.exec(css.replace(/\/\*[\s\S]*?\*\//g, ''))
  if (!block) throw new Error('tokens.css has no top-level :root block')
  const tokens = new Map<string, string>()
  for (const [, name, value] of block[1].matchAll(/--([\w-]+)\s*:\s*([^;]+);/g)) tokens.set(name, value.trim())
  return tokens
}

const TOKENS = readRootTokens(readFileSync(path.resolve(import.meta.dirname, '../styles/tokens.css'), 'utf8'))

function resolve(ref: string): string {
  if (ref.startsWith('#')) return ref
  const value = TOKENS.get(ref)
  if (value === undefined) throw new Error(`--${ref} is not defined in the light :root of tokens.css`)
  return value
}

function encodeSrgb(linear: number): number {
  const c = linear <= 0.0031308 ? 12.92 * linear : 1.055 * linear ** (1 / 2.4) - 0.055
  return Math.min(1, Math.max(0, c))
}

function oklchToSrgb(l: number, c: number, hueDeg: number): Rgb {
  const h = (hueDeg * Math.PI) / 180
  const a = c * Math.cos(h)
  const b = c * Math.sin(h)
  const lc = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const mc = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const sc = (l - 0.0894841775 * a - 1.291485548 * b) ** 3
  return [
    encodeSrgb(4.0767416621 * lc - 3.3077115913 * mc + 0.2309699292 * sc),
    encodeSrgb(-1.2684380046 * lc + 2.6097574011 * mc - 0.3413193965 * sc),
    encodeSrgb(-0.0041960863 * lc - 0.7034186147 * mc + 1.707614701 * sc),
  ]
}

function parseColor(value: string): Rgb {
  const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(value)
  if (hex) {
    const full = hex[1].length === 3 ? [...hex[1]].map((d) => d + d).join('') : hex[1]
    return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16) / 255) as unknown as Rgb
  }
  const oklch = /^oklch\(\s*([\d.]+)(%?)\s+([\d.]+)\s+([\d.]+)\s*\)$/i.exec(value)
  if (oklch) return oklchToSrgb(Number(oklch[1]) / (oklch[2] ? 100 : 1), Number(oklch[3]), Number(oklch[4]))
  throw new Error(`unsupported colour value: ${value}`)
}

function toHex(rgb: Rgb): string {
  return `#${rgb.map((c) => Math.round(c * 255).toString(16).padStart(2, '0')).join('')}`
}

function relativeLuminance(rgb: Rgb): number {
  const [r, g, b] = rgb.map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(fg: string, bg: string): number {
  const [hi, lo] = [relativeLuminance(parseColor(fg)), relativeLuminance(parseColor(bg))].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

function label(ref: string): string {
  return ref.startsWith('#') ? ref : `--${ref}`
}

describe('contrast maths matches published values', () => {
  it('black on white is 21:1 and a colour on itself is 1:1', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 10)
    expect(contrast('oklch(0 0 0)', 'oklch(1 0 0)')).toBeCloseTo(21, 10)
    expect(contrast('#a8323f', '#a8323f')).toBe(1)
  })

  it('#767676 on white is the WebAIM 4.54:1 grey', () => {
    expect(contrast('#767676', '#fff')).toBeCloseTo(4.54, 2)
  })

  it.each([
    ['oklch(62.8% 0.2577 29.23)', '#ff0000'],
    ['oklch(86.644% 0.294827 142.4953)', '#00ff00'],
    ['oklch(45.2% 0.313214 264.052)', '#0000ff'],
    ['oklch(0.145 0 0)', '#0a0a0a'],
    ['oklch(0.556 0 0)', '#737373'],
    ['oklch(0.708 0 0)', '#a1a1a1'],
    ['oklch(0.922 0 0)', '#e5e5e5'],
    ['oklch(0.97 0 0)', '#f5f5f5'],
    ['oklch(0.577 0.245 27.325)', '#e7000b'],
    ['oklch(0.769 0.188 70.08)', '#fe9a00'],
  ])('%s converts to %s', (oklch, hex) => {
    expect(toHex(parseColor(oklch))).toBe(hex)
  })
})

describe('WCAG 2.x contrast of the colour-token pairs the app renders (tokens.css light :root)', () => {
  for (const pair of PAIRS) {
    const ratio = contrast(resolve(pair.fg), resolve(pair.bg))
    const name = `${pair.use}: ${label(pair.fg)} on ${label(pair.bg)} is ${ratio.toFixed(2)}:1, needs ${pair.min}:1`
    const run = pair.failsToday ? it.fails : it
    run(name, () => {
      expect(ratio, name).toBeGreaterThanOrEqual(pair.min)
    })
  }
})
