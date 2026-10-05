"""PSD container regressions using synthetic pixels, never personal files."""

from pathlib import Path
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from PySide6.QtGui import QImage

sys.path.insert(0, str(Path(__file__).parent / 'model_art'))
from psd_container import encode_parts_psd, encode_psd


class PsdContainerTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is only required for model-authoring tests')
    def test_compiled_probe_cli_with_synthetic_sdk(self):
        script = Path(__file__).parent / 'model_art' / 'rig_binding_probe.js'
        with tempfile.TemporaryDirectory(prefix='maica-rig-probe-') as temporary:
            core, model = Path(temporary) / 'synthetic core.js', Path(temporary) / 'synthetic model.moc3'
            core.write_text("""console.log('Synthetic SDK only');
                var Live2DCubismCore = {
                    Moc: { fromArrayBuffer: () => ({ _release() {} }) },
                    Model: { fromMoc: () => ({
                        parameters: { ids: [], values: [], defaultValues: [], minimumValues: [], maximumValues: [] },
                        drawables: { ids: [], vertexPositions: [], opacities: [], renderOrders: [] },
                        update() {}, release() {}
                    }) }
                };""", encoding='utf-8')
            model.write_bytes(b'Synthetic, not a compiled model')
            result = subprocess.run(['node', str(script), str(core), str(model)],
                                    capture_output=True, text=True, encoding='utf-8', timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['parameter_count'], 0)
            self.assertIn('Synthetic SDK only', result.stderr)
            invalid = subprocess.run(['node', str(script)], capture_output=True, text=True,
                                     encoding='utf-8', timeout=10)
            self.assertEqual(invalid.returncode, 2)
            self.assertIn('Usage:', invalid.stderr)
            missing = subprocess.run(['node', str(script), str(core), str(Path(temporary) / 'missing.moc3')],
                                     capture_output=True, text=True, encoding='utf-8', timeout=10)
            self.assertEqual(missing.returncode, 1)
            self.assertIn('Compiled binding inspection failed:', missing.stderr)
            spec = Path(temporary) / 'pose-grid.json'
            spec.write_text('{"axes": {"Missing": [0]}}', encoding='utf-8')
            invalid_grid = subprocess.run(['node', str(script), str(core), str(model), str(spec)],
                                          capture_output=True, text=True, encoding='utf-8', timeout=10)
            self.assertEqual(invalid_grid.returncode, 1)
            self.assertIn('Missing pose parameter: Missing', invalid_grid.stderr)

    def test_renderer_proof_rejects_blank_or_transparent_captures(self):
        from live2d_probe import has_visual_content
        self.assertFalse(has_visual_content(QImage()))
        image = QImage(2, 2, QImage.Format.Format_RGBA8888)
        image.fill(0)
        self.assertFalse(has_visual_content(image))
        image.fill(0xff000000)
        self.assertFalse(has_visual_content(image))
        image.setPixelColor(1, 1, 'red')
        self.assertTrue(has_visual_content(image))

    def test_public_source_inventory_matches_original_files(self):
        root = Path(__file__).parent / 'model_art' / 'monika_original'
        catalog = json.loads((root / 'provenance.json').read_text(encoding='utf-8'))
        self.assertFalse(catalog['runtime_ready'])
        listed = [row['path'] for row in catalog['assets']]
        self.assertEqual(len(listed), len(set(listed)))
        self.assertEqual(set(listed), {p.relative_to(root).as_posix()
                                      for p in root.rglob('*.png')})
        for row in catalog['assets']:
            with self.subTest(asset=row['path']):
                path = root / row['path']
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row['sha256'])
                image = QImage(str(path))
                self.assertFalse(image.isNull())
                self.assertEqual((image.width(), image.height()), (row['width'], row['height']))
                self.assertEqual(image.hasAlphaChannel(), row['has_alpha'])
                self.assertEqual(image.pixelColor(0, 0).alpha() == 0, row['transparent_corner'])

    def test_preserves_layer_and_merged_rgba_exactly(self):
        pixels = bytes([1, 2, 3, 0, 50, 60, 70, 128, 120, 130, 140, 255,
                        21, 22, 23, 200, 80, 90, 100, 255, 220, 230, 240, 10])
        image = QImage(pixels, 3, 2, 12, QImage.Format.Format_RGBA8888)
        data = encode_psd(image, 'synthetic-eye')
        self.assertEqual(struct.unpack_from('>4sH6sHIIHH', data),
                         (b'8BPS', 1, b'\x00' * 6, 4, 2, 3, 8, 3))
        resource_size = struct.unpack_from('>I', data, 30)[0]
        resources = data[34:34 + resource_size]
        self.assertEqual(resources[:6], b'8BIM\x03\xed')
        position = 34 + resource_size
        layers_size = struct.unpack_from('>I', data, position)[0]
        layer_start = position + 8
        self.assertEqual(struct.unpack_from('>h', data, layer_start)[0], -1)
        self.assertEqual(struct.unpack_from('>iiiiH', data, layer_start + 2), (0, 0, 2, 3, 4))
        position = layer_start + 20
        self.assertEqual([struct.unpack_from('>hI', data, position + i * 6)
                          for i in range(4)], [(0, 8), (1, 8), (2, 8), (-1, 8)])
        position += 24
        self.assertEqual(data[position:position + 12], b'8BIMnorm\xff\x00\x00\x00')
        extra_size = struct.unpack_from('>I', data, position + 12)[0]
        position += 16 + extra_size
        for channel in range(4):
            self.assertEqual(data[position:position + 2], b'\x00\x00')
            self.assertEqual(data[position + 2:position + 8], pixels[channel::4])
            position += 8
        merged_start = 34 + resource_size + 4 + layers_size
        self.assertEqual(data[merged_start:merged_start + 2], b'\x00\x00')
        self.assertEqual(data[merged_start + 2:], b''.join(pixels[i::4] for i in range(4)))

    def test_rejects_invalid_image_and_layer_names(self):
        with self.assertRaises(ValueError):
            encode_psd(QImage(), 'empty')
        image = QImage(1, 1, QImage.Format.Format_RGBA8888)
        image.fill(0)
        for name in ('', 'x' * 256):
            with self.assertRaises(ValueError):
                encode_psd(image, name)
        with self.assertRaises(UnicodeEncodeError):
            encode_psd(image, '\u4e2d')

    def test_parts_container_preserves_every_layer_without_alignment(self):
        first = bytes([1, 2, 3, 0, 50, 60, 70, 128])
        second = bytes([120, 130, 140, 255])
        parts = [(QImage(first, 2, 1, 8, QImage.Format.Format_RGBA8888), 'wide'),
                 (QImage(second, 1, 1, 4, QImage.Format.Format_RGBA8888), 'small')]
        data = encode_parts_psd(parts, 3, 2)
        self.assertEqual(struct.unpack_from('>4sH6sHIIHH', data),
                         (b'8BPS', 1, b'\x00' * 6, 4, 2, 3, 8, 3))
        resource_size = struct.unpack_from('>I', data, 30)[0]
        layer_section = 34 + resource_size
        section_size = struct.unpack_from('>I', data, layer_section)[0]
        position = layer_section + 8
        self.assertEqual(struct.unpack_from('>h', data, position)[0], -2)
        position += 2
        for _, name in parts:
            width = 2 if name == 'wide' else 1
            self.assertEqual(struct.unpack_from('>iiiiH', data, position), (0, 0, 1, width, 4))
            self.assertEqual(data[position + 50:position + 54], b'\xff\x00\x02\x00')
            extra_size = struct.unpack_from('>I', data, position + 54)[0]
            self.assertIn(name.encode('ascii'), data[position + 58:position + 58 + extra_size])
            position += 58 + extra_size
        for pixels in (first, second):
            for channel in range(4):
                self.assertEqual(data[position:position + 2], b'\x00\x00')
                size = len(pixels) // 4
                self.assertEqual(data[position + 2:position + 2 + size], pixels[channel::4])
                position += 2 + size
        merged_start = layer_section + 4 + section_size
        self.assertEqual(data[merged_start:], b'\x00\x00' + bytes(3 * 2 * 4))

    def test_parts_container_rejects_missing_oversize_and_duplicate_layers(self):
        image = QImage(2, 2, QImage.Format.Format_RGBA8888)
        image.fill(0)
        for parts, size in (([], (2, 2)), ([(image, 'a')], (1, 2)),
                            ([(image, 'a'), (image, 'a')], (2, 2))):
            with self.assertRaises(ValueError):
                encode_parts_psd(parts, *size)

    def test_cli_never_overwrites_existing_authoring_source(self):
        with tempfile.TemporaryDirectory(prefix='maica-art-test-') as temporary:
            source, output = Path(temporary) / 'test.png', Path(temporary) / 'test.psd'
            image = QImage(1, 1, QImage.Format.Format_RGBA8888)
            image.fill(0)
            self.assertTrue(image.save(str(source)))
            script = Path(__file__).parent / 'model_art' / 'psd_container.py'
            subprocess.run([sys.executable, '-B', str(script), str(source), str(output)],
                           check=True, capture_output=True, timeout=15)
            original = output.read_bytes()
            result = subprocess.run([sys.executable, '-B', str(script), str(source), str(output)],
                                    capture_output=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
