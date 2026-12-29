import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  P2LPerformance,
  classifyRigZone,
  computeStageView,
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

async function withRealMonikaRig(fn) {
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

  const out = rt.p2l_alloc(12)
  const paramIds = []
  const ranges = []
  for (let i = 0; i < rt.p2l_parameter_count(rig); i++) {
    const id = readCStr(rt.p2l_parameter_id(rig, i))
    rt.p2l_parameter_range(rig, i, out, out + 4, out + 8)
    const [min, max, def] = new Float32Array(rt.memory.buffer, out, 3)
    paramIds.push(id)
    ranges.push({ id, min, max, default: def })
  }
  rt.p2l_dealloc(out, 12)

  let behaviorFlags = 1 | 2 | 4
  rt.p2l_behaviors(rig, behaviorFlags)
  const player = {
    rig,
    rt,
    setParameter(id, value) {
      const idx = paramIds.indexOf(id)
      if (idx >= 0)
        rt.p2l_set_parameter(rig, idx, value)
    },
    lookAt(x, y) {
      rt.p2l_look_at(rig, x, y)
    },
    lipSync(level) {
      if ((behaviorFlags & 8) === 0) {
        behaviorFlags |= 8
        rt.p2l_behaviors(rig, behaviorFlags)
      }
      rt.p2l_lip_sync(rig, level)
    },
    parameterValues() {
      return Array.from(new Float32Array(rt.memory.buffer, rt.p2l_parameter_current(rig), paramIds.length))
    },
  }

  try {
    await fn({ rt, rig, paramIds, ranges, avatarMap, player })
  }
  finally {
    rt.p2l_rig_free(rig)
  }
}

test('emotions never freeze natural blinking in real WASM runtime', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, avatarMap, player }) => {
    const eyeL = paramIds.indexOf('ParamEyeLOpen')
    const eyeR = paramIds.indexOf('ParamEyeROpen')
    assert.ok(eyeL >= 0 && eyeR >= 0)

    for (const emotion of ['gentle', 'shy', 'sad', 'surprised']) {
      const rule = avatarMap.emotions[emotion]
      assert.deepEqual(rule.expressions, [], `${emotion} should not depend on locking .exp3 presets`)
      const perf = new P2LPerformance(ranges)
      perf.enableIdleLife(true)
      perf.setGazeEnabled(true)
      perf.setEmotion(rule.parameters)

      let minL = 1
      let minR = 1
      let maxL = 0
      const dt = 1 / 60
      for (let f = 0; f < 420; f++) {
        perf.update(dt * 1000)
        perf.applyToPlayer(player)
        rt.p2l_update(rig, dt)
        const vals = player.parameterValues()
        perf.captureValues(player)
        if (f > 20) {
          minL = Math.min(minL, vals[eyeL])
          minR = Math.min(minR, vals[eyeR])
          maxL = Math.max(maxL, vals[eyeL])
        }
      }
      assert.ok(minL < 0.1 && minR < 0.1, `emotion ${emotion} froze blinking (minL=${minL}, minR=${minR})`)
      assert.ok(maxL > 0.80, `emotion ${emotion} kept eyes shut (maxL=${maxL})`)
    }
  })
})

test('all 10 resting emotions stay closed, wave stays closed and settles, and reactive gestures open briefly', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, avatarMap, player }) => {
    assert.ok(!avatarMap.actions.wave.motions.some(m => m.toLowerCase() === 'talk'))

    const mouthIdx = paramIds.indexOf('ParamMouthOpenY')
    const angleZIdx = paramIds.indexOf('ParamAngleZ')
    const bodyZIdx = paramIds.indexOf('ParamBodyAngleZ')
    assert.ok(mouthIdx >= 0 && angleZIdx >= 0 && bodyZIdx >= 0)

    const perf = new P2LPerformance(ranges)
    const dt = 1 / 60

    for (const [emotion, rule] of Object.entries(avatarMap.emotions)) {
      perf.setEmotion(rule.parameters)
      for (let f = 0; f < 75; f++) {
        perf.update(dt * 1000)
        perf.applyToPlayer(player)
        rt.p2l_update(rig, dt)
        const val = player.parameterValues()[mouthIdx]
        assert.ok(val < 0.02, `resting emotion ${emotion} opened mouth at frame ${f}: ${val}`)
      }
    }

    perf.setEmotion({})
    for (let f = 0; f < 90; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
    }

    // Disable built-in BREATH (which oscillates ParamAngleZ ±5°) to verify exact zero-residual wave settle.
    rt.p2l_behaviors(rig, 1 | 4)
    assert.equal(perf.triggerAction('wave'), true)
    let peakAngleZ = 0
    let peakBodyZ = 0
    let finalAngleZ = 0
    let finalBodyZ = 0
    for (let f = 0; f < 120; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
      const vals = player.parameterValues()
      assert.ok(vals[mouthIdx] < 0.02, `wave flapped mouth open at frame ${f}: ${vals[mouthIdx]}`)
      peakAngleZ = Math.max(peakAngleZ, Math.abs(vals[angleZIdx]))
      peakBodyZ = Math.max(peakBodyZ, Math.abs(vals[bodyZIdx]))
      finalAngleZ = vals[angleZIdx]
      finalBodyZ = vals[bodyZIdx]
    }
    assert.ok(peakAngleZ > 3.0, `wave did not tilt head smoothly (peak=${peakAngleZ})`)
    assert.ok(peakBodyZ > 1.5, `wave did not sway body smoothly (peak=${peakBodyZ})`)
    assert.equal(perf.activeGesture, null)
    assert.equal(perf._touchedBaseParams.size, 0)
    assert.ok(Math.abs(finalAngleZ) < 0.05, `wave did not settle back to rest (finalAngleZ=${finalAngleZ})`)
    assert.ok(Math.abs(finalBodyZ) < 0.05, `wave did not settle back to rest (finalBodyZ=${finalBodyZ})`)

    // Reactive gestures open mouth briefly and settle back closed cleanly.
    for (const action of ['surprise', 'chuckle', 'cheer']) {
      assert.equal(perf.triggerAction(action), true)
      let peakMouth = 0
      for (let f = 0; f < 130; f++) {
        perf.update(dt * 1000)
        perf.applyToPlayer(player)
        rt.p2l_update(rig, dt)
        peakMouth = Math.max(peakMouth, player.parameterValues()[mouthIdx])
      }
      assert.ok(peakMouth > 0.15, `reactive gesture ${action} did not open mouth briefly (peak=${peakMouth})`)
      const settledMouth = player.parameterValues()[mouthIdx]
      assert.ok(settledMouth < 0.02, `reactive gesture ${action} left mouth open (final=${settledMouth})`)
    }
  })
})

test('P2LPerformance smooth gaze return and organic idle life', () => {
  const perf = new P2LPerformance(rangeFixture(['ParamAngleX', 'ParamAngleY', 'ParamAngleZ', 'ParamBodyAngleZ']))
  perf.enableIdleLife(true)
  perf.setGazeEnabled(true)

  perf.setPointerGaze(0.8, 0.5)
  for (let i = 0; i < 30; i++) perf.update(16.67)
  assert.ok(perf.gazeCurrent.x > 0.65 && perf.gazeCurrent.y > 0.4)

  perf.clearPointerGaze()
  perf.update(16.67)
  assert.ok(Math.abs(perf.gazeCurrent.x) > 0.3, `gaze snapped instantly to ${perf.gazeCurrent.x}`)

  for (let i = 0; i < 120; i++) perf.update(16.67)
  assert.ok(Math.abs(perf.gazeCurrent.x) < 0.16 && Math.abs(perf.gazeCurrent.y) < 0.14)
})

test('extreme corner mouse gaze stays eye-led and within undistorted head limits in real WASM', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, avatarMap, player }) => {
    rt.p2l_behaviors(rig, 1 | 2)
    const eyeBallX = paramIds.indexOf('ParamEyeBallX')
    const eyeBallY = paramIds.indexOf('ParamEyeBallY')
    const angleX = paramIds.indexOf('ParamAngleX')
    const angleY = paramIds.indexOf('ParamAngleY')
    const angleZ = paramIds.indexOf('ParamAngleZ')
    const eyeL = paramIds.indexOf('ParamEyeLOpen')
    assert.ok(eyeBallX >= 0 && eyeBallY >= 0 && angleX >= 0 && angleY >= 0 && angleZ >= 0 && eyeL >= 0)

    const perf = new P2LPerformance(ranges)
    perf.enableIdleLife(true)
    perf.setGazeEnabled(true)
    perf.setEmotion(avatarMap.emotions.playful.parameters)

    let minEyeL = 1
    let maxAbsEyeX = 0
    let maxAbsEyeY = 0
    let maxAbsAngleX = 0
    let maxAbsAngleY = 0
    let maxAbsAngleZ = 0
    const dt = 1 / 60

    for (const [cx, cy] of [[-1, 1], [1, 1], [-1, -1], [1, -1]]) {
      perf.setPointerGaze(cx, cy)
      for (let f = 0; f < 90; f++) {
        perf.update(dt * 1000)
        perf.applyToPlayer(player)
        rt.p2l_update(rig, dt)
        const vals = player.parameterValues()
        perf.captureValues(player)
        minEyeL = Math.min(minEyeL, vals[eyeL])
        maxAbsEyeX = Math.max(maxAbsEyeX, Math.abs(vals[eyeBallX]))
        maxAbsEyeY = Math.max(maxAbsEyeY, Math.abs(vals[eyeBallY]))
        maxAbsAngleX = Math.max(maxAbsAngleX, Math.abs(vals[angleX]))
        maxAbsAngleY = Math.max(maxAbsAngleY, Math.abs(vals[angleY]))
        maxAbsAngleZ = Math.max(maxAbsAngleZ, Math.abs(vals[angleZ]))
      }
    }

    assert.ok(maxAbsEyeX > 0.60, `expected vivid horizontal eye gaze, got ${maxAbsEyeX}`)
    assert.ok(maxAbsEyeY > 0.45, `expected vivid vertical eye gaze, got ${maxAbsEyeY}`)
    assert.ok(maxAbsAngleX <= 23.0, `AngleX exceeded undistorted limit: ${maxAbsAngleX}`)
    assert.ok(maxAbsAngleY <= 13.5, `AngleY exceeded undistorted limit: ${maxAbsAngleY}`)
    assert.ok(maxAbsAngleZ <= 15.0, `AngleZ exceeded undistorted limit: ${maxAbsAngleZ}`)
    assert.ok(minEyeL < 0.1, `blinking froze during corner gaze tracking: minEyeL=${minEyeL}`)
  })
})

test('expanded natural actions animate smoothly, settle cleanly, and preserve blinking in real WASM', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, avatarMap, player }) => {
    const specs = [
      { name: 'chuckle', param: 'ParamMouthForm', minPeak: 0.20 },
      { name: 'sigh', param: 'ParamAngleY', minPeak: 2.5 },
      { name: 'blush_away', param: 'ParamCheek', minPeak: 0.25 },
      { name: 'think', param: 'ParamAngleZ', minPeak: 3.0 },
      { name: 'cheer', param: 'ParamBodyAngleY', minPeak: 1.8 },
    ]
    const eyeL = paramIds.indexOf('ParamEyeLOpen')
    const dt = 1 / 60

    for (const spec of specs) {
      assert.ok(avatarMap.actions[spec.name], `missing ${spec.name} in maica_avatar_map.json`)
      const targetIdx = paramIds.indexOf(spec.param)
      assert.ok(targetIdx >= 0, `missing param ${spec.param}`)

      // Verify clean animation & zero-residual settle with BREATH off.
      rt.p2l_behaviors(rig, 1)
      const perf = new P2LPerformance(ranges)
      assert.equal(perf.triggerAction(spec.name), true)
      let peak = 0
      for (let f = 0; f < 130; f++) {
        perf.update(dt * 1000)
        perf.applyToPlayer(player)
        rt.p2l_update(rig, dt)
        const vals = player.parameterValues()
        peak = Math.max(peak, Math.abs(vals[targetIdx]))
      }
      assert.ok(peak >= spec.minPeak, `${spec.name} did not animate ${spec.param} enough (peak=${peak})`)
      assert.equal(perf.activeGesture, null, `${spec.name} did not finish`)
      assert.equal(perf._touchedBaseParams.size, 0, `${spec.name} leaked touched base params`)
      const settled = player.parameterValues()
      assert.ok(Math.abs(settled[targetIdx]) < 0.05, `${spec.name} did not settle ${spec.param}: ${settled[targetIdx]}`)

      // Verify blinking still completes while running the action.
      const blinkPerf = new P2LPerformance(ranges)
      blinkPerf.triggerAction(spec.name)
      let minEyeL = 1
      for (let f = 0; f < 360; f++) {
        blinkPerf.update(dt * 1000)
        blinkPerf.applyToPlayer(player)
        rt.p2l_update(rig, dt)
        minEyeL = Math.min(minEyeL, player.parameterValues()[eyeL])
      }
      assert.ok(minEyeL < 0.1, `${spec.name} froze blinking: minEyeL=${minEyeL}`)
    }
  })
})

test('spontaneous idle habit triggers after quiet period and yields immediately on user input', () => {
  const perf = new P2LPerformance(rangeFixture([
    'ParamAngleX', 'ParamAngleY', 'ParamAngleZ', 'ParamBodyAngleY', 'ParamBodyLean',
    'ParamEyeLOpen', 'ParamEyeROpen', 'ParamEyeBallX', 'ParamEyeBallY',
    'ParamBrowLY', 'ParamBrowRY', 'ParamCheek', 'ParamMouthForm',
    'ParamMouthPuckerWiden', 'ParamA', 'ParamU',
  ]))
  perf.enableIdleLife(true)
  perf.setGazeEnabled(true)

  // Should stay quiet before 26s.
  for (let i = 0; i < 400; i++) perf.update(50) // 20s
  assert.equal(perf.activeGesture, null)

  // Should fire automatically around 26s (before 28s).
  let sawSpontaneous = false
  for (let i = 0; i < 160; i++) {
    perf.update(50) // up to +8s = 28s total
    if (perf.activeGesture?.spontaneous) {
      sawSpontaneous = true
      break
    }
  }
  assert.ok(sawSpontaneous && perf.activeGesture?.spontaneous, 'expected spontaneous idle habit after quiet period')

  // Yields immediately when user moves mouse.
  perf.setPointerGaze(0.2, 0.1)
  assert.equal(perf.activeGesture, null)
  assert.equal(perf.quietSec, 0)

  // Also yields immediately when speaking begins.
  perf.clearPointerGaze()
  perf.triggerAction('think', { scale: 0.65, spontaneous: true })
  assert.ok(perf.activeGesture)
  perf.setSpeaking(true)
  assert.equal(perf.activeGesture, null)
})

test('real .p2lrt carries high-density 5-layer sculpted mouth geometry including ArtMeshToothB', async () => {
  await withRealMonikaRig(async ({ rt, rig }) => {
    const td = new TextDecoder()
    const readCStr = (ptr) => {
      if (!ptr)
        return ''
      const mem = new Uint8Array(rt.memory.buffer)
      let end = ptr
      while (mem[end] !== 0) end++
      return td.decode(mem.subarray(ptr, end))
    }
    const counts = new Map()
    const meshCount = rt.p2l_mesh_count(rig)
    for (let i = 0; i < meshCount; i++)
      counts.set(readCStr(rt.p2l_mesh_id(rig, i)), rt.p2l_mesh_vertex_count(rig, i))

    assert.ok(counts.has('ArtMeshToothB'), 'missing ArtMeshToothB in monika_master_a.p2lrt')
    assert.ok(counts.get('ArtMeshToothB') >= 40, `ArtMeshToothB verts too low: ${counts.get('ArtMeshToothB')}`)
    assert.ok(counts.get('ArtMeshMouthClose') >= 70, `ArtMeshMouthClose verts too low: ${counts.get('ArtMeshMouthClose')}`)
    assert.ok(counts.get('ArtMeshToothT') >= 70, `ArtMeshToothT verts too low: ${counts.get('ArtMeshToothT')}`)
    assert.ok(counts.get('ArtMeshTongue') >= 40, `ArtMeshTongue verts too low: ${counts.get('ArtMeshTongue')}`)
    assert.ok(counts.get('ArtMeshMouthOpen') >= 75, `ArtMeshMouthOpen verts too low: ${counts.get('ArtMeshMouthOpen')}`)
  })
})

test('speech lipSync opens cleanly from closed happy rest without double-adding and returns closed', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, avatarMap, player }) => {
    const mouthIdx = paramIds.indexOf('ParamMouthOpenY')
    assert.ok(mouthIdx >= 0)
    const perf = new P2LPerformance(ranges)
    const dt = 1 / 60

    perf.setEmotion(avatarMap.emotions.happy.parameters)
    for (let f = 0; f < 75; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
    }
    const restingOpen = player.parameterValues()[mouthIdx]
    assert.ok(restingOpen < 0.02, `happy resting mouth should stay closed, got ${restingOpen}`)

    perf.setSpeaking(true)
    perf.setMouth(0.65)
    let peakSpeaking = 0
    for (let f = 0; f < 60; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
      peakSpeaking = Math.max(peakSpeaking, player.parameterValues()[mouthIdx])
    }
    const speakingOpen = player.parameterValues()[mouthIdx]
    assert.ok(peakSpeaking <= 0.72, `speech overshot or double-added: peak=${peakSpeaking}`)
    assert.ok(speakingOpen >= 0.58 && speakingOpen <= 0.72, `speech did not track ~0.65: got ${speakingOpen}`)

    perf.setSpeaking(false)
    for (let f = 0; f < 90; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
    }
    const recoveredOpen = player.parameterValues()[mouthIdx]
    assert.ok(
      recoveredOpen < 0.02,
      `happy resting mouth did not close cleanly after speech stopped: got ${recoveredOpen}`,
    )
  })
})

test('Neuro-style saccade-and-hold eye darts and closed autonomous micro-expressions trigger, soften on hover, and yield', () => {
  const perf = new P2LPerformance(rangeFixture([
    'ParamAngleX', 'ParamAngleY', 'ParamAngleZ', 'ParamBodyAngleY', 'ParamBodyLean',
    'ParamEyeLOpen', 'ParamEyeROpen', 'ParamEyeBallX', 'ParamEyeBallY', 'ParamEyeBallForm',
    'ParamBrowLY', 'ParamBrowRY', 'ParamCheek', 'ParamMouthForm', 'ParamMouthOpenY',
    'ParamMouthX', 'ParamMouthCornerL', 'ParamMouthCornerR', 'ParamMouthPuckerWiden',
    'ParamA', 'ParamO',
  ]))
  perf.enableIdleLife(true)
  perf.setGazeEnabled(true)

  // Saccade-and-hold fires after the calmer 2.8s hold WITHOUT firing extra idle speech blinks.
  let sawDart = false
  for (let i = 0; i < 72; i++) {
    perf.update(50) // up to 3.6s
    assert.equal(perf._speechBlinkElapsed, -1, 'idle saccade should not trigger extra speaking blinks')
    if (Math.abs(perf.gazeCurrent.x) > 0.25)
      sawDart = true
  }
  assert.ok(sawDart, `expected brisk saccade eye dart > 0.25, got ${perf.gazeCurrent.x}`)

  // Autonomous micro-expression triggers between 6s and 9s (we are at 3.6s) and never opens mouth.
  let sawMicro = false
  for (let i = 0; i < 115; i++) {
    perf.update(50) // up to 9.35s
    const off = perf._collectOffsets()
    assert.equal(off.get('ParamMouthOpenY') || 0, 0, 'autonomous micro-expression must keep mouth closed')
    if (perf.activeMicro && !sawMicro)
      sawMicro = true
  }
  assert.ok(sawMicro, 'expected autonomous micro-expression between 6s and 9s')

  // Trigger a fresh peak check cleanly and verify hover softening (0.45x) + zero mouth opening.
  perf.activeMicro = { name: 'curious_oh', elapsedSec: 1.0, durationSec: 2.1 }
  const idleOffsets = perf._collectOffsets()
  assert.equal(idleOffsets.get('ParamMouthOpenY') || 0, 0)
  const idleAngleZ = idleOffsets.get('ParamAngleZ') || 0
  perf.pointerActive = true
  const hoverOffsets = perf._collectOffsets()
  const hoverAngleZ = hoverOffsets.get('ParamAngleZ') || 0
  assert.ok(Math.abs(hoverAngleZ) < Math.abs(idleAngleZ), `expected hover to soften micro-expression (${hoverAngleZ} vs ${idleAngleZ})`)

  // Clears immediately on manual action or speech.
  perf.pointerActive = false
  assert.equal(perf.triggerAction('nod'), true)
  assert.equal(perf.activeMicro, null)

  perf.activeGesture = null
  perf.activeMicro = { name: 'soft_smirk', elapsedSec: 0.5, durationSec: 2.3 }
  perf.setSpeaking(true)
  assert.equal(perf.activeMicro, null)
})

test('real .p2lrt ArtMeshNeck stays free of opposite-direction shear under AngleZ head tilts', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds }) => {
    const td = new TextDecoder()
    const readCStr = (ptr) => {
      if (!ptr)
        return ''
      const mem = new Uint8Array(rt.memory.buffer)
      let end = ptr
      while (mem[end] !== 0) end++
      return td.decode(mem.subarray(ptr, end))
    }
    rt.p2l_behaviors(rig, 0)
    const angleZIdx = paramIds.indexOf('ParamAngleZ')
    assert.ok(angleZIdx >= 0)
    let neckIdx = -1
    for (let i = 0; i < rt.p2l_mesh_count(rig); i++) {
      if (readCStr(rt.p2l_mesh_id(rig, i)) === 'ArtMeshNeck') {
        neckIdx = i
        break
      }
    }
    assert.ok(neckIdx >= 0, 'missing ArtMeshNeck')

    const midBandX = (az) => {
      for (let i = 0; i < paramIds.length; i++) rt.p2l_set_parameter(rig, i, 0)
      rt.p2l_set_parameter(rig, angleZIdx, az)
      rt.p2l_update(rig, 0.016)
      const vc = rt.p2l_mesh_vertex_count(rig, neckIdx)
      const verts = new Float32Array(rt.memory.buffer, rt.p2l_mesh_vertices(rig, neckIdx), vc * 2)
      let sx = 0
      let n = 0
      for (let k = 0; k < vc; k++) {
        const y = verts[k * 2 + 1]
        if (y >= 710 && y < 760) {
          sx += verts[k * 2]
          n++
        }
      }
      assert.ok(n > 0, 'expected neck vertices inside y=710..760 mid-band')
      return sx / n
    }

    const baseX = midBandX(0)
    const leftX = midBandX(-14)
    const rightX = midBandX(14)
    assert.ok(Math.abs(leftX - baseX) < 2.0, `ArtMeshNeck sheared at AngleZ=-14: delta=${leftX - baseX}`)
    assert.ok(Math.abs(rightX - baseX) < 2.0, `ArtMeshNeck sheared at AngleZ=+14: delta=${rightX - baseX}`)
  })
})

test('classifyRigZone maps crown, cheeks, face center, body, hair, and background cleanly', () => {
  assert.equal(classifyRigZone(832, 320, 1664, 2496), 'crown')
  assert.equal(classifyRigZone(720, 610, 1664, 2496), 'cheek_l')
  assert.equal(classifyRigZone(944, 610, 1664, 2496), 'cheek_r')
  assert.equal(classifyRigZone(832, 560, 1664, 2496), 'face_center')
  assert.equal(classifyRigZone(832, 1100, 1664, 2496), 'body')
  assert.equal(classifyRigZone(1320, 900, 1664, 2496), 'hair')
  assert.equal(classifyRigZone(100, 100, 1664, 2496), 'none')
  assert.equal(classifyRigZone(Number.NaN, 300, 1664, 2496), 'none')
})

test('headpat requires gentle sustained stroking, stays safe with blink/mouth/neck, and fades with afterglow', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, player }) => {
    const eyeL = paramIds.indexOf('ParamEyeLOpen')
    const cheek = paramIds.indexOf('ParamCheek')
    const mouth = paramIds.indexOf('ParamMouthOpenY')
    const angleZ = paramIds.indexOf('ParamAngleZ')
    assert.ok(eyeL >= 0 && cheek >= 0 && mouth >= 0 && angleZ >= 0)

    const perf = new P2LPerformance(ranges)
    perf.enableIdleLife(true)
    perf.setGazeEnabled(true)
    const dt = 1 / 60

    // A single fast pass across crown must NOT trigger headpat.
    perf.setPointerPosition(620, 320, 1664, 2496, { dtSec: dt })
    perf.setPointerPosition(960, 320, 1664, 2496, { dtSec: dt })
    perf.update(dt * 1000)
    assert.ok(perf.headpatLevel < 0.05, `fast swipe mis-triggered headpat: ${perf.headpatLevel}`)

    // Sustained gentle back-and-forth stroking engages headpat while keeping blink, mouth, and neck safe.
    let minEyeL = 1
    let maxCheek = 0
    let maxAbsAngleZ = 0
    let x = 760
    let dir = 1
    for (let f = 0; f < 360; f++) {
      x += dir * 10
      if (x >= 900 || x <= 760)
        dir = -dir
      if (f < 150)
        perf.setPointerPosition(x, 320, 1664, 2496, { dtSec: dt })
      else if (f === 150)
        perf.clearPointerGaze()
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
      const vals = player.parameterValues()
      perf.captureValues(player)
      minEyeL = Math.min(minEyeL, vals[eyeL])
      maxCheek = Math.max(maxCheek, vals[cheek])
      maxAbsAngleZ = Math.max(maxAbsAngleZ, Math.abs(vals[angleZ]))
      assert.ok(vals[mouth] < 0.02, `headpat opened mouth at frame ${f}: ${vals[mouth]}`)
      if (f === 149)
        assert.ok(perf.headpatLevel > 0.6, `sustained stroking did not engage headpat: ${perf.headpatLevel}`)
      if (f === 198) // ~0.8s after leave: warm afterglow remains
        assert.ok(perf.headpatLevel > 0.1, `headpat afterglow vanished too quickly: ${perf.headpatLevel}`)
    }
    assert.ok(maxCheek > 0.3, `expected warm blush during headpat, got ${maxCheek}`)
    assert.ok(minEyeL < 0.1, `headpat froze blinking: minEyeL=${minEyeL}`)
    assert.ok(maxAbsAngleZ <= 12.0, `headpat exceeded safe AngleZ bound: ${maxAbsAngleZ}`)

    // After ~8s idle, afterglow fully settles near 0.
    for (let f = 0; f < 360; f++) perf.update(dt * 1000)
    assert.ok(perf.headpatLevel < 0.05, `headpat did not settle: ${perf.headpatLevel}`)

    // Yields rapidly when speaking begins.
    perf.headpatLevel = 0.9
    perf._headpatStroke = 250
    perf.setSpeaking(true)
    for (let f = 0; f < 36; f++) perf.update(dt * 1000)
    assert.ok(perf.headpatLevel < 0.1, `headpat did not yield to speech: ${perf.headpatLevel}`)
  })
})

test('directional cheek poke, combo, cheek nuzzle, and close-gaze warmth keep mouth closed', () => {
  const perf = new P2LPerformance(rangeFixture([
    'ParamAngleX', 'ParamAngleY', 'ParamAngleZ', 'ParamBodyAngleY', 'ParamBodyLean',
    'ParamEyeLOpen', 'ParamEyeROpen', 'ParamEyeBallX', 'ParamEyeBallY', 'ParamEyeBallForm',
    'ParamBrowLY', 'ParamBrowRY', 'ParamCheek', 'ParamMouthForm', 'ParamMouthOpenY',
    'ParamMouthX', 'ParamMouthCornerL', 'ParamMouthCornerR', 'ParamMouthPuckerWiden',
  ]))
  const dt = 1 / 60

  // Poke left cheek -> head pushes RIGHT (+X), eyes glance LEFT (-X).
  assert.equal(perf.handlePointerTap(720, 610, 1664, 2496), 'cheek_l')
  for (let i = 0; i < 16; i++) perf.update(dt * 1000)
  const leftOff = perf._collectOffsets()
  assert.ok((leftOff.get('ParamAngleX') || 0) > 1.5, `left poke did not push head right: ${leftOff.get('ParamAngleX')}`)
  assert.ok((leftOff.get('ParamEyeBallX') || 0) < -0.15, `left poke did not glance back left: ${leftOff.get('ParamEyeBallX')}`)
  assert.equal(leftOff.get('ParamMouthOpenY') || 0, 0)
  const blush1 = leftOff.get('ParamCheek') || 0

  // Second poke right cheek (combo 2) -> reverses signs & deepens blush.
  assert.equal(perf.handlePointerTap(944, 610, 1664, 2496), 'cheek_r')
  for (let i = 0; i < 16; i++) perf.update(dt * 1000)
  const rightOff = perf._collectOffsets()
  assert.ok((rightOff.get('ParamAngleX') || 0) < -1.5, `right poke did not push head left: ${rightOff.get('ParamAngleX')}`)
  assert.ok((rightOff.get('ParamEyeBallX') || 0) > 0.15, `right poke did not glance back right: ${rightOff.get('ParamEyeBallX')}`)
  assert.ok((rightOff.get('ParamCheek') || 0) > blush1, 'expected combo poke to deepen blush')
  assert.equal(rightOff.get('ParamMouthOpenY') || 0, 0)

  // Clear poke and linger near cheek_l -> builds nuzzleLevel > 0.5 with zero mouth opening.
  for (let i = 0; i < 90; i++) perf.update(dt * 1000)
  perf.setPointerPosition(720, 610, 1664, 2496, { dtSec: dt })
  for (let i = 0; i < 75; i++) perf.update(dt * 1000)
  assert.ok(perf.nuzzleLevel > 0.5, `expected cheek dwell nuzzle > 0.5, got ${perf.nuzzleLevel}`)
  assert.equal(perf._collectOffsets().get('ParamMouthOpenY') || 0, 0)

  // Linger near face_center -> builds closeGazeLevel > 0.5 with zero mouth opening.
  perf.setPointerPosition(832, 560, 1664, 2496, { dtSec: dt })
  for (let i = 0; i < 75; i++) perf.update(dt * 1000)
  assert.ok(perf.closeGazeLevel > 0.5, `expected close gaze warmth > 0.5, got ${perf.closeGazeLevel}`)
  assert.equal(perf._collectOffsets().get('ParamMouthOpenY') || 0, 0)

  // Leave -> all dwell levels decay cleanly back toward 0.
  perf.clearPointerGaze()
  for (let i = 0; i < 360; i++) perf.update(dt * 1000)
  assert.ok(perf.nuzzleLevel < 0.05 && perf.closeGazeLevel < 0.05)
})

test('hair brush drives bounded real-WASM physics wind and settles cleanly back to rest', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, player }) => {
    rt.p2l_behaviors(rig, 0)
    const windCalls = []
    const origWind = rt.p2l_physics_wind.bind(rt)
    player.rt = {
      ...rt,
      p2l_physics_wind(r, wx, wy) {
        windCalls.push([wx, wy])
        return origWind(r, wx, wy)
      },
    }
    const hairIndices = paramIds
      .map((id, idx) => (id.startsWith('ParamFront_') || id.startsWith('ParamBack_') ? idx : -1))
      .filter(idx => idx >= 0)
    assert.ok(hairIndices.length > 0)

    const perf = new P2LPerformance(ranges)
    const dt = 1 / 60
    let peakHair = 0
    let maxAbsWindX = 0
    for (let f = 0; f < 30; f++) {
      perf.setPointerPosition(1120 + f * 12, 700, 1664, 2496, { dtSec: dt })
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
      maxAbsWindX = Math.max(maxAbsWindX, Math.abs(perf.physicsWindCurrent.x))
      const vals = player.parameterValues()
      for (const idx of hairIndices)
        peakHair = Math.max(peakHair, Math.abs(vals[idx]))
    }
    assert.ok(maxAbsWindX > 0.05 && maxAbsWindX <= 0.45, `unexpected physics wind range: ${maxAbsWindX}`)
    assert.ok(peakHair > 0.15, `expected hair chains to sway under brush wind, got ${peakHair}`)

    // Stop brushing -> wind resets to (0, 0) and hair chains settle near rest.
    perf.clearPointerGaze()
    for (let f = 0; f < 180; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
    }
    assert.deepEqual(windCalls.at(-1), [0, 0], 'expected final physics wind call to reset cleanly to [0, 0]')
    const endVals = player.parameterValues()
    let settledMax = 0
    for (const idx of hairIndices)
      settledMax = Math.max(settledMax, Math.abs(endVals[idx]))
    assert.ok(settledMax < 0.05, `expected hair chains to settle near rest, got ${settledMax}`)
  })
})

test('idle blinking stays calm while speaking blinks livelier over 60s in real WASM', async () => {
  const countMode = async (speaking) => {
    let count = 0
    await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, player }) => {
      rt.p2l_behaviors(rig, 1 | 2)
      const eyeL = paramIds.indexOf('ParamEyeLOpen')
      assert.ok(eyeL >= 0)
      const perf = new P2LPerformance(ranges)
      perf.enableIdleLife(true)
      perf.setGazeEnabled(true)
      if (speaking) {
        perf.setSpeaking(true)
        perf.setMouth(0.5)
      }
      const dt = 1 / 60
      let inBlink = false
      for (let f = 0; f < 3600; f++) {
        perf.update(dt * 1000)
        perf.applyToPlayer(player)
        rt.p2l_update(rig, dt)
        const v = player.parameterValues()[eyeL]
        perf.captureValues(player)
        if (!inBlink && v < 0.25) {
          inBlink = true
          count++
        }
        else if (inBlink && v > 0.7) {
          inBlink = false
        }
      }
    })
    return count
  }

  const idleBlinks = await countMode(false)
  const speakingBlinks = await countMode(true)
  assert.ok(idleBlinks >= 10 && idleBlinks <= 18, `expected calm idle blink rate (10..18/min), got ${idleBlinks}`)
  assert.ok(
    speakingBlinks >= idleBlinks + 6 && speakingBlinks <= 36,
    `expected livelier speaking blink rate (${idleBlinks + 6}..36/min), got ${speakingBlinks} (idle=${idleBlinks})`,
  )
})

test('computeStageView keeps top-aligned waist-up framing above dialogue card without shrinking or overflow', () => {
  const rigW = 1664
  const rigH = 2496

  // Split / full-height mode uses unzoomed default view.
  assert.deepEqual(computeStageView(767, 541, rigW, rigH, 1.0), { zoom: 1.0, x: 0, y: 0 })

  // Default 1280x800 stage mode (385px above latestCard out of 541px full stage).
  const stdRatio = 385 / 541
  const stdView = computeStageView(1240, 385, rigW, rigH, stdRatio)
  const baseScale = Math.min(1240 / rigW, 385 / rigH)
  const effScale = baseScale * stdView.zoom
  const topPx = 385 / 2 + stdView.y - (rigH / 2) * effScale
  const bottomRigV = (385 - topPx) / (rigH * effScale)
  assert.ok(Math.abs(stdView.zoom - 541 / 385) < 1e-3, `unexpected zoom: ${stdView.zoom}`)
  assert.ok(Math.abs(topPx) < 1e-6, `expected top headroom preserved (top=0), got ${topPx}`)
  assert.ok(bottomRigV > 0.68 && bottomRigV < 0.74, `expected waist/skirt-top framing, got v=${bottomRigV}`)
  // Rig coordinates derived from the framed layout still hit crown/cheeks accurately.
  const leftPx = 1240 / 2 - (rigW / 2) * effScale
  const crownClientX = leftPx + (rigW * 0.50) * effScale
  const crownClientY = topPx + (rigH * 0.13) * effScale
  const rx = (crownClientX - leftPx) / effScale
  const ry = (crownClientY - topPx) / effScale
  assert.equal(classifyRigZone(rx, ry, rigW, rigH), 'crown')

  // Short stage (980x640 + debug panel): zoom caps at 1.48 so upper body stays visible.
  const shortView = computeStageView(940, 137, rigW, rigH, 137 / 221)
  assert.ok(shortView.zoom <= 1.48 + 1e-6, `zoom exceeded cap: ${shortView.zoom}`)
  assert.ok(shortView.zoom >= 1.47, `expected capped zoom near 1.48, got ${shortView.zoom}`)

  // Narrow width-constrained stage never overflows horizontally.
  const narrowView = computeStageView(240, 385, rigW, rigH, stdRatio)
  const narrowScale = Math.min(240 / rigW, 385 / rigH) * narrowView.zoom
  assert.ok(rigW * narrowScale <= 240 + 1e-6, `horizontal overflow: ${rigW * narrowScale} > 240`)
})
