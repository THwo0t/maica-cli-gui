"""Expression authoring tests use synthetic exports and public recipe data only."""

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / 'model_art'))
from expression_recipe import FACIAL_PARAMETERS, RECIPE, expression_documents, write_expression_metadata


class ExpressionRecipeTests(unittest.TestCase):
    def setUp(self):
        self.recipe = json.loads(RECIPE.read_text(encoding='utf-8'))
        self.report = {'bound_parameter_ids': sorted(FACIAL_PARAMETERS), 'parameters': [
            {'id': parameter, 'has_binding': True, 'samples': [
                {'value': 0 if parameter.endswith('Open') else -1}, {'value': 1},
            ]} for parameter in FACIAL_PARAMETERS
        ]}
        self.settings = {'Version': 3, 'FileReferences': {'Moc': 'synthetic.moc3',
                                                        'Physics': 'retained.physics3.json'}}

    def test_ten_faces_preserve_audio_and_idle_independence(self):
        before = copy.deepcopy(self.recipe)
        documents = expression_documents(self.report, self.recipe)
        self.assertEqual(len(documents), 10)
        self.assertEqual(self.recipe, before)
        for document in documents.values():
            self.assertEqual(document['Type'], 'Live2D Expression')
            self.assertEqual({row['Id'] for row in document['Parameters']}, FACIAL_PARAMETERS)
            self.assertEqual({row['Blend'] for row in document['Parameters']}, {'Overwrite'})
        neutral = {row['Id']: row['Value'] for row in documents['neutral']['Parameters']}
        self.assertEqual(neutral['ParamMouthForm'], 0)
        self.assertEqual(neutral['ParamEyeLOpen'], 1)

    def test_declared_but_unbound_controls_are_rejected(self):
        self.report['parameters'][0]['has_binding'] = False
        with self.assertRaisesRegex(ValueError, 'Missing compiled'):
            expression_documents(self.report, self.recipe)

    def test_invalid_recipe_values_and_names_are_rejected(self):
        for value in (2, float('nan'), True):
            recipe = copy.deepcopy(self.recipe)
            recipe['expressions']['neutral'][0] = value
            with self.assertRaisesRegex(ValueError, 'Out-of-range'):
                expression_documents(self.report, recipe)
        recipe = copy.deepcopy(self.recipe)
        recipe['expressions']['../other'] = recipe['expressions']['neutral']
        with self.assertRaises(ValueError):
            expression_documents(self.report, recipe)
        recipe = copy.deepcopy(self.recipe)
        recipe['parameter_ids'][0] = 'ParamMouthOpenY'
        with self.assertRaises(ValueError):
            expression_documents(self.report, recipe)
        recipe = copy.deepcopy(self.recipe)
        del recipe['expressions']['neutral']
        with self.assertRaises(ValueError):
            expression_documents(self.report, recipe)

    def files(self, root):
        source, report, output = root / 'raw.model3.json', root / 'bindings.json', root / 'expressions.model3.json'
        source.write_text(json.dumps(self.settings), encoding='utf-8')
        report.write_text(json.dumps(self.report), encoding='utf-8')
        return source, report, output

    def test_exclusive_sibling_export_retains_physics_and_source(self):
        with tempfile.TemporaryDirectory(prefix='maica-expression-recipe-') as folder:
            source, report, output = self.files(Path(folder))
            before = source.read_bytes()
            write_expression_metadata(source, report, output)
            self.assertEqual(source.read_bytes(), before)
            result = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(result['FileReferences']['Physics'], 'retained.physics3.json')
            self.assertEqual(len(result['FileReferences']['Expressions']), 10)
            for reference in result['FileReferences']['Expressions']:
                self.assertTrue((output.parent / reference['File']).is_file())
            with self.assertRaises(FileExistsError):
                write_expression_metadata(source, report, output)
            with self.assertRaises(ValueError):
                write_expression_metadata(source, report, source)
            with self.assertRaises(ValueError):
                write_expression_metadata(source, report, output.parent / 'other' / output.name)

    def test_existing_output_or_expressions_are_never_replaced(self):
        with tempfile.TemporaryDirectory(prefix='maica-expression-recipe-') as folder:
            root = Path(folder)
            source, report, output = self.files(root)
            output.write_text('Existing checkpoint', encoding='utf-8')
            with self.assertRaises(FileExistsError):
                write_expression_metadata(source, report, output)
            self.assertEqual(output.read_text(encoding='utf-8'), 'Existing checkpoint')
            self.assertFalse((root / 'expressions.expressions').exists())
            self.settings['FileReferences']['Expressions'] = [{'Name': 'existing', 'File': 'old.exp3.json'}]
            source.write_text(json.dumps(self.settings), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Preserve existing'):
                write_expression_metadata(source, report, output)

    def test_mid_write_failure_cleans_only_new_outputs(self):
        with tempfile.TemporaryDirectory(prefix='maica-expression-recipe-') as folder:
            root = Path(folder)
            source, report, output = self.files(root)
            untouched = root / 'untouched.txt'
            untouched.write_text('Retain', encoding='utf-8')
            with patch('expression_recipe.json.dump', side_effect=OSError('Synthetic write failure')):
                with self.assertRaises(OSError):
                    write_expression_metadata(source, report, output)
            self.assertFalse(output.exists())
            self.assertFalse((root / 'expressions.expressions').exists())
            self.assertEqual(untouched.read_text(encoding='utf-8'), 'Retain')


if __name__ == '__main__':
    unittest.main()
