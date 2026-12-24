import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  P2LPerformance,
  matchP2LClip,
  matchP2LExpression,
  normalizeHitArea,
} from '../src/p2l_adapter.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const WEB_DIR = path.resolve(HERE, '..')
const REPO_ROOT = path.resolve(WEB_DIR, '..', '..')

function rangeFixture(ids = ['ParamMouthOpenY', 'ParamBrowLY', 'ParamCheek']) {
  return ids.map(id => ({ id, min: -1, max: 2, default: 0 }))
}

function playerFixture() {
  const overrides = []
  let cleared = 0
  let lipSyncCalls = []
  let currentValues = [0.2, 0.3, 0.4]
  return {
    rig: 7,
    overrides,
    lipSyncCalls,
    get cleared() { return cleared },
    rt: {
      p2l_clear_parameter_overrides(rig) {
        assert.equal(rig, 7)
        cleared++
      },
      p2l_set_parameter_override(rig, index, value, weight) {
        assert.equal(rig, 7)
        overrides.push({ index, value, weight })
      },
    },
    lipSync(value) { lipSyncCalls.push(value) },
    parameterValues: () => currentValues,
    setValues(next) { currentValues = next },
  }
}

test('normalizeHitArea handles PSD2Live and standard area names', () => {
  assert.equal(normalizeHitArea('HitAreaHead'), 'Head')
  assert.equal(normalizeHitArea('head'), 'Head')
  assert.equal(normalizeHitArea('HitAreaBody'), 'Body')
  assert.equal(normalizeHitArea('body'), 'Body')
  assert.equal(normalizeHitArea('HitAreaHair'), 'Hair')
  assert.equal(normalizeHitArea(''), '')
})

test('expression and clip matchers support ids, groups, display names and stems', () => {
  assert.equal(matchP2LExpression(['smile', 'sad'], ['Smile', 'Sad'], ['faces/Smile.exp3.json']), 'smile')
  assert.equal(matchP2LExpression(['s1'], ['Gentle Smile'], ['gentle smile']), 's1')
  assert.equal(matchP2LExpression(['smile'], ['Smile'], ['angry']), null)
  assert.equal(
    matchP2LClip(
      ['modifier:m29:6d6f74696f6e', 'modifier:m31:6d6f74696f6e'],
      ['Idle', 'Nod'],
      ['Idle', 'Nod'],
      ['nod'],
    ),
    'modifier:m31:6d6f74696f6e',
  )
  assert.equal(matchP2LClip(['c1'], ['Idle'], ['Idle'], ['Wave']), null)
})

test('P2LPerformance filters unknown IDs, clamps ranges and clears overrides', () => {
  const perf = new P2LPerformance(rangeFixture())
  const player = playerFixture()
  perf.setEmotion({ Missing: 1, ParamBrowLY: 99, ParamCheek: Number.NaN })
  perf.update(16)
  perf.applyToPlayer(player)
  assert.equal(player.cleared, 1)
  assert.equal(player.overrides.length, 1)
  assert.equal(player.overrides[0].index, 1)
  assert.equal(perf.face.get('ParamBrowLY').targetValue, 2)
  assert.equal(player.lipSyncCalls.length, 0)

  perf.setEmotion({})
  for (let i = 0; i < 60; i++) perf.update(16)
  assert.equal(perf.face.size, 0)
})

test('P2LPerformance mouth attack, release and suspended clock guard', () => {
  const perf = new P2LPerformance(rangeFixture())
  const player = playerFixture()
  perf.setSpeaking(true)
  perf.setMouth(Number.NaN)
  perf.update(9000)
  assert.equal(perf.mouthCurrent, 0)
  perf.setMouth(1)
  perf.update(9000)
  assert.ok(perf.mouthCurrent < 0.6)

  for (let i = 0; i < 60; i++) {
    perf.update(16)
    perf.applyToPlayer(player)
  }
  assert.ok(player.lipSyncCalls.at(-1) > 0.95)

  perf.setSpeaking(false)
  for (let i = 0; i < 90; i++) {
    perf.update(16)
    perf.applyToPlayer(player)
  }
  assert.equal(player.lipSyncCalls.at(-1), 0)
  const settledCalls = player.lipSyncCalls.length
  perf.update(16)
  perf.applyToPlayer(player)
  assert.equal(player.lipSyncCalls.length, settledCalls)
})

test('bundled Monika .p2lrt loads in real p2l_runtime.wasm and matches avatar map', async () => {
  const wasmPath = path.join(WEB_DIR, 'public', 'p2l_runtime.wasm')
  const assetDir = path.join(REPO_ROOT, 'maica gui assets', 'runtime', 'live2d_monika')
  const rigPath = path.join(assetDir, 'monika_master_a.p2lrt')
  const mapPath = path.join(assetDir, 'maica_avatar_map.json')

  const wasmBytes = fs.readFileSync(wasmPath)
  const rigBytes = new Uint8Array(fs.readFileSync(rigPath))
  const avatarMap = JSON.parse(fs.readFileSync(mapPath, 'utf-8'))

  const { instance } = await WebAssembly.instantiate(wasmBytes, {})
  const rt = instance.exports
  const td = new TextDecoder()
  const readCStr = (ptr) => {
    if (!ptr)
      return ''
    const mem = new Uint8Array(rt.memory.buffer)
    let end = ptr
    while (mem[end] !== 0) end++
    return td.decode(mem.subarray(ptr, end))
  }

  const ptr = rt.p2l_alloc(rigBytes.length)
  new Uint8Array(rt.memory.buffer, ptr, rigBytes.length).set(rigBytes)
  const rig = rt.p2l_rig_load(ptr, rigBytes.length, 0, 0)
  rt.p2l_dealloc(ptr, rigBytes.length)
  assert.ok(rig, 'monika_master_a.p2lrt failed to load in WASM runtime')

  try {
    const paramIds = Array.from({ length: rt.p2l_parameter_count(rig) }, (_, i) => readCStr(rt.p2l_parameter_id(rig, i)))
    const exprIds = Array.from({ length: rt.p2l_expression_count(rig) }, (_, i) => readCStr(rt.p2l_expression_id(rig, i)))
    const exprNames = Array.from({ length: rt.p2l_expression_count(rig) }, (_, i) => readCStr(rt.p2l_expression_name(rig, i)))
    const clipIds = Array.from({ length: rt.p2l_clip_count(rig) }, (_, i) => readCStr(rt.p2l_clip_id(rig, i)))
    const clipGroups = Array.from({ length: rt.p2l_clip_count(rig) }, (_, i) => readCStr(rt.p2l_clip_group(rig, i)))
    const clipNames = Array.from({ length: rt.p2l_clip_count(rig) }, (_, i) => readCStr(rt.p2l_clip_name(rig, i)))

    const paramSet = new Set(paramIds)
    for (const [emotion, rule] of Object.entries(avatarMap.emotions)) {
      if (rule.expressions.length)
        assert.ok(matchP2LExpression(exprIds, exprNames, rule.expressions), `emotion ${emotion} expression not found`)
      for (const id of Object.keys(rule.parameters))
        assert.ok(paramSet.has(id), `emotion ${emotion} parameter ${id} missing from rig`)
    }
    for (const [action, rule] of Object.entries(avatarMap.actions))
      assert.ok(matchP2LClip(clipIds, clipGroups, clipNames, rule.motions), `action ${action} clip not found`)

    rt.p2l_behaviors(rig, 1 | 2 | 4 | 8)
    rt.p2l_lip_sync(rig, 0.8)
    rt.p2l_update(rig, 0.05)
    const mouthIdx = paramIds.indexOf('ParamMouthOpenY')
    const cheekIdx = paramIds.indexOf('ParamCheek')
    assert.ok(mouthIdx >= 0 && cheekIdx >= 0)
    const mouthValues = new Float32Array(rt.memory.buffer, rt.p2l_parameter_current(rig), paramIds.length)
    assert.ok(mouthValues[mouthIdx] > 0.5, `expected ParamMouthOpenY > 0.5, got ${mouthValues[mouthIdx]}`)

    rt.p2l_set_parameter_override(rig, cheekIdx, 0.75, 1.0)
    rt.p2l_update(rig, 0.016)
    const overrideValues = new Float32Array(rt.memory.buffer, rt.p2l_parameter_current(rig), paramIds.length)
    assert.ok(Math.abs(overrideValues[cheekIdx] - 0.75) < 1e-4)

    rt.p2l_clear_parameter_overrides(rig)
    rt.p2l_update(rig, 0.016)
    const clearedValues = new Float32Array(rt.memory.buffer, rt.p2l_parameter_current(rig), paramIds.length)
    assert.ok(Math.abs(clearedValues[cheekIdx]) < 1e-4)
  }
  finally {
    rt.p2l_rig_free(rig)
  }
})
