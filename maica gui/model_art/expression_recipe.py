"""Write original expression drafts beside a separately derived local SDK model."""

from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path


RECIPE = Path(__file__).with_name('original_expressions.json')
FACIAL_PARAMETERS = frozenset({
    'ParamEyeLOpen', 'ParamEyeROpen', 'ParamEyeBallX', 'ParamEyeBallY',
    'ParamBrowLY', 'ParamBrowRY', 'ParamMouthForm',
})


def expression_documents(report: dict, recipe: dict) -> dict[str, dict]:
    """Reject nominal or out-of-range controls; do not seize audio/idle channels."""
    ids = recipe.get('parameter_ids', [])
    if recipe.get('schema_version') != 1 or set(ids) != FACIAL_PARAMETERS or len(ids) != len(set(ids)):
        raise ValueError('The original expression recipe requires exactly seven facial controls')
    rows = {row['id']: row for row in report.get('parameters', [])}
    bound = set(report.get('bound_parameter_ids', []))
    ranges = {}
    for parameter in ids:
        row = rows.get(parameter, {})
        values = [sample['value'] for sample in row.get('samples', [])]
        if parameter not in bound or not row.get('has_binding') or len(values) != 2:
            raise ValueError('Missing compiled expression binding: ' + parameter)
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
                   and math.isfinite(value) for value in values):
            raise ValueError('Invalid compiled range: ' + parameter)
        ranges[parameter] = min(values), max(values)
    fades = [recipe.get('fade_in_seconds'), recipe.get('fade_out_seconds')]
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
               and math.isfinite(value) and 0 <= value <= 2 for value in fades):
        raise ValueError('Expression fades must be finite and within two seconds')
    definitions = recipe.get('expressions', {})
    if 'neutral' not in definitions:
        raise ValueError('A neutral reset expression is required')
    documents = {}
    for name, values in definitions.items():
        if not name.isascii() or not name.isidentifier() or len(values) != len(ids):
            raise ValueError('Invalid expression name or control count')
        parameters = []
        for parameter, value in zip(ids, values):
            minimum, maximum = ranges[parameter]
            if (not isinstance(value, (int, float)) or isinstance(value, bool)
                    or not math.isfinite(value) or not minimum <= value <= maximum):
                raise ValueError('Out-of-range expression control: ' + parameter)
            parameters.append({'Id': parameter, 'Value': value, 'Blend': 'Overwrite'})
        documents[name] = {'Type': 'Live2D Expression', 'FadeInTime': fades[0],
                           'FadeOutTime': fades[1], 'Parameters': parameters}
    return documents


def write_expression_metadata(source: Path, report: Path, destination: Path) -> None:
    """Create new files exclusively; never change raw exports or older checkpoints."""
    source, destination = source.resolve(), destination.resolve()
    if (source.parent != destination.parent or source == destination
            or not destination.name.endswith('.model3.json')):
        raise ValueError('Output must be a separate sibling .model3.json')
    settings = json.loads(source.read_text(encoding='utf-8'))
    if settings.get('Version') != 3 or not isinstance(settings.get('FileReferences'), dict):
        raise ValueError('A Version 3 SDK model export is required')
    if settings['FileReferences'].get('Expressions'):
        raise ValueError('Preserve existing authored expressions')
    documents = expression_documents(json.loads(report.read_text(encoding='utf-8')),
                                     json.loads(RECIPE.read_text(encoding='utf-8')))
    result = copy.deepcopy(settings)
    directory = destination.with_name(destination.name.removesuffix('.model3.json') + '.expressions')
    result['FileReferences']['Expressions'] = [
        {'Name': name, 'File': directory.name + '/' + name + '.exp3.json'} for name in documents
    ]
    directory.mkdir()
    created = []
    try:
        for name, document in documents.items():
            path = directory / (name + '.exp3.json')
            with path.open('x', encoding='utf-8') as stream:
                created.append(path)
                json.dump(document, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
        with destination.open('x', encoding='utf-8') as stream:
            created.append(destination)
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    except BaseException:
        for path in reversed(created):
            path.unlink()
        directory.rmdir()
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sdk_model', type=Path)
    parser.add_argument('binding_report', type=Path)
    parser.add_argument('output_model', type=Path)
    args = parser.parse_args()
    write_expression_metadata(args.sdk_model, args.binding_report, args.output_model)


if __name__ == '__main__':
    main()
