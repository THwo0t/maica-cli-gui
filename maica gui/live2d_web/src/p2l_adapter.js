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
  'ParamMouthOpenY',
])

// Safe envelopes leaving headroom for built-in BREATH so combined emotion +
// eye-led gaze + idle + gesture never pushes the face into distorting extremes.
const BASE_SAFE_LIMITS = {
  ParamAngleX: [-15, 15],
  ParamAngleY: [-10, 10],
  ParamAngleZ: [-6.5, 6.5],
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
    offsets.ParamAngleZ = (5.2 * Math.max(0, sway) - 3.2 * Math.max(0, -sway)) + 1.0 * primary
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
    offsets.ParamO = 0.72 * (u < 0.72 ? bell(u / 0.72, 0.32) : 0)
    offsets.ParamMouthFunnel = 0.45 * (u < 0.72 ? bell(u / 0.72, 0.32) : 0)
    mouthAccent = u < 0.65 ? 0.34 * bell(u / 0.65, 0.32) : 0
  }
  else if (name === 'pout') {
    offsets.ParamAngleX = -6.5 * env
    offsets.ParamAngleZ = -4.5 * env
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
    offsets.ParamAngleZ = 3.8 * Math.sin(u * Math.PI * 2.0) * env
    offsets.ParamAngleY = -2.2 * Math.abs(bob) * env
    offsets.ParamCheek = 0.28 * env
    offsets.ParamMouthForm = 0.35 * env
    offsets.ParamA = 0.32 * env
    mouthAccent = 0.36 * env * (0.45 + 0.55 * bob * bob)
  }
  else if (name === 'sigh') {
    offsets.ParamAngleY = -4.5 * env
    offsets.ParamBodyAngleY = -2.0 * env
    offsets.ParamBodyLean = -1.2 * env
    offsets.ParamBrowLY = -0.22 * env
    offsets.ParamBrowRY = -0.22 * env
    offsets.ParamEyeLOpen = -0.22 * env
    offsets.ParamEyeROpen = -0.22 * env
    offsets.ParamU = 0.20 * env
    mouthAccent = 0
  }
  else if (name === 'blush_away') {
    offsets.ParamEyeBallX = -0.50 * bell(u, 0.38)
    offsets.ParamAngleX = -6.5 * env
    offsets.ParamAngleZ = -3.8 * env
    offsets.ParamAngleY = -2.2 * env
    offsets.ParamCheek = 0.45 * env
    offsets.ParamMouthPuckerWiden = -0.25 * env
  }
  else if (name === 'think') {
    offsets.ParamAngleX = 5.5 * env
    offsets.ParamAngleY = 3.2 * env
    offsets.ParamAngleZ = 4.2 * env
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
    offsets.ParamAngleZ = 4.5 * sway
    offsets.ParamBodyAngleZ = 3.0 * sway
    offsets.ParamBrowLY = 0.32 * env
    offsets.ParamBrowRY = 0.32 * env
    offsets.ParamMouthForm = 0.42 * env
    offsets.ParamCheek = 0.30 * env
    offsets.ParamA = 0.36 * env
    mouthAccent = u < 0.72 ? 0.40 * bell(u / 0.72, 0.38) : 0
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

// Neuro-sama inspired saccade-and-hold eye dart pattern: [nx, ny, holdSec].
// Calm holds keep idle eyes natural without triggering extra blinks (built-in WASM BLINK owns idle ~14/min).
const SACCADE_DART_PATTERN = [
  [0.0, 0.0, 2.8],
  [-0.38, 0.16, 1.9],
  [0.0, 0.0, 3.6],
  [0.36, -0.12, 1.8],
  [0.42, 0.24, 1.7],
  [0.0, 0.0, 4.0],
  [-0.30, -0.18, 2.0],
  [0.22, 0.28, 1.8],
]

// Extra natural blinks layered only while speaking (avoids double-blinking over mid-blink built-in eyes).
const SPEECH_BLINK_INTERVALS = [2.4, 3.1, 2.2, 3.4, 2.6]
const SPEECH_BLINK_DURATION_SEC = 0.14

// High-frequency autonomous micro-expressions (softened 0.45x on hover, cleared on speech/action).
const MICRO_EXPRESSION_INTERVALS = [6.5, 8.5, 7.2, 10.0, 8.0]
const MICRO_EXPRESSION_SPECS = [
  { name: 'curious_oh', durationSec: 2.1 },
  { name: 'soft_smirk', durationSec: 2.3 },
  { name: 'relaxed_breath', durationSec: 2.4 },
  { name: 'bright_sparkle', durationSec: 2.2 },
  { name: 'subtle_ponder', durationSec: 2.6 },
]

function microExpressionOffsets(name, elapsedSec, durationSec, scale = 1.0) {
  const u = clamp(elapsedSec / Math.max(1e-6, durationSec), 0, 1)
  const env = smoothstep(0, 0.16, u) * (1 - smoothstep(0.76, 1.0, u))
  const s = clamp(Number.isFinite(Number(scale)) ? Number(scale) : 1.0, 0, 1) * env
  const offsets = {}
  if (name === 'curious_oh') {
    offsets.ParamMouthPuckerWiden = -0.34 * s
    offsets.ParamMouthX = 0.14 * s
    offsets.ParamBrowLY = 0.28 * s
    offsets.ParamBrowRY = 0.18 * s
    offsets.ParamAngleZ = 2.2 * s
    offsets.ParamEyeBallForm = -0.18 * s
  }
  else if (name === 'soft_smirk') {
    offsets.ParamMouthCornerL = 0.36 * s
    offsets.ParamMouthCornerR = -0.10 * s
    offsets.ParamMouthX = 0.20 * s
    offsets.ParamMouthForm = 0.26 * s
    offsets.ParamBrowLY = 0.22 * s
    offsets.ParamBrowRY = -0.14 * s
    offsets.ParamAngleZ = 2.0 * s
    offsets.ParamCheek = 0.14 * s
  }
  else if (name === 'relaxed_breath') {
    offsets.ParamEyeLOpen = -0.14 * s
    offsets.ParamEyeROpen = -0.14 * s
    offsets.ParamAngleY = 1.2 * s
    offsets.ParamBodyAngleY = 0.9 * s
    offsets.ParamMouthForm = 0.12 * s
  }
  else if (name === 'bright_sparkle') {
    offsets.ParamMouthForm = 0.34 * s
    offsets.ParamMouthCornerL = 0.22 * s
    offsets.ParamMouthCornerR = 0.22 * s
    offsets.ParamCheek = 0.24 * s
    offsets.ParamEyeBallForm = 0.20 * s
    offsets.ParamBrowLY = 0.20 * s
    offsets.ParamBrowRY = 0.20 * s
    offsets.ParamAngleZ = -2.0 * s
  }
  else if (name === 'subtle_ponder') {
    offsets.ParamMouthX = 0.28 * s
    offsets.ParamMouthPuckerWiden = -0.30 * s
    offsets.ParamMouthForm = -0.12 * s
    offsets.ParamBrowLY = 0.20 * s
    offsets.ParamBrowRY = -0.20 * s
    offsets.ParamAngleX = 2.6 * s
    offsets.ParamAngleY = 1.6 * s
    offsets.ParamAngleZ = 2.2 * s
  }
  return offsets
}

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

function normalizeVisibleRatio(value) {
  const num = Number(value)
  if (!Number.isFinite(num) || num >= 0.999)
    return 1.0
  return clamp(num, 0.25, 1.0)
}

// Preserve Monika's visual scale and top headroom when the Live2D viewport is
// trimmed above the stage dialogue card (waist-up VN framing instead of shrinking).
export function computeStageView(viewWidth, viewHeight, rigWidth, rigHeight, visibleHeightRatio = 1.0) {
  const vw = Number(viewWidth)
  const vh = Number(viewHeight)
  const rw = Number(rigWidth)
  const rh = Number(rigHeight)
  const ratio = normalizeVisibleRatio(visibleHeightRatio)
  if (
    !Number.isFinite(vw) || !Number.isFinite(vh) || !Number.isFinite(rw) || !Number.isFinite(rh)
    || vw <= 0 || vh <= 0 || rw <= 0 || rh <= 0 || ratio >= 0.999
  ) {
    return { zoom: 1.0, x: 0, y: 0 }
  }
  const baseScale = Math.min(vw / rw, vh / rh)
  const virtualHeight = vh / ratio
  const desiredScale = Math.min(vw / rw, virtualHeight / rh)
  const zoom = clamp(desiredScale / Math.max(1e-6, baseScale), 1.0, 1.48)
  const scale = baseScale * zoom
  const y = Math.max(0, (rh * scale - vh) * 0.5)
  return { zoom, x: 0, y }
}

export function classifyRigZone(x, y, width = 1664, height = 2496) {
  const w = Number(width)
  const h = Number(height)
  const px = Number(x)
  const py = Number(y)
  if (!Number.isFinite(w) || !Number.isFinite(h) || w <= 0 || h <= 0 || !Number.isFinite(px) || !Number.isFinite(py))
    return 'none'
  const u = px / w
  const v = py / h
  if (u >= 0.36 && u <= 0.64 && v >= 0.07 && v <= 0.19)
    return 'crown'
  if (u >= 0.385 && u <= 0.482 && v >= 0.215 && v <= 0.278)
    return 'cheek_l'
  if (u >= 0.518 && u <= 0.615 && v >= 0.215 && v <= 0.278)
    return 'cheek_r'
  if (u >= 0.45 && u <= 0.55 && v >= 0.19 && v <= 0.265)
    return 'face_center'
  if (u >= 0.33 && u <= 0.67 && v >= 0.295 && v <= 0.66)
    return 'body'
  if (u >= 0.26 && u <= 0.92 && v >= 0.04 && v <= 0.66)
    return 'hair'
  return 'none'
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
    this._saccadeIndex = 0
    this._saccadeElapsed = 0
    this._saccadeEngaged = false
    this._speechBlinkSec = 0
    this._speechBlinkIndex = 0
    this._speechBlinkElapsed = -1
    this.activeMicro = null
    this._microQuietSec = 0
    this._microIndex = 0
    // v0.23.3 pure animation, expression & physics mouse interaction state
    this.pointerZone = 'none'
    this.pointerRig = null
    this.pointerPressed = false
    this._lastPointerTimeSec = null
    this._pointerIdleSec = 99
    this._dwellSec = 0
    this._headpatStroke = 0
    this.headpatLevel = 0
    this.headpatDir = 0
    this.nuzzleLevel = 0
    this.nuzzleSide = 0
    this.closeGazeLevel = 0
    this.activePoke = null
    this._pokeCombo = 0
    this._pokeComboCooldown = 0
    this.activeTap = null
    this.physicsWindTarget = { x: 0, y: 0 }
    this.physicsWindCurrent = { x: 0, y: 0 }
    this.simWindTarget = { x: 0, y: 0 }
    this.simWindCurrent = { x: 0, y: 0 }
    this._hadPhysicsWind = false
    this._hadSimWind = false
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
    this._saccadeIndex = 0
    this._saccadeElapsed = 0
    this._saccadeEngaged = false
    this.gazeTarget.x = Number.isFinite(nx) ? clamp(nx, -1, 1) : 0
    this.gazeTarget.y = Number.isFinite(ny) ? clamp(ny, -1, 1) : 0
  }

  clearPointerGaze() {
    this.pointerActive = false
    this._saccadeIndex = 0
    this._saccadeElapsed = 0
    this._saccadeEngaged = false
    this.gazeTarget.x = 0
    this.gazeTarget.y = 0
    this.clearPointerInteraction()
  }

  setPointerPosition(x, y, width = 1664, height = 2496, { pressed = false, dtSec } = {}) {
    const px = Number(x)
    const py = Number(y)
    if (!Number.isFinite(px) || !Number.isFinite(py))
      return 'none'
    const zone = classifyRigZone(px, py, width, height)
    const prev = this.pointerRig
    const prevZone = this.pointerZone
    let stepDt = Number(dtSec)
    if (!Number.isFinite(stepDt) || stepDt <= 0) {
      stepDt = this._lastPointerTimeSec !== null
        ? clamp(this.timeSec - this._lastPointerTimeSec, 0.008, 0.2)
        : 0.016
    }
    this._lastPointerTimeSec = this.timeSec
    this.pointerRig = { x: px, y: py }
    this.pointerZone = zone
    this.pointerPressed = Boolean(pressed)
    this._pointerIdleSec = 0

    if (zone !== prevZone)
      this._dwellSec = 0

    if (prev) {
      const dx = px - prev.x
      const dy = py - prev.y
      const step = Math.hypot(dx, dy)
      if (step > 60)
        this._dwellSec = 0
      // Ignore teleports and fast pass-through swipes so casual cursor moves never mis-trigger.
      if (step > 0 && step <= 360) {
        const speed = step / Math.max(0.008, stepDt)
        if (zone === 'crown' && speed <= 2600 && !this.speaking) {
          const strokeGain = Math.min(Math.abs(dx) + 0.35 * Math.abs(dy), 90) * (this.pointerPressed ? 1.35 : 1.0)
          this._headpatStroke = Math.min(420, this._headpatStroke + strokeGain)
          if (Math.abs(dx) > 0.5)
            this.headpatDir = blend(this.headpatDir, clamp(dx / 18, -1, 1), stepDt * 1000, 140)
          this.physicsWindTarget.x = clamp(dx * 0.0085, -0.34, 0.34)
          this.physicsWindTarget.y = clamp(dy * 0.003, -0.10, 0.10)
          if (this._headpatStroke >= 160) {
            this.activeMicro = null
            this._microQuietSec = 0
            if (this.activeGesture?.spontaneous)
              this.activeGesture = null
          }
        }
        else if (zone === 'hair' || zone === 'crown') {
          this.physicsWindTarget.x = clamp(this.physicsWindTarget.x * 0.35 + dx * 0.0095, -0.42, 0.42)
          this.physicsWindTarget.y = clamp(this.physicsWindTarget.y * 0.35 + dy * 0.004, -0.16, 0.16)
        }
        else if (zone === 'body') {
          this.simWindTarget.x = clamp(this.simWindTarget.x * 0.35 + dx * 12.0, -450, 450)
          this.simWindTarget.y = clamp(this.simWindTarget.y * 0.35 + dy * 6.0, -200, 200)
          this.physicsWindTarget.x = clamp(this.physicsWindTarget.x * 0.4 + dx * 0.0042, -0.22, 0.22)
          this.physicsWindTarget.y = clamp(this.physicsWindTarget.y * 0.4 + dy * 0.002, -0.08, 0.08)
        }
      }
    }
    return zone
  }

  handlePointerTap(x, y, width = 1664, height = 2496) {
    const zone = classifyRigZone(x, y, width, height)
    if (zone === 'none' || this.speaking)
      return zone
    this.quietSec = 0
    this.activeMicro = null
    this._microQuietSec = 0
    if (this.activeGesture?.spontaneous)
      this.activeGesture = null

    if (zone === 'cheek_l' || zone === 'cheek_r') {
      const side = zone === 'cheek_l' ? -1 : 1
      this._pokeCombo = this._pokeComboCooldown > 0 ? Math.min(3, this._pokeCombo + 1) : 1
      this._pokeComboCooldown = 3.2
      this.activePoke = {
        side,
        combo: this._pokeCombo,
        elapsedSec: 0,
        durationSec: 1.35,
      }
      this.activeTap = null
      this.physicsWindTarget.x = clamp(-side * 0.24, -0.42, 0.42)
      this.physicsWindTarget.y = 0
    }
    else if (zone === 'crown') {
      this.activeTap = { kind: 'crown', elapsedSec: 0, durationSec: 1.05 }
      this.physicsWindTarget.x = clamp(this.headpatDir >= 0 ? 0.16 : -0.16, -0.42, 0.42)
      this.physicsWindTarget.y = 0.06
    }
    else if (zone === 'face_center') {
      this.activeTap = { kind: 'nose', elapsedSec: 0, durationSec: 0.95 }
    }
    else if (zone === 'hair') {
      const dir = (Number(x) / Math.max(1, Number(width))) >= 0.5 ? 1 : -1
      this.activeTap = { kind: 'hair', dir, elapsedSec: 0, durationSec: 0.85 }
      this.physicsWindTarget.x = clamp(dir * 0.34, -0.42, 0.42)
      this.physicsWindTarget.y = -0.04
    }
    else if (zone === 'body') {
      this.triggerAction('wave', { scale: 0.72 })
      this.simWindTarget.x = 220
      this.physicsWindTarget.x = 0.16
    }
    return zone
  }

  clearPointerInteraction() {
    this.pointerZone = 'none'
    this.pointerRig = null
    this.pointerPressed = false
    this._lastPointerTimeSec = null
    this._dwellSec = 0
  }

  triggerAction(name, { scale = 1.0, spontaneous = false } = {}) {
    const action = String(name || '').trim().toLowerCase()
    const durationSec = PROCEDURAL_ACTION_DURATIONS[action]
    if (!durationSec)
      return false
    if (!spontaneous)
      this.quietSec = 0
    this.activeMicro = null
    this._microQuietSec = 0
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
    this.activeMicro = null
    this._microQuietSec = 0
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
      this._microQuietSec = 0
      this.activeMicro = null
      this.activePoke = null
      this.activeTap = null
      this._headpatStroke = 0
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

    // Saccade-and-hold eye darts when idle (paused during speech); built-in WASM BLINK owns calm idle blinks.
    let eyeTargetX = this.gazeTarget.x
    let eyeTargetY = this.gazeTarget.y
    let headTargetX = this.gazeTarget.x
    let headTargetY = this.gazeTarget.y
    if (!this.pointerActive && this.idleEnabled && !this.speaking) {
      let curDart = SACCADE_DART_PATTERN[this._saccadeIndex % SACCADE_DART_PATTERN.length]
      this._saccadeElapsed += dtSec
      while (this._saccadeElapsed >= curDart[2]) {
        this._saccadeElapsed -= curDart[2]
        this._saccadeIndex = (this._saccadeIndex + 1) % SACCADE_DART_PATTERN.length
        curDart = SACCADE_DART_PATTERN[this._saccadeIndex]
        this._saccadeEngaged = true
      }
      if (this._saccadeEngaged) {
        eyeTargetX = curDart[0]
        eyeTargetY = curDart[1]
        headTargetX = eyeTargetX * 0.38
        headTargetY = eyeTargetY * 0.38
      }
    }
    else if (this.speaking) {
      this._saccadeEngaged = false
    }

    // Extra natural speaking-cadence blinks (only while actively talking and eyes are currently open).
    if (this.speaking && this.mouthLevel() > 0.05) {
      this._speechBlinkSec += dtSec
      const nextBlinkInterval = SPEECH_BLINK_INTERVALS[this._speechBlinkIndex % SPEECH_BLINK_INTERVALS.length]
      if (this._speechBlinkSec >= nextBlinkInterval) {
        this._speechBlinkSec = 0
        this._speechBlinkIndex++
        if (this._speechBlinkElapsed < 0 && (this.lastValues.get('ParamEyeLOpen') ?? 1) > 0.55)
          this._speechBlinkElapsed = 0
      }
    }
    else {
      this._speechBlinkSec = 0
    }
    if (this._speechBlinkElapsed >= 0) {
      this._speechBlinkElapsed += dtSec
      if (this._speechBlinkElapsed >= SPEECH_BLINK_DURATION_SEC)
        this._speechBlinkElapsed = -1
    }
    const eyeTau = this.pointerActive ? 95 : (this._saccadeEngaged ? 55 : 340)
    const headTau = this.pointerActive ? 185 : (this._saccadeEngaged ? 230 : 440)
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

    if (this.activeMicro) {
      this.activeMicro.elapsedSec += dtSec
      if (this.activeMicro.elapsedSec >= this.activeMicro.durationSec)
        this.activeMicro = null
    }

    // v0.23.3 zoned intimate touch, dwell warmth, and bounded physics wind updates.
    this._pointerIdleSec += dtSec
    if (this.pointerZone !== 'none')
      this._dwellSec += dtSec
    else
      this._dwellSec = 0
    if (this._pokeComboCooldown > 0)
      this._pokeComboCooldown = Math.max(0, this._pokeComboCooldown - dtSec)

    const strokingCrown = this.pointerZone === 'crown' && this._headpatStroke >= 160 && this._pointerIdleSec < 0.35 && !this.speaking
    if (strokingCrown) {
      this.headpatLevel = blend(this.headpatLevel, 1, elapsed, 260)
    }
    else {
      this._headpatStroke *= Math.exp(-dtSec / 0.9)
      if (this._headpatStroke < 1)
        this._headpatStroke = 0
      this.headpatLevel = blend(this.headpatLevel, 0, elapsed, this.speaking ? 140 : 1850)
      if (this.headpatLevel < 0.002) {
        this.headpatLevel = 0
        this.headpatDir = 0
      }
      else {
        this.headpatDir = blend(this.headpatDir, 0, elapsed, 900)
      }
    }

    const cheekHover = (this.pointerZone === 'cheek_l' || this.pointerZone === 'cheek_r')
      && this._dwellSec >= 0.55
      && !this.speaking
      && !this.activePoke
    if (cheekHover) {
      this.nuzzleSide = this.pointerZone === 'cheek_l' ? -1 : 1
      this.nuzzleLevel = blend(this.nuzzleLevel, 1, elapsed, 380)
    }
    else {
      this.nuzzleLevel = blend(this.nuzzleLevel, 0, elapsed, this.speaking ? 120 : 700)
      if (this.nuzzleLevel < 0.002) {
        this.nuzzleLevel = 0
        this.nuzzleSide = 0
      }
    }

    const faceHover = this.pointerZone === 'face_center' && this._dwellSec >= 0.45 && !this.speaking
    if (faceHover) {
      this.closeGazeLevel = blend(this.closeGazeLevel, 1, elapsed, 420)
    }
    else {
      this.closeGazeLevel = blend(this.closeGazeLevel, 0, elapsed, this.speaking ? 120 : 650)
      if (this.closeGazeLevel < 0.002)
        this.closeGazeLevel = 0
    }

    if (this.activePoke) {
      this.activePoke.elapsedSec += dtSec
      if (this.activePoke.elapsedSec >= this.activePoke.durationSec)
        this.activePoke = null
    }
    if (this.activeTap) {
      this.activeTap.elapsedSec += dtSec
      if (this.activeTap.elapsedSec >= this.activeTap.durationSec)
        this.activeTap = null
    }

    const windDecay = Math.exp(-elapsed / 110)
    this.physicsWindTarget.x *= windDecay
    this.physicsWindTarget.y *= windDecay
    this.simWindTarget.x *= windDecay
    this.simWindTarget.y *= windDecay
    if (Math.abs(this.physicsWindTarget.x) < 0.002)
      this.physicsWindTarget.x = 0
    if (Math.abs(this.physicsWindTarget.y) < 0.002)
      this.physicsWindTarget.y = 0
    if (Math.abs(this.simWindTarget.x) < 1.0)
      this.simWindTarget.x = 0
    if (Math.abs(this.simWindTarget.y) < 1.0)
      this.simWindTarget.y = 0

    this.physicsWindCurrent.x = clamp(blend(this.physicsWindCurrent.x, this.physicsWindTarget.x, elapsed, 75), -0.42, 0.42)
    this.physicsWindCurrent.y = clamp(blend(this.physicsWindCurrent.y, this.physicsWindTarget.y, elapsed, 75), -0.16, 0.16)
    this.simWindCurrent.x = clamp(blend(this.simWindCurrent.x, this.simWindTarget.x, elapsed, 75), -450, 450)
    this.simWindCurrent.y = clamp(blend(this.simWindCurrent.y, this.simWindTarget.y, elapsed, 75), -200, 200)
    if (this.physicsWindTarget.x === 0 && Math.abs(this.physicsWindCurrent.x) < 0.002)
      this.physicsWindCurrent.x = 0
    if (this.physicsWindTarget.y === 0 && Math.abs(this.physicsWindCurrent.y) < 0.002)
      this.physicsWindCurrent.y = 0
    if (this.simWindTarget.x === 0 && Math.abs(this.simWindCurrent.x) < 1.0)
      this.simWindCurrent.x = 0
    if (this.simWindTarget.y === 0 && Math.abs(this.simWindCurrent.y) < 1.0)
      this.simWindCurrent.y = 0

    if (this.idleEnabled && !this.speaking && !this.activeGesture && !this.activePoke && !this.activeTap && this.headpatLevel < 0.1) {
      if (!this.activeMicro) {
        this._microQuietSec += dtSec
        const microInterval = MICRO_EXPRESSION_INTERVALS[this._microIndex % MICRO_EXPRESSION_INTERVALS.length]
        if (this._microQuietSec >= microInterval) {
          const spec = MICRO_EXPRESSION_SPECS[this._microIndex % MICRO_EXPRESSION_SPECS.length]
          this._microIndex++
          this._microQuietSec = 0
          this.activeMicro = {
            name: spec.name,
            elapsedSec: 0,
            durationSec: spec.durationSec,
          }
        }
      }
    }
    else {
      this._microQuietSec = 0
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

    if (this._speechBlinkElapsed >= 0) {
      const blinkDip = bell(this._speechBlinkElapsed / SPEECH_BLINK_DURATION_SEC, 0.42)
      add('ParamEyeLOpen', -0.95 * blinkDip)
      add('ParamEyeROpen', -0.95 * blinkDip)
    }

    if (this.activeMicro && !this.speaking && !this.activeGesture && !this.activePoke && !this.activeTap) {
      const microScale = (this.pointerActive || this.closeGazeLevel > 0.15) ? 0.45 : 1.0
      const mOffsets = microExpressionOffsets(
        this.activeMicro.name,
        this.activeMicro.elapsedSec,
        this.activeMicro.durationSec,
        microScale,
      )
      for (const [id, delta] of Object.entries(mOffsets))
        add(id, delta)
    }

    // Headpat: relaxed warm squint (preserves natural blinking), blush, closed content smile, gentle tilt.
    if (this.headpatLevel > 0.002) {
      const p = this.headpatLevel
      add('ParamEyeLOpen', -0.42 * p)
      add('ParamEyeROpen', -0.42 * p)
      add('ParamCheek', 0.56 * p)
      add('ParamMouthForm', 0.48 * p)
      add('ParamMouthCornerL', 0.26 * p)
      add('ParamMouthCornerR', 0.26 * p)
      add('ParamBrowLY', 0.16 * p)
      add('ParamBrowRY', 0.16 * p)
      add('ParamAngleY', -2.8 * p)
      add('ParamAngleZ', 2.6 * p * this.headpatDir)
      add('ParamBodyAngleY', -1.2 * p)
      add('ParamEyeBallForm', 0.16 * p)
    }

    // Cheek nuzzle when cursor lingers calmly near cheek.
    if (this.nuzzleLevel > 0.002 && this.nuzzleSide !== 0) {
      const n = this.nuzzleLevel
      const s = this.nuzzleSide
      add('ParamAngleZ', s * 2.4 * n)
      add('ParamAngleX', s * 2.2 * n)
      add('ParamAngleY', -1.2 * n)
      add('ParamCheek', 0.34 * n)
      add('ParamEyeLOpen', -0.14 * n)
      add('ParamEyeROpen', -0.14 * n)
      add('ParamMouthForm', 0.24 * n)
      add('ParamEyeBallForm', 0.14 * n)
    }

    // Close gaze warmth when hovering calmly near eyes / face center.
    if (this.closeGazeLevel > 0.002) {
      const g = this.closeGazeLevel
      add('ParamEyeBallForm', 0.20 * g)
      add('ParamCheek', 0.22 * g)
      add('ParamMouthForm', 0.16 * g)
      add('ParamBrowLY', 0.08 * g)
      add('ParamBrowRY', 0.08 * g)
    }

    // Directional cheek poke (pushes head away, glances back playfully, closed pout; combo boosts shyness).
    if (this.activePoke) {
      const u = clamp(this.activePoke.elapsedSec / Math.max(1e-6, this.activePoke.durationSec), 0, 1)
      const recoil = bell(u, 0.22)
      const env = smoothstep(0, 0.12, u) * (1 - smoothstep(0.68, 1.0, u))
      const side = this.activePoke.side
      const intensity = 1.0 + 0.22 * (this.activePoke.combo - 1)
      add('ParamAngleX', -side * 4.8 * recoil * intensity)
      add('ParamAngleZ', -side * 3.4 * recoil * intensity)
      add('ParamEyeBallX', side * 0.42 * env)
      add('ParamCheek', clamp(0.55 * intensity, 0, 0.95) * env)
      add('ParamMouthForm', -0.24 * env)
      add('ParamMouthPuckerWiden', -0.42 * env)
      add('ParamMouthX', -side * 0.24 * env)
      add('ParamBrowLY', (side < 0 ? -0.28 : 0.22) * env)
      add('ParamBrowRY', (side > 0 ? -0.28 : 0.22) * env)
    }

    // Brief non-clobbering taps on crown / face center (nose) / hair.
    if (this.activeTap) {
      const u = clamp(this.activeTap.elapsedSec / Math.max(1e-6, this.activeTap.durationSec), 0, 1)
      const env = smoothstep(0, 0.16, u) * (1 - smoothstep(0.68, 1.0, u))
      const recoil = bell(u, 0.26)
      if (this.activeTap.kind === 'crown') {
        add('ParamAngleY', -3.6 * recoil)
        add('ParamBodyAngleY', -1.0 * recoil)
        add('ParamEyeLOpen', -0.34 * env)
        add('ParamEyeROpen', -0.34 * env)
        add('ParamCheek', 0.42 * env)
        add('ParamMouthForm', 0.44 * env)
      }
      else if (this.activeTap.kind === 'nose') {
        add('ParamAngleY', 2.2 * recoil)
        add('ParamEyeLOpen', -0.28 * recoil)
        add('ParamEyeROpen', -0.28 * recoil)
        add('ParamCheek', 0.48 * env)
        add('ParamBrowLY', 0.24 * recoil)
        add('ParamBrowRY', 0.24 * recoil)
        add('ParamMouthForm', 0.24 * env)
        add('ParamMouthPuckerWiden', -0.24 * env)
      }
      else if (this.activeTap.kind === 'hair') {
        const dir = this.activeTap.dir || 1
        add('ParamAngleZ', dir * 2.2 * recoil)
        add('ParamEyeBallX', dir * 0.28 * env)
        add('ParamBrowLY', 0.14 * env)
        add('ParamBrowRY', 0.14 * env)
        add('ParamMouthForm', 0.16 * env)
      }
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
      add('ParamAngleY', 1.60 * Math.sin(t * 3.1) * speechLevel)
      add('ParamAngleZ', 1.30 * Math.sin(t * 2.2 + 0.6) * speechLevel)
      add('ParamBrowLY', 0.14 * accent)
      add('ParamBrowRY', 0.14 * accent)
      add('ParamEyeBallForm', 0.16 * accent)
      // Livelier 5-vowel shading + subtle pucker/widen cadence.
      const wA = 0.5 + 0.5 * Math.sin(t * 2.7 + 0.5)
      const wE = 0.5 + 0.5 * Math.sin(t * 3.4 + 1.9)
      const wO = 0.5 + 0.5 * Math.sin(t * 2.3 + 3.1)
      const wI = 0.5 + 0.5 * Math.sin(t * 4.1 + 0.2)
      const wU = 0.5 + 0.5 * Math.sin(t * 1.9 + 4.4)
      const wSum = Math.max(1e-4, wA + wE + wO + wI + wU)
      const scale = 0.46 * speechLevel / wSum
      add('ParamA', wA * scale)
      add('ParamE', wE * scale)
      add('ParamO', wO * scale)
      add('ParamI', wI * scale)
      add('ParamU', wU * scale)
      add('ParamMouthPuckerWiden', ((-0.26 * (wO + wU) + 0.14 * (wI + wE)) / wSum) * speechLevel)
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

    // Speech vs resting mouth handoff:
    // - While speaking or fading out mouthWeight, zero base ParamMouthOpenY so lipSync() owns the mouth without double-adding.
    // - While silent, release lipSync(0) and drive resting emotion + gesture/micro-expression ParamMouthOpenY via base layer.
    const speechActive = this.speaking || this.mouthWeight > 0.001
    const gestureMouth = !speechActive && this._gestureMouthAccent > 0.001 ? this._gestureMouthAccent : 0
    if (speechActive) {
      const mouthMeta = this.parameters.get('ParamMouthOpenY')
      if (mouthMeta) {
        baseTargets.set('ParamMouthOpenY', { ...mouthMeta, value: mouthMeta.defaultValue })
      }
      const level = this.mouthLevel()
      player.lipSync?.(clamp(level, 0, 1))
      this._hadMouthActive = true
    }
    else {
      if (gestureMouth > 0) {
        const mouthMeta = this.parameters.get('ParamMouthOpenY')
        if (mouthMeta) {
          const existing = baseTargets.get('ParamMouthOpenY')
          const nextVal = (existing ? existing.value : mouthMeta.defaultValue) + gestureMouth
          baseTargets.set('ParamMouthOpenY', { ...mouthMeta, value: clamp(nextVal, mouthMeta.minimum, mouthMeta.maximum) })
        }
      }
      if (this._hadMouthActive) {
        player.lipSync?.(0)
        this._hadMouthActive = false
      }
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

    // Drive native PSD2Live hair/ribbon physics wind and cloth sim wind; reset to (0, 0) cleanly when idle.
    const physActive = this.physicsWindCurrent.x !== 0 || this.physicsWindCurrent.y !== 0
    if (typeof rt?.p2l_physics_wind === 'function' && (physActive || this._hadPhysicsWind)) {
      rt.p2l_physics_wind(player.rig, physActive ? this.physicsWindCurrent.x : 0, physActive ? this.physicsWindCurrent.y : 0)
      this._hadPhysicsWind = physActive
    }
    const simActive = this.simWindCurrent.x !== 0 || this.simWindCurrent.y !== 0
    if (typeof rt?.p2l_sim_wind === 'function' && (simActive || this._hadSimWind)) {
      rt.p2l_sim_wind(player.rig, simActive ? this.simWindCurrent.x : 0, simActive ? this.simWindCurrent.y : 0)
      this._hadSimWind = simActive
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

  let stageVisibleRatio = normalizeVisibleRatio(state.stageVisibleRatio)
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

  function applyStageView() {
    const rect = canvas.getBoundingClientRect()
    const vw = rect.width || window.innerWidth
    const vh = rect.height || window.innerHeight
    player.view = computeStageView(vw, vh, player.width, player.height, stageVisibleRatio)
  }

  function fitModel() {
    if (disposed)
      return
    resizeCanvasBacking()
    applyStageView()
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
    const [rx, ry] = player.toRig(event.clientX, event.clientY)
    performance.setPointerPosition(rx, ry, player.width, player.height, { pressed: true })
    performance.handlePointerTap(rx, ry, player.width, player.height)
  }

  const onPointerUp = () => {
    performance.pointerPressed = false
  }

  const onPointerCancel = () => {
    performance.clearPointerGaze()
  }

  const onPointerMove = (event) => {
    const [rx, ry] = player.toRig(event.clientX, event.clientY)
    performance.setPointerPosition(rx, ry, player.width, player.height, { pressed: (event.buttons & 1) === 1 })
    if (state.eyeTracking) {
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
  }

  const onPointerLeave = () => {
    performance.clearPointerGaze()
  }

  canvas.addEventListener('pointerdown', onPointerDown)
  canvas.addEventListener('pointerup', onPointerUp)
  canvas.addEventListener('pointercancel', onPointerCancel)
  canvas.addEventListener('pointermove', onPointerMove)
  canvas.addEventListener('pointerleave', onPointerLeave)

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
    else if (kind === 'refresh') {
      if (payload && payload.stageVisibleRatio !== undefined)
        stageVisibleRatio = normalizeVisibleRatio(payload.stageVisibleRatio)
      fitModel()
    }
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
    canvas.removeEventListener('pointerup', onPointerUp)
    canvas.removeEventListener('pointercancel', onPointerCancel)
    canvas.removeEventListener('pointermove', onPointerMove)
    canvas.removeEventListener('pointerleave', onPointerLeave)
    player.dispose()
  }

  resizeCanvasBacking()
  applyStageView()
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
