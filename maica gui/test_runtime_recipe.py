"""Original model metadata tests using synthetic exports, never private files."""

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent / 'model_art'))
from runtime_recipe import RECIPE, REQUIRED_BINDINGS, decorate_settings, write_runtime_metadata


class RuntimeRecipeTests(unittest.TestCase):
    def setUp(self):
        self.settings = {'Version': 3, 'FileReferences': {'Moc': 'synthetic.moc3'},
                         'Groups': [{'Target': 'Part', 'Name': 'Custom', 'Ids': ['Part1']}]}
        self.report = {'bound_parameter_ids': sorted(REQUIRED_BINDINGS)}

    def test_groups_require_real_bindings_and_preserve_original(self):
        before = copy.deepcopy(self.settings)
        result = decorate_settings(self.settings, self.report, 'test.physics3.json')
        self.assertEqual(self.settings, before)
        self.assertEqual(result['Groups'][0], before['Groups'][0])
        self.assertEqual(result['Groups'][1]['Ids'], ['ParamEyeLOpen', 'ParamEyeROpen'])
        self.assertEqual(result['Groups'][2]['Ids'], ['ParamMouthOpenY'])
        self.report['bound_parameter_ids'].remove('ParamHairBack')
        with self.assertRaisesRegex(ValueError, 'Missing compiled bindings'):
            decorate_settings(self.settings, self.report, 'test.physics3.json')

    def test_preserves_existing_physics_and_rejects_wrong_destinations(self):
        self.settings['FileReferences']['Physics'] = 'existing.physics3.json'
        with self.assertRaisesRegex(ValueError, 'Preserve existing'):
            decorate_settings(self.settings, self.report, 'test.physics3.json')
        for name in ('../outside.physics3.json', '/outside.physics3.json', 'not.json'):
            with self.assertRaises(ValueError):
                decorate_settings(self.settings, self.report, name)

    def test_exclusive_outputs_and_raw_source_unchanged(self):
        with tempfile.TemporaryDirectory(prefix='maica-runtime-recipe-') as folder:
            root = Path(folder)
            source, report, output = root / 'raw.model3.json', root / 'bindings.json', root / 'derived.model3.json'
            source.write_text(json.dumps(self.settings), encoding='utf-8')
            report.write_text(json.dumps(self.report), encoding='utf-8')
            before = source.read_bytes()
            write_runtime_metadata(source, report, output)
            self.assertEqual(source.read_bytes(), before)
            self.assertTrue(output.with_name('derived.physics3.json').is_file())
            with self.assertRaises(FileExistsError):
                write_runtime_metadata(source, report, output)
            self.assertTrue(output.is_file())
            with self.assertRaises(ValueError):
                write_runtime_metadata(source, report, source)
            with self.assertRaises(ValueError):
                write_runtime_metadata(source, report, root / 'other' / output.name)

    def test_failed_second_output_does_not_leave_new_physics(self):
        with tempfile.TemporaryDirectory(prefix='maica-runtime-recipe-') as folder:
            root = Path(folder)
            source, report, output = root / 'raw.model3.json', root / 'bindings.json', root / 'derived.model3.json'
            source.write_text(json.dumps(self.settings), encoding='utf-8')
            report.write_text(json.dumps(self.report), encoding='utf-8')
            output.write_text('Existing checkpoint', encoding='utf-8')
            with self.assertRaises(FileExistsError):
                write_runtime_metadata(source, report, output)
            self.assertEqual(output.read_text(encoding='utf-8'), 'Existing checkpoint')
            self.assertFalse(output.with_name('derived.physics3.json').exists())

    def test_physics_recipe_counts_and_independent_hair_output(self):
        recipe = json.loads(RECIPE.read_text(encoding='utf-8'))
        rigs = recipe['PhysicsSettings']
        self.assertEqual(recipe['Meta']['PhysicsSettingCount'], len(rigs))
        for name, field in [('TotalInputCount', 'Input'), ('TotalOutputCount', 'Output'), ('VertexCount', 'Vertices')]:
            self.assertEqual(recipe['Meta'][name], sum(len(rig[field]) for rig in rigs))
        self.assertEqual(rigs[0]['Output'][0]['Destination']['Id'], 'ParamHairBack')
        self.assertEqual(rigs[0]['Output'][0]['VertexIndex'], 1)
        self.assertLess(rigs[0]['Output'][0]['VertexIndex'], len(rigs[0]['Vertices']))


if __name__ == '__main__':
    unittest.main()
