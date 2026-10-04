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

module.exports = { probeBindings }

if (require.main === module) {
  const fs = require('node:fs')
  const vm = require('node:vm')
  const path = require('node:path')
  const { createRequire } = require('node:module')
  const [corePath, mocPath] = process.argv.slice(2)
  if (!corePath || !mocPath || process.argv.length !== 4) {
    console.error('Usage: node rig_binding_probe.js <trusted official Cubism Core JS> <local model.moc3>')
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
          console.log(JSON.stringify(probeBindings(model), null, 2))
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
