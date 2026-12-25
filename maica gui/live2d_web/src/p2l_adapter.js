import { P2LPlayer } from './p2l.js'

const BLINK = 1
const BREATH = 2

// Base-layer parameters written via p2l_set_parameter so BLINK and BREATH
// compose naturally on top instead of freezing when an emotion or gesture plays.
const BASE_PARAMETERS = new Set([
  'ParamAngleX',
  'ParamAngleY',
  'ParamAngleZ',
  'ParamBodyAngleX',
  'ParamBodyAngleY',
  'ParamBodyAngleZ',
  'ParamBodyLean',
  'ParamEyeLOpen',
  'ParamEyeROpen',
  'ParamEyeBallX',
  'ParamEyeBallY',
])

// Safe envelopes leaving headroom for built-in BREATH so combined emotion +
// eye-led gaze + idle + gesture never pushes the face into distorting extremes.
const BASE_SAFE_LIMITS = {
  ParamAngleX: [-15, 15],
  ParamAngleY: [-10, 10],
  ParamAngleZ: [-9, 9],
  ParamBodyAngleX: [-5.5, 5.5],
  ParamBodyAngleY: [-4.0, 4.0],
  ParamEyeBallX: [-0.78, 0.78],
  ParamEyeBallY: [-0.62, 0.62],
}

const clamp = (value, low, high) => Math.max(low, Math.min(high, value))
const TANH_GAIN = Math.tanh(1.15)
const softCurve = value => Math.tanh(clamp(value, -1, 1) * 1.15) / TANH_GAIN
const blend = (current, target, elapsed, tau) => current + (target - current) * (1 - Math.exp(-elapsed / tau))
const smoothstep = (edge0, edge1, x) => {
  const t = clamp((x - edge0) / Math.max(1e-6, edge1 - edge0), 0, 1)
  return t * t * (3 - 2 * t)
}
const bell = (u, peak = 0.35) => {
  const t = clamp(u, 0, 1)
  if (t <= peak)
    return Math.sin((t / Math.max(1e-6, peak)) * (Math.PI * 0.5))
  return Math.cos(((t - peak) / Math.max(1e-6, 1 - peak)) * (Math.PI * 0.5))
}

function proceduralGestureOffsets(name, elapsedSec, durationSec, scale = 1.0) {
  const u = clamp(elapsedSec / Math.max(1e-6, durationSec), 0, 1)
  const env = smoothstep(0, 0.14, u) * (1 - smoothstep(0.76, 1.0, u))
  const s = clamp(Number.isFinite(Number(scale)) ? Number(scale) : 1.0, 0, 1)
  const offsets = {}
  let mouthAccent = 0

  if (name === 'nod') {
    const dip1 = bell(u / 0.52, 0.42) * (u <= 0.56 ? 1 : 0)
    const dip2 = u >= 0.38 ? bell((u - 0.38) / 0.56, 0.42) * 0.44 : 0
    offsets.ParamAngleY = -8.0 * Math.max(dip1, dip2)
    offsets.ParamBodyAngleY = -1.6 * Math.max(dip1, dip2)
    offsets.ParamMouthForm = 0.25 * env
    offsets.ParamCheek = 0.12 * env
  }
  else if (name === 'wave') {
    // Cheerful head tilt & body sway with zero mouth opening.
    const sway = Math.sin(u * Math.PI * 2.0) * env
    const primary = bell(u, 0.28)
    offsets.ParamAngleZ = (7.0 * Math.max(0, sway) - 4.0 * Math.max(0, -sway)) + 1.5 * primary
    offsets.ParamBodyAngleZ = 3.5 * Math.max(0, sway) - 2.0 * Math.max(0, -sway)
    offsets.ParamAngleY = 3.0 * env
    offsets.ParamAngleX = 2.5 * Math.sin(u * Math.PI * 1.5) * env
    offsets.ParamBrowLY = 0.22 * env
    offsets.ParamBrowRY = 0.22 * env
    offsets.ParamMouthForm = 0.30 * env
    offsets.ParamCheek = 0.18 * env
  }
  else if (name === 'surprise') {
    const recoil = bell(u, 0.22)
    offsets.ParamAngleY = 5.5 * recoil
    offsets.ParamBodyAngleY = 2.5 * recoil
    offsets.ParamBodyLean = -2.0 * recoil
    offsets.ParamBrowLY = 0.45 * recoil
    offsets.ParamBrowRY = 0.45 * recoil
    offsets.ParamO = 0.35 * (u < 0.72 ? bell(u / 0.72, 0.32) : 0)
    mouthAccent = u < 0.65 ? 0.22 * bell(u / 0.65, 0.34) : 0
  }
  else if (name === 'pout') {
    offsets.ParamAngleX = -6.5 * env
    offsets.ParamAngleZ = -6.0 * env
    offsets.ParamBodyAngleZ = -2.5 * env
    offsets.ParamBrowLY = -0.28 * env
    offsets.ParamBrowRY = -0.28 * env
    offsets.ParamMouthForm = -0.25 * env
    offsets.ParamMouthPuckerWiden = -0.45 * env
    offsets.ParamCheek = 0.28 * env
  }
  else if (name === 'chuckle') {
    const bob = Math.sin(u * Math.PI * 2.5)
    offsets.ParamEyeLOpen = -0.52 * env
    offsets.ParamEyeROpen = -0.52 * env
    offsets.ParamAngleZ = 4.2 * Math.sin(u * Math.PI * 2.0) * env
    offsets.ParamAngleY = -2.2 * Math.abs(bob) * env
    offsets.ParamCheek = 0.28 * env
    offsets.ParamMouthForm = 0.35 * env
    offsets.ParamA = 0.25 * env
    mouthAccent = 0.24 * env * (0.45 + 0.55 * bob * bob)
  }
  else if (name === 'sigh') {
    offsets.ParamAngleY = -4.5 * env
    offsets.ParamBodyAngleY = -2.0 * env
    offsets.ParamBodyLean = -1.2 * env
    offsets.ParamBrowLY = -0.22 * env
    offsets.ParamBrowRY = -0.22 * env
    offsets.ParamEyeLOpen = -0.22 * env
    offsets.ParamEyeROpen = -0.22 * env
    offsets.ParamU = 0.25 * env
    mouthAccent = u < 0.65 ? 0.14 * bell(u / 0.65, 0.35) : 0
  }
  else if (name === 'blush_away') {
    offsets.ParamEyeBallX = -0.50 * bell(u, 0.38)
    offsets.ParamAngleX = -6.5 * env
    offsets.ParamAngleZ = -4.5 * env
    offsets.ParamAngleY = -2.2 * env
    offsets.ParamCheek = 0.45 * env
    offsets.ParamMouthPuckerWiden = -0.25 * env
  }
  else if (name === 'think') {
    offsets.ParamAngleX = 5.5 * env
    offsets.ParamAngleY = 3.2 * env
    offsets.ParamAngleZ = 5.5 * env
    offsets.ParamBrowLY = 0.25 * env
    offsets.ParamBrowRY = -0.22 * env
    offsets.ParamEyeBallX = 0.34 * env
    offsets.ParamEyeBallY = 0.26 * env
    offsets.ParamMouthPuckerWiden = -0.28 * env
    offsets.ParamMouthForm = -0.10 * env
  }
  else if (name === 'cheer') {
    const sway = Math.sin(u * Math.PI * 2.0) * env
    offsets.ParamAngleY = 5.0 * env
    offsets.ParamBodyAngleY = 3.2 * env
    offsets.ParamAngleZ = 5.5 * sway
    offsets.ParamBodyAngleZ = 3.0 * sway
    offsets.ParamBrowLY = 0.32 * env
    offsets.ParamBrowRY = 0.32 * env
    offsets.ParamMouthForm = 0.42 * env
    offsets.ParamCheek = 0.30 * env
    offsets.ParamA = 0.30 * env
    mouthAccent = u < 0.72 ? 0.26 * bell(u / 0.72, 0.38) : 0
  }

  if (s !== 1.0) {
    for (const key of Object.keys(offsets))
      offsets[key] *= s
    mouthAccent *= s
  }

  return { offsets, mouthAccent }
}

const PROCEDURAL_ACTION_DURATIONS = {
  nod: 0.95,
  wave: 1.35,
  surprise: 0.85,
  pout: 1.25,
  chuckle: 1.20,
  sigh: 1.45,
  blush_away: 1.55,
  think: 1.40,
  cheer: 1.30,
}

const IDLE_HABIT_INTERVALS = [26, 33, 29, 36]
const IDLE_HABIT_SEQUENCE = ['sigh', 'think', 'chuckle', 'blush_away']
const EMOTION_ACCENT_ACTIONS = {
  happy: 'chuckle',
  shy: 'blush_away',
  thinking: 'think',
  sad: 'sigh',
  concerned: 'sigh',
  surprised: 'surprise',
  playful: 'chuckle',
}

function stemName(value) {
  return String(value || '')
    .split(/[\\/]/)
    .pop()
    .replace(/\.exp3\.json$/i, '')
    .replace(/\.json$/i, '')
    .trim()
    .toLowerCase()
}

export function normalizeHitArea(raw) {
  const value = String(raw || '').trim()
  if (!value)
    return ''
  const lower = value.toLowerCase()
  if (lower === 'hitareahead' || lower === 'head')
    return 'Head'
  if (lower === 'hitareabody' || lower === 'body')
    return 'Body'
  return value.replace(/^HitArea/i, '')
}

export function matchP2LExpression(ids = [], names = [], candidates = []) {
  for (const candidate of candidates) {
    const key = stemName(candidate)
    if (!key)
      continue
    for (let i = 0; i < ids.length; i++) {
      if (stemName(ids[i]) === key || stemName(names[i]) === key)
        return ids[i]
    }
  }
  return null
}

export function matchP2LClip(ids = [], groups = [], names = [], candidates = []) {
  for (const candidate of candidates) {
    const key = String(candidate || '').trim().toLowerCase()
    if (!key)
      continue
    for (let i = 0; i < ids.length; i++) {
      if (String(groups[i] || '').trim().toLowerCase() === key)
        return ids[i]
    }
    for (let i = 0; i < ids.length; i++) {
      if (String(names[i] || '').trim().toLowerCase() === key)
        return ids[i]
    }
    for (let i = 0; i < ids.length; i++) {
      if (String(ids[i] || '').trim().toLowerCase() === key)
        return ids[i]
    }
  }
  return null
}

export async function loadBinary(url) {
  try {
    const response = await fetch(url)
    if (response.ok || (response.status === 0 && response.type !== 'error'))
      return await response.arrayBuffer()
  }
  catch {
    // QtWebEngine may reject fetch() on file:// URLs; fall back to XMLHttpRequest.
  }
  return await new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('GET', url, true)
    xhr.responseType = 'arraybuffer'
    xhr.onload = () => {
      if ((xhr.status === 200 || xhr.status === 0) && xhr.response)
        resolve(xhr.response)
      else
        reject(new Error(`Failed to load local asset (${xhr.status}): ${url}`))
    }
    xhr.onerror = () => reject(new Error(`Failed to load local asset: ${url}`))
    xhr.send()
  })
}

export class P2LPerformance {
  constructor(parameterRanges = []) {
    this.parameters = new Map()
    parameterRanges.forEach((entry, index) => {
      if (!entry?.id)
        return
      this.parameters.set(entry.id, {
        index,
        minimum: Number.isFinite(Number(entry.min)) ? Number(entry.min) : -1,
        maximum: Number.isFinite(Number(entry.max)) ? Number(entry.max) : 1,
        defaultValue: Number.isFinite(Number(entry.default)) ? Number(entry.default) : 0,
      })
    })
    this.mouthIds = ['ParamMouthOpenY', 'PARAM_MOUTH_OPEN_Y'].filter(id => this.parameters.has(id))
    this.face = new Map()
    this.lastValues = new Map()
    this._touchedBaseParams = new Set()
    this.speaking = false
    this.mouthTarget = 0
    this.mouthCurrent = 0
    this.mouthWeight = 0
    this.attackMs = 60
    this.releaseMs = 120
    this._hadMouthActive = false
    this.timeSec = 0
    this.idleEnabled = false
    this.gazeEnabled = false
    this.pointerActive = false
    this.gazeTarget = { x: 0, y: 0 }
    this.gazeCurrent = { x: 0, y: 0 }
    this.headGazeCurrent = { x: 0, y: 0 }
    this.activeGesture = null
    this._gestureMouthAccent = 0
    this.quietSec = 0
    this._habitIndex = 0
  }

  enableIdleLife(enabled) {
    this.idleEnabled = Boolean(enabled)
  }

  setGazeEnabled(enabled) {
    this.gazeEnabled = Boolean(enabled)
    if (!this.gazeEnabled) {
      this.pointerActive = false
      this.gazeTarget = { x: 0, y: 0 }
    }
  }

  setPointerGaze(x, y) {
    const nx = Number(x)
    const ny = Number(y)
    this.pointerActive = true
    this.quietSec = 0
    if (this.activeGesture?.spontaneous)
      this.activeGesture = null
    this.gazeTarget.x = Number.isFinite(nx) ? clamp(nx, -1, 1) : 0
    this.gazeTarget.y = Number.isFinite(ny) ? clamp(ny, -1, 1) : 0
  }

  clearPointerGaze() {
    this.pointerActive = false
    this.gazeTarget.x = 0
    this.gazeTarget.y = 0
  }

  triggerAction(name, { scale = 1.0, spontaneous = false } = {}) {
    const action = String(name || '').trim().toLowerCase()
    const durationSec = PROCEDURAL_ACTION_DURATIONS[action]
    if (!durationSec)
      return false
    if (!spontaneous)
      this.quietSec = 0
    this.activeGesture = {
      name: action,
      elapsedSec: 0,
      durationSec,
      scale: clamp(Number.isFinite(Number(scale)) ? Number(scale) : 1.0, 0, 1),
      spontaneous: Boolean(spontaneous),
    }
    return true
  }

  setEmotion(values = {}) {
    this.quietSec = 0
    for (const entry of this.face.values())
      entry.targetWeight = 0
    for (const [id, value] of Object.entries(values || {})) {
      const parameter = this.parameters.get(id)
      const numeric = Number(value)
      if (!parameter || !Number.isFinite(numeric))
        continue
      const previous = this.face.get(id)
      this.face.set(id, {
        ...parameter,
        value: previous?.value ?? this.lastValues.get(id) ?? parameter.defaultValue,
        targetValue: clamp(numeric, parameter.minimum, parameter.maximum),
        weight: previous?.weight ?? 0,
        targetWeight: 1,
      })
    }
  }

  setSpeaking(value) {
    this.speaking = Boolean(value)
    if (this.speaking) {
      this.quietSec = 0
      if (this.activeGesture?.spontaneous)
        this.activeGesture = null
    }
    else {
      this.mouthTarget = 0
    }
  }

  setMouth(value) {
    const numeric = Number(value)
    this.mouthTarget = Number.isFinite(numeric) ? clamp(numeric, 0, 1) : 0
  }

  update(elapsedMs) {
    const elapsed = clamp(Number(elapsedMs) || 0, 0, 50)
    const dtSec = elapsed / 1000
    this.timeSec += dtSec

    for (const [id, entry] of this.face) {
      entry.value = blend(entry.value, entry.targetValue, elapsed, 160)
      entry.weight = blend(entry.weight, entry.targetWeight, elapsed, 120)
      if (!entry.targetWeight && entry.weight < 0.001)
        this.face.delete(id)
    }

    const target = this.speaking ? this.mouthTarget : 0
    const tau = target > this.mouthCurrent ? this.attackMs : this.releaseMs
    this.mouthCurrent = blend(this.mouthCurrent, target, elapsed, Math.max(10, tau))
    this.mouthWeight = blend(this.mouthWeight, this.speaking ? 1 : 0, elapsed, Math.max(10, this.releaseMs))

    // Smooth eye-led gaze return + gentle organic micro-glances when pointer is idle.
    let eyeTargetX = this.gazeTarget.x
    let eyeTargetY = this.gazeTarget.y
    let headTargetX = this.gazeTarget.x
    let headTargetY = this.gazeTarget.y
    if (!this.pointerActive && this.idleEnabled) {
      const t = this.timeSec
      const glanceWave = Math.pow(Math.max(0, Math.sin(t * 0.53)), 3) * (Math.sin(t * 0.19) >= 0 ? 1 : -1)
      const glanceY = Math.pow(Math.max(0, Math.sin(t * 0.41 + 1.1)), 4) * 0.65
      eyeTargetX = clamp(glanceWave * 0.11, -0.12, 0.12)
      eyeTargetY = clamp(glanceY * 0.08, -0.10, 0.10)
      headTargetX = eyeTargetX * 0.35
      headTargetY = eyeTargetY * 0.35
    }
    const eyeTau = this.pointerActive ? 95 : 340
    const headTau = this.pointerActive ? 185 : 440
    this.gazeCurrent.x = blend(this.gazeCurrent.x, eyeTargetX, elapsed, eyeTau)
    this.gazeCurrent.y = blend(this.gazeCurrent.y, eyeTargetY, elapsed, eyeTau)
    this.headGazeCurrent.x = blend(this.headGazeCurrent.x, headTargetX, elapsed, headTau)
    this.headGazeCurrent.y = blend(this.headGazeCurrent.y, headTargetY, elapsed, headTau)

    this._gestureMouthAccent = 0
    if (this.activeGesture) {
      this.activeGesture.elapsedSec += dtSec
      if (this.activeGesture.elapsedSec >= this.activeGesture.durationSec)
        this.activeGesture = null
    }

    if (this.idleEnabled && !this.speaking && !this.activeGesture && !this.pointerActive) {
      this.quietSec += dtSec
      const nextInterval = IDLE_HABIT_INTERVALS[this._habitIndex % IDLE_HABIT_INTERVALS.length]
      if (this.quietSec >= nextInterval) {
        const habit = IDLE_HABIT_SEQUENCE[this._habitIndex % IDLE_HABIT_SEQUENCE.length]
        this._habitIndex++
        this.quietSec = 0
        this.triggerAction(habit, { scale: 0.65, spontaneous: true })
      }
    }
    else {
      this.quietSec = 0
    }
  }

  mouthLevel() {
    return this.mouthWeight > 0.001 ? clamp(this.mouthCurrent * this.mouthWeight, 0, 1) : 0
  }

  _collectOffsets() {
    const offsets = new Map()
    const add = (id, delta) => {
      if (!delta || !this.parameters.has(id))
        return
      offsets.set(id, (offsets.get(id) || 0) + delta)
    }

    if (this.gazeEnabled) {
      const ex = softCurve(this.gazeCurrent.x)
      const ey = softCurve(this.gazeCurrent.y)
      const hx = softCurve(this.headGazeCurrent.x)
      const hy = softCurve(this.headGazeCurrent.y)
      add('ParamEyeBallX', 0.72 * ex)
      add('ParamEyeBallY', 0.56 * ey)
      add('ParamAngleX', 11.5 * hx)
      add('ParamAngleY', 7.8 * hy)
      add('ParamAngleZ', -2.8 * hx * hy)
      add('ParamBodyAngleX', 3.4 * hx)
      add('ParamBodyAngleY', 1.6 * hy)
    }

    if (this.idleEnabled) {
      const t = this.timeSec
      add('ParamAngleX', 0.55 * Math.sin(t * 0.47))
      add('ParamAngleY', 0.40 * Math.sin(t * 0.61 + 0.4))
      add('ParamAngleZ', 0.45 * Math.sin(t * 0.39 + 1.2))
      add('ParamBodyAngleX', 0.35 * Math.sin(t * 0.41 + 0.2))
      add('ParamBodyAngleZ', 0.85 * Math.sin(t * 0.36 + 0.9) + 0.20 * Math.cos(t * 0.71))
      add('ParamBodyLean', 0.45 * Math.sin(t * 0.55 + 0.3))
      if (!this.speaking)
        add('ParamMouthForm', 0.045 * Math.sin(t * 0.62 + 0.3))
    }

    let gestureMouthAccent = 0
    if (this.activeGesture) {
      const { offsets: gOffsets, mouthAccent } = proceduralGestureOffsets(
        this.activeGesture.name,
        this.activeGesture.elapsedSec,
        this.activeGesture.durationSec,
        this.activeGesture.scale,
      )
      for (const [id, delta] of Object.entries(gOffsets))
        add(id, delta)
      gestureMouthAccent = mouthAccent
    }

    const speechLevel = this.mouthLevel()
    if (this.speaking && speechLevel > 0.05) {
      const t = this.timeSec
      const accent = speechLevel * (0.55 + 0.45 * Math.sin(t * 5.2))
      add('ParamAngleY', 1.30 * Math.sin(t * 3.1) * speechLevel)
      add('ParamBrowLY', 0.08 * accent)
      add('ParamBrowRY', 0.08 * accent)
      // Gentle 5-vowel shading normalized to stay <= ~0.42 total.
      const wA = 0.5 + 0.5 * Math.sin(t * 2.7 + 0.5)
      const wE = 0.5 + 0.5 * Math.sin(t * 3.4 + 1.9)
      const wO = 0.5 + 0.5 * Math.sin(t * 2.3 + 3.1)
      const wI = 0.5 + 0.5 * Math.sin(t * 4.1 + 0.2)
      const wU = 0.5 + 0.5 * Math.sin(t * 1.9 + 4.4)
      const wSum = Math.max(1e-4, wA + wE + wO + wI + wU)
      const scale = 0.42 * speechLevel / wSum
      add('ParamA', wA * scale)
      add('ParamE', wE * scale)
      add('ParamO', wO * scale)
      add('ParamI', wI * scale)
      add('ParamU', wU * scale)
    }

    this._gestureMouthAccent = gestureMouthAccent
    return offsets
  }

  applyToPlayer(player) {
    if (!player)
      return
    const rt = player.rt
    const hasOverrides = typeof rt?.p2l_set_parameter_override === 'function'
    if (typeof rt?.p2l_clear_parameter_overrides === 'function')
      rt.p2l_clear_parameter_overrides(player.rig)

    const offsets = this._collectOffsets()
    const baseTargets = new Map()
    const overrideTargets = new Map()

    for (const [id, entry] of this.face) {
      if (BASE_PARAMETERS.has(id)) {
        const blended = entry.defaultValue + (entry.value - entry.defaultValue) * entry.weight
        baseTargets.set(id, { ...entry, value: blended })
      }
      else {
        overrideTargets.set(id, { ...entry, value: entry.value, weight: entry.weight })
      }
    }

    for (const [id, delta] of offsets) {
      const meta = this.parameters.get(id)
      if (!meta)
        continue
      if (BASE_PARAMETERS.has(id)) {
        const existing = baseTargets.get(id)
        const nextVal = (existing ? existing.value : meta.defaultValue) + delta
        baseTargets.set(id, { ...meta, value: clamp(nextVal, meta.minimum, meta.maximum) })
      }
      else {
        const existing = overrideTargets.get(id)
        if (existing) {
          const eff = existing.defaultValue + (existing.value - existing.defaultValue) * existing.weight
          overrideTargets.set(id, {
            ...meta,
            value: clamp(eff + delta, meta.minimum, meta.maximum),
            weight: Math.max(existing.weight, clamp(Math.abs(delta) > 1e-4 ? 1 : 0, 0, 1)),
          })
        }
        else {
          overrideTargets.set(id, {
            ...meta,
            value: clamp(meta.defaultValue + delta, meta.minimum, meta.maximum),
            weight: 1,
          })
        }
      }
    }

    const writeBase = (id, entry, value) => {
      const safe = BASE_SAFE_LIMITS[id]
      const low = safe ? Math.max(entry.minimum, safe[0]) : entry.minimum
      const high = safe ? Math.min(entry.maximum, safe[1]) : entry.maximum
      const clamped = clamp(value, low, high)
      if (typeof player.setParameter === 'function')
        player.setParameter(id, clamped)
      else if (typeof rt?.p2l_set_parameter === 'function')
        rt.p2l_set_parameter(player.rig, entry.index, clamped)
    }

    // Release previously driven base parameters cleanly back to defaultValue.
    for (const id of [...this._touchedBaseParams]) {
      if (!baseTargets.has(id)) {
        const meta = this.parameters.get(id)
        if (meta)
          writeBase(id, meta, meta.defaultValue)
        this._touchedBaseParams.delete(id)
      }
    }
    for (const [id, entry] of baseTargets) {
      writeBase(id, entry, entry.value)
      this._touchedBaseParams.add(id)
    }

    for (const [id, entry] of overrideTargets) {
      if (hasOverrides)
        rt.p2l_set_parameter_override(player.rig, entry.index, entry.value, entry.weight)
      else
        player.setParameter?.(id, entry.defaultValue + (entry.value - entry.defaultValue) * entry.weight)
    }

    const speechActive = this.mouthWeight > 0.001
    const gestureMouth = !this.speaking && this._gestureMouthAccent > 0.001 ? this._gestureMouthAccent : 0
    const active = speechActive || gestureMouth > 0.001
    if (active || this._hadMouthActive) {
      const level = speechActive ? Math.max(this.mouthLevel(), gestureMouth) : gestureMouth
      player.lipSync?.(active ? clamp(level, 0, 1) : 0)
      this._hadMouthActive = active
    }
  }

  captureValues(player) {
    const values = player?.parameterValues?.() || []
    for (const [id, entry] of this.parameters) {
      if (entry.index < values.length)
        this.lastValues.set(id, values[entry.index])
    }
  }

  capabilities() {
    return {
      parameters: [...this.parameters].map(([id, entry]) => ({ id, ...entry })),
      mouthParameters: this.mouthIds,
    }
  }
}

export async function createP2LSession({ canvas, state, bridge, onStatus, onFail }) {
  onStatus?.('model.loading')
  document.body.style.background = state.transparent ? 'transparent' : '#2a1d28'

  const [wasmBytes, rigBytes] = await Promise.all([
    loadBinary(state.wasmUrl),
    loadBinary(state.modelUrl),
  ])
  const { instance } = await WebAssembly.instantiate(wasmBytes, {})
  const player = await P2LPlayer.fromBytes(canvas, instance.exports, new Uint8Array(rigBytes))

  if (player.advancedFeatures)
    player.setAdvanced(player.advancedFeatures)

  // Keep BLINK and BREATH authoritative; leave built-in LOOK disabled so its
  // hardcoded ±30° corner head roll / ±30° X / ±20° Y gains never distort the face.
  const baseFlags = BLINK | BREATH
  player.behaviors(baseFlags)

  const performance = new P2LPerformance(player.parameterRanges())
  performance.attackMs = Math.max(10, Number(state.mouthAttackMs) || 60)
  performance.releaseMs = Math.max(10, Number(state.mouthReleaseMs) || 120)
  performance.enableIdleLife(true)
  performance.setGazeEnabled(Boolean(state.eyeTracking))

  const renderFps = Math.max(15, Math.min(120, Number(state.renderFps) || 60))
  const minFrameMs = 1000 / renderFps

  let currentEmotion = String(state.emotion || 'neutral').toLowerCase()
  let activeActionClip = null
  let visible = state.visible !== false
  let disposed = false
  let rafId = 0
  let lastRenderTime = 0
  let frameCount = 0

  player.view = { zoom: 1.0, x: 0, y: 0 }

  function resizeCanvasBacking() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const width = Math.max(1, Math.round(window.innerWidth * dpr))
    const height = Math.max(1, Math.round(window.innerHeight * dpr))
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width
      canvas.height = height
    }
  }

  function fitModel() {
    if (disposed)
      return
    resizeCanvasBacking()
    player.layout()
    if (!rafId)
      player.draw()
  }

  let hasInitializedEmotion = false

  function applyEmotion(value) {
    const prevEmotion = currentEmotion
    currentEmotion = String(value || 'neutral').toLowerCase()
    const mapping = state?.avatarMapping?.emotions || {}
    const rule = mapping[currentEmotion] || mapping.neutral || { expressions: [], parameters: {} }
    performance.setEmotion(rule.parameters || {})
    let matchedId = matchP2LExpression(player.expressions, player.expressionNames, rule.expressions || [])
    if (!matchedId && currentEmotion !== 'neutral')
      matchedId = matchP2LExpression(player.expressions, player.expressionNames, mapping.neutral?.expressions || [])
    player.expression(matchedId || null)
    if (
      hasInitializedEmotion
      && currentEmotion !== prevEmotion
      && !performance.speaking
      && !performance.activeGesture
    ) {
      const accentAction = EMOTION_ACCENT_ACTIONS[currentEmotion]
      if (accentAction)
        performance.triggerAction(accentAction, { scale: 0.75 })
    }
    hasInitializedEmotion = true
  }

  function applyAction(value) {
    const action = String(value || '').toLowerCase()
    if (performance.triggerAction(action))
      return
    const rule = state?.avatarMapping?.actions?.[action]
    if (!rule)
      return
    const matchedId = matchP2LClip(player.clips, player.clipGroups, player.clipNames, rule.motions || [])
    if (matchedId) {
      activeActionClip = matchedId
      player.play(matchedId)
      return
    }
    applyEmotion(rule.fallback_emotion || currentEmotion)
  }

  function reportCapabilities() {
    if (!bridge || disposed)
      return
    const capabilities = performance.capabilities()
    const layout = player.layout()
    const motionLabels = []
    for (let i = 0; i < player.clips.length; i++) {
      const label = player.clipGroups[i] || player.clipNames[i] || player.clips[i]
      if (label && !motionLabels.includes(label))
        motionLabels.push(label)
    }
    bridge.rendererCapabilities(JSON.stringify({
      ...capabilities,
      parameters: capabilities.parameters.map(entry => ({
        ...entry,
        value: performance.lastValues.get(entry.id) ?? entry.defaultValue,
      })),
      expressions: player.expressionNames.length ? player.expressionNames : player.expressions,
      motions: motionLabels,
      physics: true,
      frames: frameCount,
      modelBounds: {
        width: player.width * layout.scale,
        height: player.height * layout.scale,
        x: layout.left,
        y: layout.top,
      },
      visible: visible && !document.hidden,
      format: 'p2lrt',
    }))
  }

  function stopLoop() {
    if (rafId) {
      cancelAnimationFrame(rafId)
      rafId = 0
    }
  }

  function tick(now) {
    rafId = 0
    if (disposed || !visible || document.hidden)
      return
    if (!lastRenderTime)
      lastRenderTime = now
    const elapsed = now - lastRenderTime
    if (elapsed >= minFrameMs * 0.85) {
      lastRenderTime = now
      try {
        performance.update(elapsed)
        performance.applyToPlayer(player)
        player.update(Math.min(elapsed / 1000, 0.1))
        if (activeActionClip && player.rt?.p2l_clip_finished?.(player.rig)) {
          activeActionClip = null
          player.play(null)
        }
        player.draw()
        frameCount++
        performance.captureValues(player)
      }
      catch (error) {
        onFail?.(error)
        return
      }
    }
    rafId = requestAnimationFrame(tick)
  }

  function startLoop() {
    if (disposed || rafId || !visible || document.hidden)
      return
    lastRenderTime = 0
    rafId = requestAnimationFrame(tick)
  }

  function updateVisibility(nextVisible) {
    if (typeof nextVisible === 'boolean')
      visible = nextVisible
    if (visible && !document.hidden)
      startLoop()
    else
      stopLoop()
  }

  const onPointerDown = (event) => {
    const hit = normalizeHitArea(player.hitTest(event.clientX, event.clientY))
    if (hit && bridge)
      bridge.hitArea(hit)
  }

  const onPointerMove = (event) => {
    const layout = player.layout()
    const rect = layout.rect || canvas.getBoundingClientRect()
    const eyeX = layout.left + (player.width * 0.5) * layout.scale
    const eyeY = layout.top + (player.height * 0.22) * layout.scale
    const radiusX = Math.max(160, rect.width * 0.60)
    const radiusY = Math.max(160, rect.height * 0.50)
    const nx = clamp((event.clientX - rect.left - eyeX) / radiusX, -1, 1)
    const ny = clamp((eyeY - (event.clientY - rect.top)) / radiusY, -1, 1)
    performance.setPointerGaze(nx, ny)
  }

  const onPointerLeave = () => {
    performance.clearPointerGaze()
  }

  canvas.addEventListener('pointerdown', onPointerDown)
  if (state.eyeTracking) {
    canvas.addEventListener('pointermove', onPointerMove)
    canvas.addEventListener('pointerleave', onPointerLeave)
  }

  function handleCommand(kind, payload = {}) {
    if (disposed)
      return
    if (kind === 'mouth')
      performance.setMouth(payload.value)
    else if (kind === 'speaking')
      performance.setSpeaking(payload.value)
    else if (kind === 'emotion')
      applyEmotion(payload.value)
    else if (kind === 'action')
      applyAction(payload.value)
    else if (kind === 'refresh')
      fitModel()
    else if (kind === 'visible')
      updateVisibility(Boolean(payload.value))
    else if (kind === 'inspect')
      reportCapabilities()
  }

  function dispose() {
    if (disposed)
      return
    disposed = true
    stopLoop()
    canvas.removeEventListener('pointerdown', onPointerDown)
    if (state.eyeTracking) {
      canvas.removeEventListener('pointermove', onPointerMove)
      canvas.removeEventListener('pointerleave', onPointerLeave)
    }
    player.dispose()
  }

  resizeCanvasBacking()
  performance.setSpeaking(Boolean(state.speaking))
  performance.setMouth(Math.max(0, Math.min(1, Number(state.mouthOpen) || 0)))
  applyEmotion(currentEmotion)
  performance.update(16)
  performance.applyToPlayer(player)
  player.update(0.016)
  player.draw()
  performance.captureValues(player)
  frameCount++

  onStatus?.('model.loaded')
  updateVisibility(visible)
  reportCapabilities()

  return { handleCommand, fitModel, updateVisibility, reportCapabilities, dispose }
}
