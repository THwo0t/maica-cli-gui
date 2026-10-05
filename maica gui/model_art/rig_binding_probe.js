/* Development-only compiled-rig inspection through the public Cubism Core API. */
'use strict'

function snapshot(model) {
  const { drawables } = model
  return Array.from(drawables.ids, (id, index) => ({
    id,
    vertices: Array.from(drawables.vertexPositions[index]),
    opacity: drawables.opacities[index],
    order: drawables.renderOrders[index],
  }))
}

function probeBindings(model, epsilon = 0.00001) {
  if (!Number.isFinite(epsilon) || epsilon < 0)
    throw new Error('Binding tolerance must be finite and nonnegative')
  const parameters = model.parameters
  const original = Array.from(parameters.values)
  const defaults = Array.from(parameters.defaultValues)
  const reset = values => values.forEach((value, index) => { parameters.values[index] = value })
  try {
    reset(defaults)
    model.update()
    const baseline = snapshot(model)
    const reports = Array.from(parameters.ids, (id, index) => {
      const samples = [...new Set([
        parameters.minimumValues[index], parameters.maximumValues[index],
      ])].map(value => {
        reset(defaults)
        parameters.values[index] = value
        model.update()
        const changed = snapshot(model).flatMap((drawable, position) => {
          const before = baseline[position]
          const properties = []
          if (drawable.vertices.some((coordinate, vertex) =>
            Math.abs(coordinate - before.vertices[vertex]) > epsilon))
            properties.push('vertices')
          if (Math.abs(drawable.opacity - before.opacity) > epsilon)
            properties.push('opacity')
          if (drawable.order !== before.order)
            properties.push('render_order')
          return properties.length ? [{ id: drawable.id, properties }] : []
        })
        return { value, changed_drawables: changed }
      })
      return { id, default_value: defaults[index], samples,
        has_binding: samples.some(sample => sample.changed_drawables.length > 0) }
    })
    return {
      scope: 'Individual parameter endpoints via Core; not visual, physics, motion or combination acceptance',
      parameter_count: reports.length,
      drawable_count: baseline.length,
      bound_parameter_ids: reports.filter(row => row.has_binding).map(row => row.id),
      unbound_parameter_ids: reports.filter(row => !row.has_binding).map(row => row.id),
      parameters: reports,
    }
  } finally {
    reset(original)
    model.update()
  }
}

function probePoseGrid(model, spec) {
  const epsilon = spec.epsilon ?? 0.00001
  if (!Number.isFinite(epsilon) || epsilon < 0)
    throw new Error('Pose tolerance must be finite and nonnegative')
  const axes = Object.entries(spec.axes ?? {})
  if (!axes.length) throw new Error('Pose grid requires at least one parameter axis')
  const parameters = model.parameters
  const indices = Array.from(parameters.ids)
  const indexedAxes = axes.map(([id, values]) => {
    const index = indices.indexOf(id)
    if (index < 0) throw new Error('Missing pose parameter: ' + id)
    if (!Array.isArray(values) || !values.length || values.some(value =>
      !Number.isFinite(value) || value < parameters.minimumValues[index] ||
      value > parameters.maximumValues[index]))
      throw new Error('Invalid pose samples: ' + id)
    return { id, index, values: [...new Set(values)] }
  })
  const count = indexedAxes.reduce((total, axis) => total * axis.values.length, 1)
  if (count > 100000) throw new Error('Pose grid exceeds 100000 combinations')
  const invariantIds = new Set(spec.invariant_drawables ?? [])
  const drawableIds = Array.from(model.drawables.ids)
  for (const id of invariantIds)
    if (!drawableIds.includes(id)) throw new Error('Missing invariant drawable: ' + id)
  const curves = Object.entries(spec.opacity_curves ?? {}).map(([id, curve]) => {
    const drawable = drawableIds.indexOf(id)
    const parameter = indices.indexOf(curve?.parameter)
    const points = curve?.keyframes
    if (drawable < 0 || parameter < 0 || !Array.isArray(points) || points.length < 2 ||
      points.some((point, index) => !Array.isArray(point) || point.length !== 2 ||
        !point.every(Number.isFinite) || point[1] < 0 || point[1] > 1 ||
        point[0] < parameters.minimumValues[parameter] ||
        point[0] > parameters.maximumValues[parameter] ||
        (index > 0 && point[0] <= points[index - 1][0])) ||
      points[0][0] !== parameters.minimumValues[parameter] ||
      points.at(-1)[0] !== parameters.maximumValues[parameter])
      throw new Error('Invalid opacity curve: ' + id)
    return { id, drawable, parameter, points }
  })
  const original = Array.from(parameters.values)
  const defaults = Array.from(parameters.defaultValues)
  const reset = values => values.forEach((value, index) => { parameters.values[index] = value })
  let tested = 0
  try {
    reset(defaults)
    model.update()
    const baseline = snapshot(model)
    const evaluate = depth => {
      if (depth < indexedAxes.length) {
        const axis = indexedAxes[depth]
        for (const value of axis.values) {
          parameters.values[axis.index] = value
          evaluate(depth + 1)
        }
        return
      }
      model.update()
      for (const [index, drawable] of snapshot(model).entries()) {
        if (!drawable.vertices.every(Number.isFinite) || !Number.isFinite(drawable.opacity) ||
          drawable.opacity < 0 || drawable.opacity > 1 || !Number.isFinite(drawable.order))
          throw new Error('Invalid evaluated drawable: ' + drawable.id)
        const before = baseline[index]
        if (invariantIds.has(drawable.id) && (drawable.vertices.length !== before.vertices.length ||
          drawable.vertices.some((value, position) => Math.abs(value - before.vertices[position]) > epsilon) ||
          Math.abs(drawable.opacity - before.opacity) > epsilon || drawable.order !== before.order))
          throw new Error('Pose unexpectedly changed invariant drawable: ' + drawable.id)
      }
      for (const { id, drawable, parameter, points } of curves) {
        const value = parameters.values[parameter]
        const end = Math.max(1, points.findIndex(point => point[0] >= value))
        const [x0, y0] = points[end - 1]
        const [x1, y1] = points[end]
        const expected = y0 + (y1 - y0) * (value - x0) / (x1 - x0)
        if (Math.abs(model.drawables.opacities[drawable] - expected) > epsilon)
          throw new Error('Pose opacity differs from authored curve: ' + id)
      }
      tested++
    }
    evaluate(0)
    return {
      scope: 'Compiled parameter grid, finite geometry and invariants; not visual, physics or audio acceptance',
      axes: Object.fromEntries(indexedAxes.map(axis => [axis.id, axis.values])),
      combination_count: tested,
      invariant_drawables: [...invariantIds],
      opacity_curve_drawables: curves.map(curve => curve.id),
      passed: true,
    }
  } finally {
    reset(original)
    model.update()
  }
}

module.exports = { probeBindings, probePoseGrid }

if (require.main === module) {
  const fs = require('node:fs')
  const vm = require('node:vm')
  const path = require('node:path')
  const { createRequire } = require('node:module')
  const [corePath, mocPath, poseSpecPath] = process.argv.slice(2)
  if (!corePath || !mocPath || ![4, 5].includes(process.argv.length)) {
    console.error('Usage: node rig_binding_probe.js <trusted official Cubism Core JS> <local model.moc3> [pose-grid.json]')
    process.exitCode = 2
  } else {
    try {
      // The explicitly supplied, trusted SDK script executes as code. Models are data.
      const filename = path.resolve(corePath)
      const sdk = { console: { ...console, log: console.error }, setTimeout, clearTimeout, WebAssembly,
        TextDecoder, TextEncoder, Buffer, process, require: createRequire(filename),
        __filename: filename, __dirname: path.dirname(filename), module: { exports: {} } }
      vm.runInNewContext(fs.readFileSync(filename, 'utf8'), sdk, { filename })
      setTimeout(() => {
        let moc, model
        try {
          const bytes = fs.readFileSync(mocPath)
          const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)
          const core = sdk.Live2DCubismCore
          moc = core.Moc.fromArrayBuffer(buffer)
          if (!moc) throw new Error('Cubism Core rejected the compiled model')
          model = core.Model.fromMoc(moc)
          if (!model) throw new Error('Cubism Core could not create the model')
          const report = poseSpecPath
            ? probePoseGrid(model, JSON.parse(fs.readFileSync(poseSpecPath, 'utf8')))
            : probeBindings(model)
          console.log(JSON.stringify(report, null, 2))
        } catch (error) {
          console.error('Compiled binding inspection failed: ' + error.message)
          process.exitCode = 1
        } finally {
          if (model) model.release()
          if (moc) moc._release()
        }
      }, 500)
    } catch (error) {
      console.error('Core initialization failed: ' + error.message)
      process.exitCode = 1
    }
  }
}
