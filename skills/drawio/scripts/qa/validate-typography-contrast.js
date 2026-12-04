#!/usr/bin/env node
/** Check exported SVG font availability and WCAG text/background contrast. */
import { readFileSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { resolve } from 'node:path'

const args = process.argv.slice(2)
const input = args.find(arg => !arg.startsWith('--'))
const strict = args.includes('--strict')
const minContrast = Number(valueAfter('--min-contrast') || 4.5)
const jsonOutput = args.includes('--json')

if (!input || args.includes('--help') || args.includes('-h')) {
  console.log('Usage: node validate-typography-contrast.js figure.svg [--min-contrast 4.5] [--strict] [--json]')
  process.exit(input ? 0 : 1)
}

function valueAfter(flag) {
  const index = args.indexOf(flag)
  return index >= 0 ? args[index + 1] : null
}

const svg = readFileSync(resolve(input), 'utf8')
const rects = [...svg.matchAll(/<rect\b([^>]*)>/gi)].map(match => {
  const attrs = attributes(match[1])
  return {
    x: number(attrs.x, 0), y: number(attrs.y, 0), width: number(attrs.width, Infinity), height: number(attrs.height, Infinity),
    fill: color(attrs.fill)
  }
}).filter(rect => rect.fill)
const rootBackground = rects.find(rect => rect.width === Infinity || rect.height === Infinity)?.fill || { r: 255, g: 255, b: 255 }
const texts = [...svg.matchAll(/<text\b([^>]*)>([\s\S]*?)<\/text>/gi)].map((match, index) => {
  const attrs = attributes(match[1])
  const content = match[2].replace(/<[^>]+>/g, '').replace(/&amp;/g, '&').trim()
  const fill = color(attrs.fill || styleValue(attrs.style, 'fill'))
  const point = { x: number(attrs.x, 0), y: number(attrs.y, 0) }
  const containing = rects.filter(rect => point.x >= rect.x && point.x <= rect.x + rect.width && point.y >= rect.y && point.y <= rect.y + rect.height)
    .sort((a, b) => (a.width * a.height) - (b.width * b.height))[0]
  return {
    index: index + 1,
    content,
    fontFamily: firstFamily(attrs['font-family'] || styleValue(attrs.style, 'font-family')),
    fontSize: number(attrs['font-size'] || styleValue(attrs.style, 'font-size'), 0),
    fill,
    background: containing?.fill || rootBackground,
    x: point.x,
    y: point.y
  }
}).filter(text => text.content && text.fill)

const usedFonts = [...new Set(texts.map(text => text.fontFamily).filter(Boolean))]
const installed = installedFontFamilies()
const fontFindings = usedFonts.map(font => ({
  font,
  installed: installed == null ? null : installed.has(font.toLowerCase())
}))
const contrastFindings = texts.map(text => ({
  index: text.index,
  text: text.content.slice(0, 80),
  font: text.fontFamily,
  fontSize: text.fontSize,
  contrast: Number(contrast(text.fill, text.background).toFixed(2)),
  pass: contrast(text.fill, text.background) >= minContrast
}))

const missingFonts = fontFindings.filter(item => item.installed === false)
const contrastFailures = contrastFindings.filter(item => !item.pass)
const result = {
  file: resolve(input),
  minContrast,
  textSamples: texts.length,
  fonts: fontFindings,
  contrastFailures,
  passed: missingFonts.length === 0 && contrastFailures.length === 0
}

if (jsonOutput) console.log(JSON.stringify(result, null, 2))
else {
  console.log(`Typography/contrast QA: ${result.passed ? 'PASSED' : 'FAILED'}`)
  console.log(`Text samples: ${texts.length}; minimum contrast: ${minContrast}:1`)
  if (fontFindings.length) fontFindings.forEach(item => console.log(`Font: ${item.font} (${item.installed === null ? 'not checked' : item.installed ? 'installed' : 'MISSING'})`))
  contrastFailures.slice(0, 20).forEach(item => console.log(`Contrast: ${item.contrast}:1 for "${item.text}" (${item.font || 'unknown font'})`))
  if (contrastFailures.length > 20) console.log(`... ${contrastFailures.length - 20} more contrast failure(s); use --json for the full report`)
}

if (!result.passed && strict) process.exit(1)

function attributes(raw) {
  const result = {}
  for (const match of raw.matchAll(/([:\w-]+)\s*=\s*["']([^"']*)["']/g)) result[match[1]] = match[2]
  return result
}

function styleValue(style, key) {
  const match = new RegExp(`${key}\\s*:\\s*([^;]+)`, 'i').exec(style || '')
  return match ? match[1].trim() : null
}

function firstFamily(value) {
  if (!value) return null
  return value.split(',')[0].trim().replace(/^['"]|['"]$/g, '')
}

function number(value, fallback) {
  const parsed = Number.parseFloat(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function color(value) {
  if (!value || value === 'none' || value === 'transparent' || value === 'currentColor') return null
  const hex = value.trim().replace(/^#/, '')
  if (/^[0-9a-f]{3}$/i.test(hex)) return { r: parseInt(hex[0] + hex[0], 16), g: parseInt(hex[1] + hex[1], 16), b: parseInt(hex[2] + hex[2], 16) }
  if (/^[0-9a-f]{6}$/i.test(hex)) return { r: parseInt(hex.slice(0, 2), 16), g: parseInt(hex.slice(2, 4), 16), b: parseInt(hex.slice(4, 6), 16) }
  const rgb = /^rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)$/i.exec(value)
  return rgb ? { r: Number(rgb[1]), g: Number(rgb[2]), b: Number(rgb[3]) } : null
}

function contrast(foreground, background) {
  const luminance = rgb => {
    const channels = [rgb.r, rgb.g, rgb.b].map(value => value / 255).map(value => value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
  }
  const a = luminance(foreground)
  const b = luminance(background || { r: 255, g: 255, b: 255 })
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
}

function installedFontFamilies() {
  const command = spawnSync('fc-list', [':', 'family'], { encoding: 'utf8' })
  if (command.status !== 0 || !command.stdout) return null
  return new Set(command.stdout.split(/\r?\n/).flatMap(line => line.split(',')).map(name => name.trim().toLowerCase()).filter(Boolean))
}
