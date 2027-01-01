"""Expand model.toml settings into validated Gold scenario documents."""
from copy import deepcopy
import itertools
import json
import math
import re

from geocanoe.config.model_config import normalize_pipeline_form


def model_cases(settings):
    """Expand a model-based sensitivity recipe into distinct scenario records.

    ``settings`` contains ``matrix.name``, a complete base ``model`` dictionary
    and optional ``axes`` mapping dotted model paths to value lists. Iterate
    their Cartesian product in input order, copy the model for each case and
    zero inactive policy quantities before deduplicating effective settings.

    Yields
    ------
    dict
        A filename stem, complete scenario ``document`` and preview policy
        values. Shares/storage fractions use ``[0, 1]``; cumulative storage is
        tonnes CO2e and carbon prices are CAD2020/t CO2e. Scenario identities
        use a sanitized experiment prefix plus a sequential case number.

    Notes
    -----
    Reject empty axes, more than 10,000 combinations, unusable experiment names
    or unknown terminal setting keys with ``ValueError``. The planner performs
    definitive model validation later. This generator writes no files, mutates
    no seed model, and can yield fewer cases than the raw product when inactive
    choices collapse to the same effective model.
    """
    axes = settings.get('axes', {})
    count = math.prod(len(values) for values in axes.values())
    if not count or count > 10000:
        raise ValueError('Choose between 1 and 10,000 matrix combinations.')
    prefix = re.sub('[^a-z0-9]+', '-', settings['matrix']['name'].lower()).strip('-')[:14]
    if not prefix:
        raise ValueError('Experiment name must contain letters or digits.')
    seen = set()
    for values in itertools.product(*axes.values()):
        doc = deepcopy(settings['model'])
        doc.pop('scenario', None)
        for path, value in zip(axes, values):
            section = doc
            parts = path.split('.')
            for part in parts[:-1]:
                section = section[part]
            if parts[-1] not in section:
                raise ValueError(f'Unknown model setting: {path}')
            section[parts[-1]] = value
        # Inactive policy quantities must be zero, as in model.toml's contract.
        if doc['emissions']['policy'] == 'none':
            doc['emissions']['price_per_tonne'] = 0
            doc['emissions']['fallback_gasoline_emission_factor'] = 0
        requirement = doc['storage']['requirement']
        if requirement != 'minimum_point_source_fraction':
            doc['storage']['point_source_fraction'] = 0
        if requirement != 'minimum_cumulative_activity':
            doc['storage']['minimum_cumulative_activity'] = 0
        if doc.get('h2_production', {}).get('form') == 'linear':
            for field in ('shape', 'segments', 'maximum_mw'):
                doc['h2_production'][field] = settings['model']['h2_production'][field]
        if doc.get('methanol_production', {}).get('form') == 'linear':
            doc['methanol_production']['segments'] = settings['model']['methanol_production']['segments']
        costs = doc['pipeline_costs']
        for key in ('capex', 'h2_fixed_om'):
            if key + '_form' in costs:
                costs[key + '_form'] = normalize_pipeline_form(costs[key + '_form'])
            if costs.get(key + '_form') == 'linear':
                costs[key + '_segments'] = settings['model']['pipeline_costs'][key + '_segments']
        if 'penalty_profile' in costs and (
            not doc['transport_modes']['pipelines_enabled'] or costs['impedance_scope'] == 'none'
        ):
            costs['penalty_profile'] = settings['model']['pipeline_costs']['penalty_profile']
        identity = json.dumps(doc, sort_keys=True)
        if identity in seen:
            continue
        seen.add(identity)
        scenario_id = f'{prefix}-{len(seen):04d}'
        doc['scenario'] = {'id': scenario_id, 'description': f"{settings['matrix']['name']}: case {len(seen)}"}
        yield {'stem': scenario_id, 'document': doc,
               'share': doc['synthetic_gasoline']['minimum_national_share'],
               'policy': doc['emissions']['policy'], 'price': doc['emissions']['price_per_tonne'],
               'storage_requirement': requirement,
               'storage_fraction': doc['storage']['point_source_fraction'],
               'storage_cumulative': doc['storage']['minimum_cumulative_activity']}
