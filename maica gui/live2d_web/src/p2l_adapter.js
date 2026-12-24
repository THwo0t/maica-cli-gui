import { P2LPlayer } from './p2l.js'

const BLINK = 1
const BREATH = 2
const LOOK = 4

const clamp = (value, low, high) => Math.max(low, Math.min(high, value))
const blend = (current, target, elapsed, tau) => current + (target - current) * (1 - Math.exp(-elapsed / tau))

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
    this.speaking = false
    this.mouthTarget = 0
    this.mouthCurrent = 0
    this.mouthWeight = 0
    this.attackMs = 60
    this.releaseMs = 120
    this._hadMouthActive = false
  }

  setEmotion(values = {}) {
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
    if (!this.speaking)
      this.mouthTarget = 0
  }

  setMouth(value) {
    const numeric = Number(value)
    this.mouthTarget = Number.isFinite(numeric) ? clamp(numeric, 0, 1) : 0
  }

  update(elapsedMs) {
    const elapsed = clamp(Number(elapsedMs) || 0, 0, 50)
    for (const [id, entry] of this.face) {
      entry.value = blend(entry.value, entry.targetValue, elapsed, 100)
      entry.weight = blend(entry.weight, entry.targetWeight, elapsed, 100)
      if (!entry.targetWeight && entry.weight < 0.001)
        this.face.delete(id)
    }
    const target = this.speaking ? this.mouthTarget : 0
    const tau = target > this.mouthCurrent ? this.attackMs : this.releaseMs
    this.mouthCurrent = blend(this.mouthCurrent, target, elapsed, Math.max(10, tau))
    this.mouthWeight = blend(this.mouthWeight, this.speaking ? 1 : 0, elapsed, Math.max(10, this.releaseMs))
  }

  mouthLevel() {
    return this.mouthWeight > 0.001 ? clamp(this.mouthCurrent * this.mouthWeight, 0, 1) : 0
  }

  applyToPlayer(player) {
    if (!player)
      return
    const rt = player.rt
    const hasOverrides = typeof rt?.p2l_set_parameter_override === 'function'
    if (typeof rt?.p2l_clear_parameter_overrides === 'function')
      rt.p2l_clear_parameter_overrides(player.rig)
    for (const [id, entry] of this.face) {
      if (hasOverrides)
        rt.p2l_set_parameter_override(player.rig, entry.index, entry.value, entry.weight)
      else
        player.setParameter?.(id, entry.defaultValue + (entry.value - entry.defaultValue) * entry.weight)
    }
    const active = this.mouthWeight > 0.001
    if (active || this._hadMouthActive) {
      player.lipSync?.(active ? this.mouthLevel() : 0)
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

  const baseFlags = BLINK | BREATH | (state.eyeTracking ? LOOK : 0)
  player.behaviors(baseFlags)

  const idleClipId = matchP2LClip(player.clips, player.clipGroups, player.clipNames, ['Idle'])
  if (idleClipId)
    player.play(idleClipId)

  const performance = new P2LPerformance(player.parameterRanges())
  performance.attackMs = Math.max(10, Number(state.mouthAttackMs) || 60)
  performance.releaseMs = Math.max(10, Number(state.mouthReleaseMs) || 120)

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

  function applyEmotion(value) {
    currentEmotion = String(value || 'neutral').toLowerCase()
    const mapping = state?.avatarMapping?.emotions || {}
    const rule = mapping[currentEmotion] || mapping.neutral || { expressions: [], parameters: {} }
    performance.setEmotion(rule.parameters || {})
    let matchedId = matchP2LExpression(player.expressions, player.expressionNames, rule.expressions || [])
    if (!matchedId && currentEmotion !== 'neutral')
      matchedId = matchP2LExpression(player.expressions, player.expressionNames, mapping.neutral?.expressions || [])
    player.expression(matchedId || null)
  }

  function applyAction(value) {
    const action = String(value || '').toLowerCase()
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
        if (activeActionClip && activeActionClip !== idleClipId && player.rt?.p2l_clip_finished?.(player.rig)) {
          activeActionClip = null
          if (idleClipId)
            player.play(idleClipId)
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
    const rect = canvas.getBoundingClientRect()
    const w = Math.max(1, rect.width)
    const h = Math.max(1, rect.height)
    const nx = clamp(((event.clientX - rect.left) / w) * 2 - 1, -1, 1)
    const ny = clamp(1 - ((event.clientY - rect.top) / h) * 2, -1, 1)
    player.lookAt(nx, ny)
  }

  const onPointerLeave = () => {
    player.lookAt(0, 0)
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
