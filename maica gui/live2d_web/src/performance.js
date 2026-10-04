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
        this.lastValues.set(id, this.core.getParameterValueByIndex(parameter.index))
      }
    }
    for (const [id, entry] of this.face) {
      entry.value = blend(entry.value, entry.targetValue, elapsed, 100)
      entry.weight = blend(entry.weight, entry.targetWeight, elapsed, 100)
      if (!entry.targetWeight && entry.weight < 0.001) {
        this.face.delete(id)
        continue
      }
      this.core.setParameterValueByIndex(entry.index, entry.value, entry.weight)
      this.lastValues.set(id, this.core.getParameterValueByIndex(entry.index))
    }
  }

  capabilities() {
    return {
      parameters: [...this.parameters].map(([id, entry]) => ({ id, ...entry })),
      mouthParameters: this.mouthIds,
    }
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
