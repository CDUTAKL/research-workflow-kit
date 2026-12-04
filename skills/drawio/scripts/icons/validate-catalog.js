#!/usr/bin/env node
/** Validate the user-local draw.io SVG catalog and manifest provenance. */
import { existsSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { resolve } from 'node:path'

const root = resolve(homedir(), '.drawio-icons')
const manifestPath = resolve(root, 'manifest.json')
const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
const seen = new Set()
const errors = []

for (const icon of manifest.icons || []) {
  if (!icon.id || seen.has(icon.id)) errors.push(`duplicate or missing id: ${icon.id || '<empty>'}`)
  seen.add(icon.id)
  if (!icon.source) errors.push(`${icon.id}: missing source`)
  if (!icon.license) errors.push(`${icon.id}: missing license`)
  if (icon.status === 'available') {
    if (!icon.file) {
      errors.push(`${icon.id}: available icon has no file`)
      continue
    }
    const path = resolve(root, icon.file)
    if (!path.startsWith(root) || !existsSync(path)) {
      errors.push(`${icon.id}: missing file ${icon.file}`)
      continue
    }
    const svg = readFileSync(path, 'utf8')
    if (!/^\s*<svg\b/i.test(svg)) errors.push(`${icon.id}: file is not an SVG root`)
  }
}

if (errors.length) {
  console.error(`Icon catalog: FAILED (${errors.length} issue(s))`)
  errors.forEach(error => console.error(`- ${error}`))
  process.exit(1)
}

const available = (manifest.icons || []).filter(icon => icon.status === 'available').length
const semantic = (manifest.icons || []).filter(icon => icon.status === 'semantic-drawio').length
console.log(`Icon catalog: PASSED (${available} local SVG, ${semantic} draw.io semantic entries)`)
