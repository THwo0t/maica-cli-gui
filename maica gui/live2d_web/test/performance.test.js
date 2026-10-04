import test from 'node:test'
import assert from 'node:assert/strict'
import { ModelPerformance, parameterBank, expressionMatch } from '../src/performance.js'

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
