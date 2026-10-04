import test from 'node:test'
import assert from 'node:assert/strict'
import probe from '../../model_art/rig_binding_probe.js'

function fixture() {
  const model = {
    parameters: {
      ids: ['EyeOpen', 'MouthOpen', 'Fade', 'LayerOrder', 'Unused'],
      minimumValues: [0, 0, 0, 0, 0],
      maximumValues: [1, 1, 1, 1, 1],
      defaultValues: [1, 0, 1, 0, 0],
      values: [0.8, 0.4, 0.9, 0, 0.7],
    },
    drawables: { ids: ['Eye', 'Mouth'], vertexPositions: [[0, 1], [0, 0]],
      opacities: [1, 1], renderOrders: [1, 2] },
    update() {
      const [eye, mouth, fade, order] = this.parameters.values
      this.drawables.vertexPositions = [[0, eye], [0, mouth]]
      this.drawables.opacities = [fade, 1]
      this.drawables.renderOrders = [1 + order, 2]
    },
  }
  model.update()
  return model
}

test('minimum endpoint catches eye bindings whose maximum equals the default', () => {
  const report = probe.probeBindings(fixture())
  const eye = report.parameters.find(row => row.id === 'EyeOpen')
  assert.equal(eye.has_binding, true)
  assert.deepEqual(eye.samples[0].changed_drawables, [{ id: 'Eye', properties: ['vertices'] }])
  assert.deepEqual(eye.samples[1].changed_drawables, [])
})

test('each parameter starts at authored defaults, never the previous test pose', () => {
  const report = probe.probeBindings(fixture())
  const mouth = report.parameters.find(row => row.id === 'MouthOpen')
  assert.deepEqual(mouth.samples[0].changed_drawables, [])
  assert.deepEqual(mouth.samples[1].changed_drawables, [{ id: 'Mouth', properties: ['vertices'] }])
  assert.deepEqual(report.unbound_parameter_ids, ['Unused'])
})

test('opacity-only and order-only bindings are not mistaken for unused parameters', () => {
  const report = probe.probeBindings(fixture())
  assert.deepEqual(report.bound_parameter_ids, ['EyeOpen', 'MouthOpen', 'Fade', 'LayerOrder'])
  const fade = report.parameters.find(row => row.id === 'Fade')
  assert.deepEqual(fade.samples[0].changed_drawables, [{ id: 'Eye', properties: ['opacity'] }])
  const order = report.parameters.find(row => row.id === 'LayerOrder')
  assert.deepEqual(order.samples[1].changed_drawables, [{ id: 'Eye', properties: ['render_order'] }])
})

test('successful inspection restores caller pose and evaluated geometry', () => {
  const model = fixture()
  const before = structuredClone({ parameters: model.parameters.values, drawables: model.drawables })
  probe.probeBindings(model)
  assert.deepEqual(model.parameters.values, before.parameters)
  assert.deepEqual(model.drawables, before.drawables)
})

test('failed inspection still restores the caller pose', () => {
  const model = fixture()
  const before = [...model.parameters.values]
  const update = model.update
  model.update = function () {
    if (this.parameters.values[0] === 0) throw new Error('synthetic endpoint failure')
    update.call(this)
  }
  assert.throws(() => probe.probeBindings(model), /synthetic endpoint failure/)
  assert.deepEqual(model.parameters.values, before)
})

test('tolerance suppresses numerical noise without hiding actual bindings', () => {
  const model = fixture()
  assert.equal(probe.probeBindings(model, 2).parameters[0].has_binding, false)
  for (const epsilon of [-1, Infinity, NaN])
    assert.throws(() => probe.probeBindings(model, epsilon), /Binding tolerance/)
})
