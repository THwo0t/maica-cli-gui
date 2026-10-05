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

test('pose grid evaluates all combinations and restores the caller pose', () => {
  const model = fixture()
  const before = structuredClone({ parameters: model.parameters.values, drawables: model.drawables })
  const report = probe.probePoseGrid(model, { axes: { EyeOpen: [0, .5, 1], MouthOpen: [0, .5, 1] } })
  assert.equal(report.combination_count, 9)
  assert.equal(report.passed, true)
  assert.deepEqual(model.parameters.values, before.parameters)
  assert.deepEqual(model.drawables, before.drawables)
})

test('pose grid rejects a broken combination even when endpoints work individually', () => {
  const model = fixture()
  const before = [...model.parameters.values]
  const update = model.update
  model.update = function () {
    update.call(this)
    if (this.parameters.values[0] === 0 && this.parameters.values[1] === 1)
      this.drawables.vertexPositions[0][1] = NaN
  }
  assert.throws(() => probe.probePoseGrid(model, { axes: { EyeOpen: [0, 1], MouthOpen: [0, 1] } }),
    /Invalid evaluated drawable: Eye/)
  assert.deepEqual(model.parameters.values, before)
  assert.ok(model.drawables.vertexPositions.every(vertices => vertices.every(Number.isFinite)))
})

test('pose grid verifies invariant geometry, opacity and render order', () => {
  for (const id of ['Eye', 'Mouth']) {
    const model = fixture()
    const before = [...model.parameters.values]
    assert.throws(() => probe.probePoseGrid(model, {
      axes: { EyeOpen: [0, 1], MouthOpen: [0, 1] }, invariant_drawables: [id],
    }), /Pose unexpectedly changed invariant drawable/)
    assert.deepEqual(model.parameters.values, before)
  }
  const model = fixture()
  assert.equal(probe.probePoseGrid(model, {
    axes: { Unused: [0, 1] }, invariant_drawables: ['Eye', 'Mouth'],
  }).combination_count, 2)
  for (const id of ['Fade', 'LayerOrder'])
    assert.throws(() => probe.probePoseGrid(model, {
      axes: { [id]: [0, 1] }, invariant_drawables: ['Eye'],
    }), /Pose unexpectedly changed invariant drawable/)
})

test('pose grid validates axes, tolerances and drawable identities', () => {
  const model = fixture()
  for (const axes of [{}, { Unknown: [0] }, { EyeOpen: [] }, { EyeOpen: [NaN] }, { EyeOpen: [2] }])
    assert.throws(() => probe.probePoseGrid(model, { axes }), /Pose grid|pose parameter|pose samples/)
  for (const epsilon of [-1, Infinity, NaN])
    assert.throws(() => probe.probePoseGrid(model, { axes: { Unused: [0] }, epsilon }), /Pose tolerance/)
  assert.throws(() => probe.probePoseGrid(model, {
    axes: { Unused: [0] }, invariant_drawables: ['Missing'],
  }), /Missing invariant drawable/)
  assert.equal(probe.probePoseGrid(model, { axes: { Unused: [0, 0, 1] } }).combination_count, 2)
})

test('opacity curves catch hidden visibility errors across unrelated keyforms', () => {
  const model = fixture()
  const before = structuredClone({ parameters: model.parameters.values, drawables: model.drawables })
  const spec = {
    axes: { Fade: [0, .125, .5, .875, 1], EyeOpen: [0, .5, 1], MouthOpen: [0, 1] },
    opacity_curves: { Eye: { parameter: 'Fade', keyframes: [[0, 0], [1, 1]] } },
  }
  assert.equal(probe.probePoseGrid(model, spec).combination_count, 30)
  assert.deepEqual(model.parameters.values, before.parameters)
  assert.deepEqual(model.drawables, before.drawables)
  const update = model.update
  model.update = function () {
    update.call(this)
    if (this.parameters.values[0] === 0 && this.parameters.values[2] === 0)
      this.drawables.opacities[0] = 1
  }
  assert.throws(() => probe.probePoseGrid(model, spec), /Pose opacity differs from authored curve: Eye/)
  assert.deepEqual(model.parameters.values, before.parameters)
})

test('opacity curves validate identities and finite complete ordered keyframes', () => {
  for (const curve of [null, {}, { parameter: 'Unknown', keyframes: [[0, 0], [1, 1]] },
    { parameter: 'Fade', keyframes: [[0, NaN], [1, 1]] },
    { parameter: 'Fade', keyframes: [[0, 0], [0, 1]] },
    { parameter: 'Fade', keyframes: [[.5, 0], [1, 1]] },
    { parameter: 'Fade', keyframes: [[0, 0], [1, 2]] }])
    assert.throws(() => probe.probePoseGrid(fixture(), {
      axes: { Unused: [0] }, opacity_curves: { Eye: curve },
    }), /Invalid opacity curve/)
  assert.throws(() => probe.probePoseGrid(fixture(), {
    axes: { Unused: [0] }, opacity_curves: {
      Missing: { parameter: 'Fade', keyframes: [[0, 0], [1, 1]] },
    },
  }), /Invalid opacity curve/)
})
