"""Add original-rig runtime metadata to a separate local SDK export copy."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path


RECIPE = Path(__file__).with_name('ponytail_physics.json')
REQUIRED_BINDINGS = frozenset({
    'ParamAngleX', 'ParamAngleZ', 'ParamBodyAngleZ', 'ParamHairBack',
    'ParamBreath', 'ParamEyeLOpen', 'ParamEyeROpen', 'ParamMouthOpenY',
})


def decorate_settings(settings: dict, binding_report: dict, physics_name: str) -> dict:
    """Require actual Core bindings; declared IDs alone are insufficient."""
    if settings.get('Version') != 3 or not isinstance(settings.get('FileReferences'), dict):
        raise ValueError('A Version 3 SDK model export is required')
    if Path(physics_name).name != physics_name or not physics_name.endswith('.physics3.json'):
        raise ValueError('Physics must use a sibling .physics3.json filename')
    missing = REQUIRED_BINDINGS - set(binding_report.get('bound_parameter_ids', []))
    if missing:
        raise ValueError('Missing compiled bindings: ' + ', '.join(sorted(missing)))
    if settings['FileReferences'].get('Physics'):
        raise ValueError('Preserve existing authored physics; do not replace it with this recipe')
    result = copy.deepcopy(settings)
    result['FileReferences']['Physics'] = physics_name
    groups = result.get('Groups', [])
    result['Groups'] = [group for group in groups
                        if group.get('Name') not in {'EyeBlink', 'LipSync'}] + [
        {'Target': 'Parameter', 'Name': 'EyeBlink', 'Ids': ['ParamEyeLOpen', 'ParamEyeROpen']},
        {'Target': 'Parameter', 'Name': 'LipSync', 'Ids': ['ParamMouthOpenY']},
    ]
    return result


def write_runtime_metadata(source: Path, binding_report: Path, destination: Path) -> None:
    """Leave SDK bytes untouched and refuse overwriting any existing output."""
    source, destination = source.resolve(), destination.resolve()
    if source.parent != destination.parent or source == destination:
        raise ValueError('Output must be a separate .model3.json beside the raw SDK export')
    if not destination.name.endswith('.model3.json'):
        raise ValueError('Output must end with .model3.json')
    physics = destination.with_name(destination.name.removesuffix('.model3.json') + '.physics3.json')
    settings = decorate_settings(
        json.loads(source.read_text(encoding='utf-8')),
        json.loads(binding_report.read_text(encoding='utf-8')), physics.name,
    )
    recipe = RECIPE.read_text(encoding='utf-8')
    # Exclusive creation protects checkpoints and existing third-party model data.
    with physics.open('x', encoding='utf-8') as stream:
        stream.write(recipe)
    try:
        with destination.open('x', encoding='utf-8') as stream:
            json.dump(settings, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    except BaseException:
        physics.unlink()
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sdk_model', type=Path)
    parser.add_argument('binding_report', type=Path)
    parser.add_argument('output_model', type=Path)
    args = parser.parse_args()
    write_runtime_metadata(args.sdk_model, args.binding_report, args.output_model)


if __name__ == '__main__':
    main()
