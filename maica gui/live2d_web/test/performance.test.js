import test from 'node:test'
import assert from 'node:assert/strict'
import { ModelPerformance, attachPerformance, attachRelativeBlink, parameterBank, expressionMatch } from '../src/performance.js'

function fixture(ids = ['ParamMouthOpenY', 'ParamBrowLY']) {
  const parameters = {
    ids,
    minimumValues: ids.map(() => -1),
    maximumValues: ids.map(() => 2),
    defaultValues: ids.map(() => 0),
    values: ids.map(() => 0.4),
  }
  const core = {
    writes: [],
    getModel: () => ({ parameters }),
    getParameterValueByIndex: index => parameters.values[index],
    setParameterValueByIndex(index, value, weight) {
      assert.ok(index < ids.length)
      this.writes.push({ index, value, weight })
    },
    getParameterIndex() { throw new Error('Never resolve synthetic Cubism indices') },
  }
  return { core, parameters, controller: new ModelPerformance(core) }
}

test('only real parameters are cached; absent IDs never reach Cubism', () => {
  const { core, controller } = fixture()
  assert.equal(parameterBank(core).size, 2)
  controller.setEmotion({ Missing: 1, ParamBrowLY: 99 })
  controller.update(16)
  assert.equal(core.writes.length, 1)
  assert.equal(controller.face.get('ParamBrowLY').targetValue, 2)
})

test('silence leaves authored mouth motion untouched', () => {
  const { core, controller } = fixture()
  controller.update(16)
  assert.deepEqual(core.writes, [])
})

test('speech uses normalized amplitude and declared mouth parameters', () => {
  const { core } = fixture(['VoiceOpen'])
  const controller = new ModelPerformance(core, ['Missing', 'VoiceOpen', 'VoiceOpen'])
  assert.deepEqual(controller.mouthIds, ['VoiceOpen'])
  controller.setSpeaking(true)
  controller.setMouth(100)
  for (let index = 0; index < 60; index++) controller.update(16)
  assert.ok(core.writes.at(-1).value > 1.99)
  assert.ok(core.writes.at(-1).weight > 0.99)
})

test('speech release relinquishes mouth control instead of freezing idle', () => {
  const { core, controller } = fixture()
  controller.setSpeaking(true)
  controller.setMouth(0.8)
  for (let index = 0; index < 60; index++) controller.update(16)
  controller.setSpeaking(false)
  for (let index = 0; index < 90; index++) controller.update(16)
  core.writes.length = 0
  controller.update(16)
  assert.equal(core.writes.length, 0)
})

test('changed emotions blend and then release their previous parameters', () => {
  const { core, controller } = fixture()
  controller.setEmotion({ ParamBrowLY: 1 })
  controller.update(16)
  assert.ok(core.writes[0].weight > 0 && core.writes[0].weight < 1)
  controller.setEmotion({})
  for (let index = 0; index < 60; index++) controller.update(16)
  assert.equal(controller.face.size, 0)
})

test('a suspended clock does not cause a jump and malformed values stay finite', () => {
  const { controller } = fixture()
  controller.setSpeaking(true)
  controller.setMouth(Number.NaN)
  controller.update(9000)
  assert.equal(controller.mouthCurrent, 0)
  controller.setMouth(1)
  controller.update(9000)
  assert.ok(controller.mouthCurrent < 0.6)
})

test('expression aliases support filenames and do not select arbitrary expressions', () => {
  const entries = [{ name: 'faces/Smile.exp3.json', index: 0 }]
  assert.equal(expressionMatch(entries, ['happy', 'smile']).index, 0)
  assert.equal(expressionMatch(entries, ['sad']), null)
})

test('inspection snapshots physics and automatic values before SDK restoration', () => {
  const { controller, parameters } = fixture(['ParamHairBack', 'ParamBreath', 'ParamEyeLOpen'])
  parameters.values = [0.25, 0.5, 0.08]
  controller.update(16)
  parameters.values = [0, 0, 1]
  assert.equal(controller.lastValues.get('ParamHairBack'), 0.25)
  assert.equal(controller.lastValues.get('ParamBreath'), 0.5)
  assert.equal(controller.lastValues.get('ParamEyeLOpen'), 0.08)
  controller.update(16)
  assert.equal(controller.lastValues.get('ParamEyeLOpen'), 1)
})

test('pose reaches physics before draw; mouth and snapshots follow physics once', () => {
  const calls = []
  const listeners = new Map()
  const internal = {
    updateNaturalMovements(dt, now) { calls.push(['natural', dt, now, this === internal]) },
    on(name, fn) { listeners.set(name, fn) },
    off(name, fn) { if (listeners.get(name) === fn) listeners.delete(name) },
  }
  const original = internal.updateNaturalMovements
  const detach = attachPerformance(internal, {
    updatePose(dt) { calls.push(['pose', dt]) },
    updateMouth(dt) { calls.push(['mouth', dt]) },
    captureValues() { calls.push(['snapshot']) },
  }, () => calls.push(['frame']))
  internal.updateNaturalMovements(16, 1000)
  calls.push(['physics'])
  listeners.get('beforeModelUpdate')()
  assert.deepEqual(calls, [['natural', 16, 1000, true], ['pose', 16], ['physics'],
    ['mouth', 16], ['snapshot'], ['frame']])
  detach()
  detach()
  assert.equal(internal.updateNaturalMovements, original)
  assert.equal(listeners.size, 0)
})

test('detaching does not overwrite a newer natural-movement extension', () => {
  const internal = { updateNaturalMovements() {}, on() {}, off() {} }
  const detach = attachPerformance(internal, {})
  const newer = () => {}
  internal.updateNaturalMovements = newer
  detach()
  assert.equal(internal.updateNaturalMovements, newer)
})

test('automatic blink preserves expression openness and independent winks', () => {
  const values = new Map([['left', 0], ['right', 0.8]])
  const core = {
    setParameterValueById(id, value) { values.set(id, value) },
    multiplyParameterValueById(id, value, weight) {
      assert.equal(this, core)
      values.set(id, values.get(id) * (1 + (value - 1) * weight))
    },
  }
  const blink = { updateParameters(model, elapsed) {
    assert.equal(this, blink)
    assert.equal(elapsed, 0.016)
    model.setParameterValueById('left', 0.5)
    model.setParameterValueById('right', 0.5)
  } }
  const original = blink.updateParameters
  const setter = core.setParameterValueById
  const detach = attachRelativeBlink({ eyeBlink: blink, coreModel: core })
  blink.updateParameters(core, 0.016)
  assert.equal(values.get('left'), 0)
  assert.equal(values.get('right'), 0.4)
  assert.equal(core.setParameterValueById, setter)
  values.set('left', 1)
  values.set('right', 1)
  blink.updateParameters(core, 0.016)
  assert.equal(values.get('left'), 0.5)
  assert.equal(values.get('right'), 0.5)
  detach()
  detach()
  assert.equal(blink.updateParameters, original)
})

test('blink adapter detaches without replacing a newer extension and propagates errors', () => {
  const core = { multiplyParameterValueById() { throw new Error('Synthetic blink error') } }
  const blink = { updateParameters(model) { model.setParameterValueById('eye', 1) } }
  const detach = attachRelativeBlink({ eyeBlink: blink, coreModel: core })
  assert.throws(() => blink.updateParameters(core, 0.016), /Synthetic blink error/)
  const newer = () => {}
  blink.updateParameters = newer
  detach()
  assert.equal(blink.updateParameters, newer)
  assert.doesNotThrow(attachRelativeBlink({}))
})
