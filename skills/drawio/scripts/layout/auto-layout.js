#!/usr/bin/env node
/**
 * Layout a draw.io YAML spec before rendering.
 * Engines: graphviz (dot), elkjs (optional), layered (offline fallback).
 * Manual node.bounds/position are preserved unless --force is supplied.
 */
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import * as yaml from 'js-yaml'

const args = process.argv.slice(2)
const input = args[0]
const output = args[1] || input
const engineArg = valueAfter('--engine') || 'auto'
const force = args.includes('--force')
const rankdir = valueAfter('--rankdir') || null

if (!input || args.includes('--help') || args.includes('-h')) {
  console.log('Usage: node auto-layout.js input.yaml [output.yaml] [--engine auto|graphviz|elk|layered] [--rankdir LR|TB] [--force]')
  process.exit(input ? 0 : 1)
}

function valueAfter(flag) {
  const index = args.indexOf(flag)
  return index >= 0 ? args[index + 1] : null
}

const spec = yaml.load(readFileSync(resolve(input), 'utf8')) || {}
spec.nodes = Array.isArray(spec.nodes) ? spec.nodes : []
spec.edges = Array.isArray(spec.edges) ? spec.edges : []
spec.meta = spec.meta || {}

const grid = Number(spec.meta.grid?.size || 8)
const direction = rankdir || (spec.meta.layout === 'vertical' ? 'TB' : 'LR')
const preserved = new Set()
const dimensions = new Map()

for (const node of spec.nodes) {
  const manual = node.bounds || node.position
  if (manual && !force) preserved.add(node.id)
  const size = node.size === 'small' ? [96, 48] : node.size === 'large' ? [168, 72] : node.size === 'xl' ? [220, 88] : [128, 60]
  dimensions.set(node.id, node.bounds ? [node.bounds.width, node.bounds.height] : size)
}

function snap(value) { return Math.round(value / grid) * grid }
function setPosition(node, x, y) {
  if (preserved.has(node.id)) return
  node.position = { x: snap(x), y: snap(y) }
  delete node.bounds
}

function graphvizLayout() {
  const dot = ['digraph G {', `rankdir=${direction};`, 'graph [nodesep=0.55, ranksep=0.8, margin=0.2];', 'node [shape=box];']
  for (const node of spec.nodes) dot.push(`"${escapeDot(node.id)}" [width=${dimensions.get(node.id)[0] / 72}, height=${dimensions.get(node.id)[1] / 72}];`)
  for (const edge of spec.edges) dot.push(`"${escapeDot(edge.from)}" -> "${escapeDot(edge.to)}";`)
  dot.push('}')
  const result = spawnSync('dot', ['-Tplain'], { input: dot.join('\n'), encoding: 'utf8' })
  if (result.status !== 0 || !result.stdout) return false
  const points = new Map()
  for (const line of result.stdout.split(/\r?\n/)) {
    const parts = line.trim().split(/\s+/)
    if (parts[0] !== 'node' || parts.length < 6) continue
    points.set(parts[1], { x: Number(parts[2]) * 72, y: Number(parts[3]) * 72 })
  }
  if (points.size !== spec.nodes.length) return false
  const maxY = Math.max(...[...points.values()].map(point => point.y))
  for (const node of spec.nodes) {
    const point = points.get(node.id)
    const y = direction === 'TB' ? maxY - point.y : point.y
    setPosition(node, point.x, y)
  }
  spec.meta.layoutEngine = 'graphviz-dot'
  return true
}

async function elkLayout() {
  let ELK
  try {
    const module = await import('elkjs/lib/elk.bundled.js')
    ELK = module.default || module
  } catch {
    return false
  }
  const elk = new ELK()
  const graph = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': direction,
      'elk.spacing.nodeNode': '40',
      'elk.layered.spacing.nodeNodeBetweenLayers': '72',
      'elk.edgeRouting': 'ORTHOGONAL'
    },
    children: spec.nodes.map(node => ({ id: node.id, width: dimensions.get(node.id)[0], height: dimensions.get(node.id)[1] })),
    edges: spec.edges.map((edge, index) => ({ id: `e${index}`, sources: [edge.from], targets: [edge.to] }))
  }
  const result = await elk.layout(graph)
  for (const node of spec.nodes) {
    const laid = result.children?.find(child => child.id === node.id)
    if (laid) setPosition(node, laid.x, laid.y)
  }
  spec.meta.layoutEngine = 'elk-layered'
  return true
}

function layeredLayout() {
  const ids = new Set(spec.nodes.map(node => node.id))
  const incoming = new Map([...ids].map(id => [id, 0]))
  const outgoing = new Map([...ids].map(id => [id, []]))
  for (const edge of spec.edges) {
    if (ids.has(edge.from) && ids.has(edge.to)) {
      incoming.set(edge.to, incoming.get(edge.to) + 1)
      outgoing.get(edge.from).push(edge.to)
    }
  }
  const rank = new Map()
  const queue = [...ids].filter(id => incoming.get(id) === 0)
  queue.forEach(id => rank.set(id, 0))
  while (queue.length) {
    const id = queue.shift()
    for (const next of outgoing.get(id)) {
      rank.set(next, Math.max(rank.get(next) || 0, (rank.get(id) || 0) + 1))
      incoming.set(next, incoming.get(next) - 1)
      if (incoming.get(next) === 0) queue.push(next)
    }
  }
  for (const node of spec.nodes) if (!rank.has(node.id)) rank.set(node.id, 0)
  const buckets = new Map()
  for (const node of spec.nodes) {
    const key = rank.get(node.id)
    if (!buckets.has(key)) buckets.set(key, [])
    buckets.get(key).push(node)
  }
  const gapX = 88
  const gapY = 44
  for (const [layer, nodes] of [...buckets.entries()].sort((a, b) => a[0] - b[0])) {
    nodes.forEach((node, index) => {
      const [width, height] = dimensions.get(node.id)
      const x = direction === 'TB' ? index * (width + gapX) + 80 : layer * (width + gapX) + 80
      const y = direction === 'TB' ? layer * (height + gapY) + 80 : index * (height + gapY) + 80
      setPosition(node, x, y)
    })
  }
  spec.meta.layoutEngine = 'layered-fallback'
}

function escapeDot(value) { return String(value).replace(/\\/g, '\\\\').replace(/"/g, '\\"') }

let completed = false
const preferElk = engineArg === 'elk' || (
  engineArg === 'auto' &&
  ((spec.modules?.length || 0) > 0 || spec.nodes.length > 20 || spec.edges.length > spec.nodes.length * 1.4)
)
if (preferElk) completed = await elkLayout()
if (!completed && (engineArg === 'auto' || engineArg === 'graphviz')) completed = graphvizLayout()
if (!completed && engineArg === 'elk') completed = graphvizLayout()
if (!completed) layeredLayout()

spec.meta.layout = direction === 'TB' ? 'vertical' : 'horizontal'
spec.meta.layoutPolicy = 'auto-layout-preserve-manual'
writeFileSync(resolve(output), yaml.dump(spec, { noRefs: true, lineWidth: 120 }), 'utf8')
console.error(`Auto-layout: ${spec.meta.layoutEngine} -> ${output}`)
