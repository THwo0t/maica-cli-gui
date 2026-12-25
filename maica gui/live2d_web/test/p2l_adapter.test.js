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

test('Neuro-style resting mouth shapes stay distinct while wave keeps mouth closed and settles cleanly', async () => {
  await withRealMonikaRig(async ({ rt, rig, paramIds, ranges, avatarMap, player }) => {
    assert.ok(!avatarMap.actions.wave.motions.some(m => m.toLowerCase() === 'talk'))

    const mouthIdx = paramIds.indexOf('ParamMouthOpenY')
    const paramOIdx = paramIds.indexOf('ParamO')
    const angleZIdx = paramIds.indexOf('ParamAngleZ')
    const bodyZIdx = paramIds.indexOf('ParamBodyAngleZ')
    assert.ok(mouthIdx >= 0 && paramOIdx >= 0 && angleZIdx >= 0 && bodyZIdx >= 0)

    const perf = new P2LPerformance(ranges)
    const dt = 1 / 60

    perf.setEmotion(avatarMap.emotions.neutral.parameters)
    for (let f = 0; f < 60; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
    }
    const neutralMouth = player.parameterValues()[mouthIdx]
    assert.ok(neutralMouth < 0.05, `neutral opened mouth unexpectedly: ${neutralMouth}`)

    perf.setEmotion(avatarMap.emotions.surprised.parameters)
    for (let f = 0; f < 75; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
    }
    const surprisedVals = player.parameterValues()
    assert.ok(
      surprisedVals[mouthIdx] >= 0.22 && surprisedVals[mouthIdx] <= 0.40,
      `surprised should hold small "o" opening (0.22..0.40), got ${surprisedVals[mouthIdx]}`,
    )
    assert.ok(surprisedVals[paramOIdx] > 0.5, `surprised should engage ParamO > 0.5, got ${surprisedVals[paramOIdx]}`)

    perf.setEmotion(avatarMap.emotions.happy.parameters)
    for (let f = 0; f < 75; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
    }
    const happyMouth = player.parameterValues()[mouthIdx]
    assert.ok(
      happyMouth >= 0.38 && happyMouth <= 0.56,
      `happy should hold open :D smile (0.38..0.56), got ${happyMouth}`,
    )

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
      assert.ok(vals[mouthIdx] < 0.05, `wave flapped mouth open at frame ${f}: ${vals[mouthIdx]}`)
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

test('speech lipSync hands off cleanly with happy resting mouth without double-adding', async () => {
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
    assert.ok(restingOpen >= 0.38 && restingOpen <= 0.56, `happy resting mouth unexpected: ${restingOpen}`)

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
    assert.ok(peakSpeaking <= 0.72, `speech double-added on top of happy resting mouth: peak=${peakSpeaking}`)
    assert.ok(speakingOpen >= 0.58 && speakingOpen <= 0.72, `speech did not track ~0.65: got ${speakingOpen}`)

    perf.setSpeaking(false)
    for (let f = 0; f < 90; f++) {
      perf.update(dt * 1000)
      perf.applyToPlayer(player)
      rt.p2l_update(rig, dt)
    }
    const recoveredOpen = player.parameterValues()[mouthIdx]
    assert.ok(
      recoveredOpen >= 0.38 && recoveredOpen <= 0.56,
      `happy resting mouth did not recover after speech stopped: got ${recoveredOpen}`,
    )
  })
})

test('Neuro-style saccade-and-hold eye darts and autonomous micro-expressions trigger, soften on hover, and yield', () => {
  const perf = new P2LPerformance(rangeFixture([
    'ParamAngleX', 'ParamAngleY', 'ParamAngleZ', 'ParamBodyAngleY', 'ParamBodyLean',
    'ParamEyeLOpen', 'ParamEyeROpen', 'ParamEyeBallX', 'ParamEyeBallY', 'ParamEyeBallForm',
    'ParamBrowLY', 'ParamBrowRY', 'ParamCheek', 'ParamMouthForm', 'ParamMouthOpenY',
    'ParamMouthX', 'ParamMouthCornerL', 'ParamMouthCornerR', 'ParamMouthPuckerWiden',
    'ParamA', 'ParamO',
  ]))
  perf.enableIdleLife(true)
  perf.setGazeEnabled(true)

  // Saccade-and-hold fires after the initial 2.4s hold and triggers blink assist on large jumps.
  let sawBlinkAssist = false
  let sawDart = false
  for (let i = 0; i < 65; i++) {
    perf.update(50) // up to 3.25s
    if (perf._blinkAssistElapsed >= 0)
      sawBlinkAssist = true
    if (Math.abs(perf.gazeCurrent.x) > 0.25)
      sawDart = true
  }
  assert.ok(sawDart, `expected brisk saccade eye dart > 0.25, got ${perf.gazeCurrent.x}`)
  assert.ok(sawBlinkAssist, 'expected blink assist on large saccade jump > 0.30')

  // Autonomous micro-expression triggers between 6s and 9s (we are at 3.25s).
  let sawMicro = false
  for (let i = 0; i < 120; i++) {
    perf.update(50) // up to 9.25s
    if (perf.activeMicro) {
      sawMicro = true
      break
    }
  }
  assert.ok(sawMicro && perf.activeMicro, 'expected autonomous micro-expression between 6s and 9s')

  // Advance near micro-expression peak and compare idle vs hover (0.45x) amplitude.
  for (let i = 0; i < 16; i++) perf.update(50)
  assert.ok(perf.activeMicro, 'micro-expression ended before peak check')
  const idleOffsets = perf._collectOffsets()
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
