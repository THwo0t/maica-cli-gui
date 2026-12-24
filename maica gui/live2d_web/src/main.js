import * as PIXI from 'pixi.js'
import { ModelPerformance, attachPerformance, expressionMatch } from './performance.js'
import { createP2LSession } from './p2l_adapter.js'

window.PIXI = PIXI

const canvas = document.getElementById('app')
let app = null
let bridge = null
let model = null
let state = null
let p2lSession = null
let modelNaturalWidth = 1
let modelNaturalHeight = 1
let currentEmotion = 'neutral'
let performanceController = null
let speaking = false
let mouthTarget = 0
let emotionGeneration = 0
let visible = true
let resizePending = false
let frameCount = 0
let ready = false
const pendingCommands = []

function reportCapabilities() {
  if (p2lSession) {
    p2lSession.reportCapabilities()
    return
  }
  if (!bridge || !performanceController)
    return
  const core = model.internalModel.coreModel
  const capabilities = performanceController.capabilities()
  bridge.rendererCapabilities(JSON.stringify({
    ...capabilities,
    parameters: capabilities.parameters.map(entry => ({
      ...entry, value: performanceController.lastValues.get(entry.id) ?? core.getParameterValueByIndex(entry.index),
    })),
    expressions: availableExpressionNames().map(entry => entry.name),
    motions: Object.keys(model.internalModel.motionManager.definitions || {}),
    physics: Boolean(model.internalModel.physics),
    frames: frameCount,
    modelBounds: { width: model.width, height: model.height, x: model.x, y: model.y },
    visible: visible && !document.hidden,
  }))
}

function status(value) {
  if (bridge)
    bridge.rendererStatus(String(value))
}

function fail(error) {
  const message = error instanceof Error ? error.message : String(error || 'Live2D renderer failed')
  if (bridge)
    bridge.rendererError(message.slice(0, 500))
}

function loadScript(url) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = url
    script.onload = resolve
    script.onerror = () => reject(new Error('Cubism Core could not be loaded'))
    document.head.appendChild(script)
  })
}

function fitModel() {
  if (p2lSession) {
    p2lSession.fitModel()
    return
  }
  if (!model || !app)
    return
  app.resize()
  const width = Math.max(1, window.innerWidth)
  const height = Math.max(1, window.innerHeight)
  const scale = Math.min(width / modelNaturalWidth, height / modelNaturalHeight) * 0.92
  model.scale.set(scale)
  model.anchor.set(0.5, 0.5)
  model.position.set(width / 2, height / 2 + modelNaturalHeight * scale * 0.04)
}

function availableExpressionNames() {
  const definitions = model?.internalModel?.motionManager?.expressionManager?.definitions
  if (!Array.isArray(definitions))
    return []
  return definitions.map((item, index) => ({
    index,
    name: String(item?.Name || item?.name || item?.File || ''),
  }))
}

async function applyEmotion(value) {
  const generation = ++emotionGeneration
  currentEmotion = String(value || 'neutral').toLowerCase()
  const mapping = state?.avatarMapping?.emotions || {}
  const rule = mapping[currentEmotion] || mapping.neutral || { expressions: [], parameters: {} }
  performanceController?.setEmotion(rule.parameters || {})
  const manager = model?.internalModel?.motionManager?.expressionManager
  if (manager) {
    manager.reserveExpressionIndex = -1
    manager.currentExpression = manager.defaultExpression
    manager.stopAllExpressions()
    manager.resetExpression()
  }
  const available = availableExpressionNames()
  const found = expressionMatch(available, rule.expressions)
    || expressionMatch(available, mapping.neutral?.expressions)
  if (found) {
    try {
      // Load without starting; a slower old request must not overwrite a new face.
      await manager?.loadExpression(found.index)
      if (generation !== emotionGeneration)
        return
      await model?.expression(found.index)
    }
    catch {
      // Missing or malformed expressions fall back to model-neutral rendering.
    }
  }
}

async function applyAction(value) {
  const action = String(value || '').toLowerCase()
  const rule = state?.avatarMapping?.actions?.[action]
  if (!rule)
    return
  const definitions = model?.internalModel?.motionManager?.definitions || {}
  const groups = Object.keys(definitions)
  for (const candidate of rule.motions || []) {
    const group = groups.find((name) => name.toLowerCase() === String(candidate).toLowerCase())
    if (!group)
      continue
    try {
      if (await model?.motion(group, undefined, 3))
        return
    }
    catch {
      // Try the next configured motion group.
    }
  }
  await applyEmotion(rule.fallback_emotion || currentEmotion)
}

function updateVisibility() {
  if (p2lSession) {
    p2lSession.updateVisibility(visible)
    return
  }
  if (!app)
    return
  if (visible && !document.hidden)
    app.start()
  else
    app.stop()
}

function handleCommand(raw) {
  let command
  try {
    command = JSON.parse(raw)
  }
  catch {
    return
  }
  const kind = String(command?.kind || '')
  const payload = command?.payload || {}
  if (!ready) {
    if (kind === 'visible')
      visible = Boolean(payload.value)
    pendingCommands.push(raw)
    return
  }
  if (p2lSession) {
    if (kind === 'visible')
      visible = Boolean(payload.value)
    p2lSession.handleCommand(kind, payload)
    return
  }
  if (kind === 'mouth') {
    mouthTarget = Math.max(0, Math.min(1, Number(payload.value) || 0))
    performanceController?.setMouth(mouthTarget)
  }
  else if (kind === 'speaking') {
    speaking = Boolean(payload.value)
    if (!speaking)
      mouthTarget = 0
    performanceController?.setSpeaking(speaking)
  }
  else if (kind === 'emotion')
    applyEmotion(payload.value).catch(fail)
  else if (kind === 'action')
    applyAction(payload.value).catch(fail)
  else if (kind === 'refresh')
    fitModel()
  else if (kind === 'visible') {
    visible = Boolean(payload.value)
    updateVisibility()
  }
  else if (kind === 'inspect')
    reportCapabilities()
}

function drainPendingCommands() {
  ready = true
  while (pendingCommands.length) {
    handleCommand(pendingCommands.shift())
  }
}

async function start(initialState) {
  state = initialState
  visible = state.visible !== false
  if (String(state?.modelFormat || '').toLowerCase() === 'p2lrt') {
    p2lSession = await createP2LSession({
      canvas,
      state: { ...state, visible },
      bridge,
      onStatus: status,
      onFail: fail,
    })
    drainPendingCommands()
    return
  }
  status('core.loading')
  await loadScript(state.coreUrl)
  if (!window.Live2DCubismCore)
    throw new Error('Cubism Core loaded without Live2DCubismCore')
  const { Live2DModel } = await import('pixi-live2d-display/cubism4')
  Live2DModel.registerTicker(PIXI.Ticker)
  status('model.loading')
  document.body.style.background = state.transparent ? 'transparent' : '#2a1d28'
  app = new PIXI.Application({
    view: canvas,
    resizeTo: window,
    autoStart: true,
    antialias: true,
    backgroundAlpha: 0,
    resolution: Math.min(window.devicePixelRatio || 1, 2),
    autoDensity: true,
  })
  app.ticker.maxFPS = Math.max(15, Math.min(120, Number(state.renderFps) || 60))
  model = await Live2DModel.from(state.modelUrl, { autoInteract: false })
  modelNaturalWidth = Math.max(1, model.width)
  modelNaturalHeight = Math.max(1, model.height)
  app.stage.addChild(model)
  performanceController = new ModelPerformance(model.internalModel.coreModel, model.internalModel.lipSyncIds)
  performanceController.attackMs = Math.max(10, Number(state.mouthAttackMs) || 60)
  performanceController.releaseMs = Math.max(10, Number(state.mouthReleaseMs) || 120)
  attachPerformance(model.internalModel, performanceController, () => frameCount++)
  model.on('hit', (areas) => {
    if (bridge && Array.isArray(areas) && areas.length)
      bridge.hitArea(String(areas[0]))
  })
  canvas.addEventListener('pointerdown', (event) => {
    const rect = canvas.getBoundingClientRect()
    model?.tap(event.clientX - rect.left, event.clientY - rect.top)
  })
  if (state.eyeTracking) {
    canvas.addEventListener('pointermove', (event) => {
      const rect = canvas.getBoundingClientRect()
      model?.focus(event.clientX - rect.left, event.clientY - rect.top)
    })
  }
  fitModel()
  speaking = Boolean(state.speaking)
  mouthTarget = Math.max(0, Math.min(1, Number(state.mouthOpen) || 0))
  performanceController.setSpeaking(speaking)
  performanceController.setMouth(mouthTarget)
  currentEmotion = String(state.emotion || 'neutral')
  await applyEmotion(currentEmotion)
  status('model.loaded')
  updateVisibility()
  drainPendingCommands()
  reportCapabilities()
}

window.addEventListener('resize', () => {
  if (resizePending)
    return
  resizePending = true
  requestAnimationFrame(() => { resizePending = false; fitModel() })
})
document.addEventListener('visibilitychange', updateVisibility)
window.addEventListener('error', (event) => fail(event.error || event.message))
window.addEventListener('unhandledrejection', (event) => fail(event.reason))

if (!window.qt?.webChannelTransport || !window.QWebChannel) {
  console.error('QWebChannel transport is unavailable')
}
else {
  new window.QWebChannel(window.qt.webChannelTransport, (channel) => {
    bridge = channel.objects.maicaAvatar
    bridge.command.connect(handleCommand)
    bridge.initialState((raw) => {
      try {
        start(JSON.parse(raw)).catch(fail)
      }
      catch (error) {
        fail(error)
      }
    })
    status('bridge.ready')
  })
}
