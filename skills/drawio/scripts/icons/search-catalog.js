#!/usr/bin/env node
import { existsSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { resolve } from 'node:path'

const here = resolve(new URL('.', import.meta.url).pathname, '../..')
const registry = JSON.parse(readFileSync(resolve(here, 'assets/icons/registry.json'), 'utf8'))
const query = (process.argv[2] || '').toLowerCase()
const results = []
for (const [alias, target] of Object.entries(registry.aliases || {})) {
  if (!query || alias.includes(query) || target.includes(query)) results.push({ id: alias, target, kind: 'alias' })
}
for (const [namespace, prefix] of Object.entries(registry.namespaces || {})) {
  if (!query || namespace.includes(query) || prefix.includes(query)) results.push({ id: `${namespace}.<shape>`, target: `${prefix}<shape>`, kind: 'official-namespace' })
}
const manifestPath = resolve(homedir(), '.drawio-icons/manifest.json')
if (existsSync(manifestPath)) {
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
  for (const icon of manifest.icons || []) {
    const haystack = `${icon.id} ${icon.title || ''} ${(icon.tags || []).join(' ')}`.toLowerCase()
    if (!query || haystack.includes(query)) {
      const kind = icon.status === 'semantic-drawio' ? 'semantic-drawio' : icon.status === 'planned' ? 'planned-local-svg' : 'local-svg'
      results.push({ ...icon, kind })
    }
  }
}
console.log(JSON.stringify({ query, results }, null, 2))
