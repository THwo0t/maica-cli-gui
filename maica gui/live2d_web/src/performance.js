const clamp = (value, low, high) => Math.max(low, Math.min(high, value))
const blend = (current, target, elapsed, tau) => current + (target - current) * (1 - Math.exp(-elapsed / tau))

// Cubism's getParameterIndex invents indices for missing IDs. Only real IDs count.
export function parameterBank(core) {
  const parameters = core.getModel().parameters
  return new Map(Array.from(parameters.ids).map((id, index) => [id, {
    index,
    minimum: parameters.minimumValues[index],
    maximum: parameters.maximumValues[index],
    defaultValue: parameters.defaultValues[index],
  }]))
}

export class ModelPerformance {
  constructor(core, lipSyncIds = []) {
    this.core = core
    this.parameters = parameterBank(core)
    this.mouthIds = [...new Set(lipSyncIds)].filter(id => this.parameters.has(id))
    if (!this.mouthIds.length) {
      this.mouthIds = ['ParamMouthOpenY', 'PARAM_MOUTH_OPEN_Y'].filter(id => this.parameters.has(id))
    }
    this.face = new Map()
    this.lastValues = new Map()
    this.speaking = false
    this.mouthTarget = 0
    this.mouthCurrent = 0
    this.mouthWeight = 0
    this.attackMs = 60
    this.releaseMs = 120
  }

  setEmotion(values = {}) {
    for (const entry of this.face.values())
      entry.targetWeight = 0
    for (const [id, value] of Object.entries(values)) {
      const parameter = this.parameters.get(id)
      if (!parameter || !Number.isFinite(Number(value)))
        continue
      const previous = this.face.get(id)
      this.face.set(id, {
        ...parameter,
        value: previous?.value ?? this.core.getParameterValueByIndex(parameter.index),
        targetValue: clamp(Number(value), parameter.minimum, parameter.maximum),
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
    this.mouthTarget = Number.isFinite(Number(value)) ? clamp(Number(value), 0, 1) : 0
  }

  update(elapsedMs) {
    this.updatePose(elapsedMs)
    this.updateMouth(elapsedMs)
    this.captureValues()
  }

  updateMouth(elapsedMs) {
    const elapsed = clamp(Number(elapsedMs) || 0, 0, 50)
    const target = this.speaking ? this.mouthTarget : 0
    const tau = target > this.mouthCurrent ? this.attackMs : this.releaseMs
    this.mouthCurrent = blend(this.mouthCurrent, target, elapsed, Math.max(10, tau))
    this.mouthWeight = blend(this.mouthWeight, this.speaking ? 1 : 0, elapsed, this.releaseMs)
    if (this.mouthWeight > 0.001) {
      for (const id of this.mouthIds) {
        const parameter = this.parameters.get(id)
        const closed = clamp(0, parameter.minimum, parameter.maximum)
        const value = closed + this.mouthCurrent * (parameter.maximum - closed)
        this.core.setParameterValueByIndex(parameter.index, value, this.mouthWeight)
      }
    }
  }

  updatePose(elapsedMs) {
    const elapsed = clamp(Number(elapsedMs) || 0, 0, 50)
    for (const [id, entry] of this.face) {
      entry.value = blend(entry.value, entry.targetValue, elapsed, 100)
      entry.weight = blend(entry.weight, entry.targetWeight, elapsed, 100)
      if (!entry.targetWeight && entry.weight < 0.001) {
        this.face.delete(id)
        continue
      }
      this.core.setParameterValueByIndex(entry.index, entry.value, entry.weight)
    }
  }

  captureValues() {
    // The SDK restores saved parameters after drawing. Inspect the displayed pose,
    // including physics/blink/breath values, before that restoration happens.
    for (const [id, parameter] of this.parameters)
      this.lastValues.set(id, this.core.getParameterValueByIndex(parameter.index))
  }

  capabilities() {
    return {
      parameters: [...this.parameters].map(([id, entry]) => ({ id, ...entry })),
      mouthParameters: this.mouthIds,
    }
  }
}

export function attachRelativeBlink(internal) {
  const blink = internal.eyeBlink
  const core = internal.coreModel
  if (!blink || typeof core?.multiplyParameterValueById !== 'function')
    return () => {}
  const original = blink.updateParameters
  // The SDK blinks after expressions. Multiply the authored eye opening instead
  // of replacing it, so a wink remains closed while the other eye can blink.
  const model = Object.create(core)
  model.setParameterValueById = (id, value, weight = 1) => core.multiplyParameterValueById(id, value, weight)
  function updateBlink(_model, elapsed) {
    return original.call(this, model, elapsed)
  }
  blink.updateParameters = updateBlink
  return () => {
    if (blink.updateParameters === updateBlink)
      blink.updateParameters = original
  }
}

// Cubism 4's public natural-movement extension point precedes physics evaluation.
// Pose belongs there; audio mouth overrides and diagnostics belong before draw.
export function attachPerformance(internal, controller, onFrame = () => {}) {
  const detachBlink = attachRelativeBlink(internal)
  const natural = internal.updateNaturalMovements
  let elapsed = 0
  function updateNatural(dt, now) {
    elapsed = dt
    natural.call(this, dt, now)
    controller.updatePose(dt)
  }
  function beforeDraw() {
    controller.updateMouth(elapsed)
    controller.captureValues()
    onFrame()
  }
  internal.updateNaturalMovements = updateNatural
  internal.on('beforeModelUpdate', beforeDraw)
  return () => {
    detachBlink()
    internal.off('beforeModelUpdate', beforeDraw)
    if (internal.updateNaturalMovements === updateNatural)
      internal.updateNaturalMovements = natural
  }
}

export function expressionMatch(entries, candidates = []) {
  const name = value => String(value).split(/[\\/]/).pop().replace(/\.exp3\.json$/i, '').toLowerCase()
  for (const candidate of candidates) {
    const found = entries.find(entry => name(entry.name) === name(candidate))
    if (found)
      return found
  }
  return null
}
