import unicodedata
from app.models.contracts import DATA_SCHEMAS, missing_fields


def normalize(text):
    return ' '.join(unicodedata.normalize('NFKC', str(text)).casefold().split())


def supported(stage, response, chunks):
    data = response.data.model_dump(mode='json')
    by_id = {c['chunk_id']: c for c in chunks}
    sources = {}
    for evidence in response.evidence:
        chunk = by_id.get(evidence.chunk_id)
        if evidence.field in data and chunk and len(normalize(evidence.quote)) >= 12 and normalize(evidence.quote) in normalize(chunk['text']):
            sources.setdefault(evidence.field, []).append({**evidence.model_dump(), 'page_number': chunk.get('page_number')})
    rejected = []

    for field, value in data.items():
        if value is not None and value != [] and not sources.get(field):
            rejected.append(field)
            data[field] = [] if isinstance(value, list) else None
    if stage == 'interest_correction' and data.get('possui_correcao_monetaria') is False:
        data['indice_correcao'] = None
        sources.pop('indice_correcao', None)

    data = DATA_SCHEMAS[stage].model_validate(data).model_dump(mode='json')
    return {'data': data, 'evidence': {k:v for k,v in sources.items() if data[k] is not None and data[k] != []},
            'missing_fields': missing_fields(stage,data), 'unsupported_fields': rejected}


def comparable(value):
    if isinstance(value, str):
        value = normalize(value)
        if value in {'taxa di', 'taxas di', 'cdi', 'di', 'taxa cdi'}:
            return 'di'
        if value in {'primeira série', '1ª série', '1a série', 'série 1', 'série única', 'única'}:
            return 'first'
        return value

    return value


def policy_violations(stages):
    violations = []
    for stage, result in stages.items():
        data = result.get('data', {})
        for field, value in data.items():
            if value is not None and value != [] and not result.get('evidence', {}).get(field):
                violations.append(f'{stage}.{field}: sem evidência.')

    identity = stages.get('identification', {}).get('data', {})
    if comparable(identity.get('serie')) != 'first':
        violations.append('Primeira Série não confirmada.')

    dates = stages.get('dates_values', {}).get('data', {})
    if dates.get('data_emissao') and dates.get('data_vencimento') and dates['data_emissao'] > dates['data_vencimento']:
        violations.append('Data de emissão posterior ao vencimento.')

    interest = stages.get('interest_correction', {}).get('data', {})
    if comparable(interest.get('indice_correcao')) == 'di':
        violations.append('Taxa DI classificada como correção monetária: requer revisão.')

    return violations