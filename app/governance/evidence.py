import re
import unicodedata
from app.models.contracts import DATA_SCHEMAS, missing_fields


def normalize(text):
    return ' '.join(unicodedata.normalize('NFKC', str(text)).casefold().split())


def has_value(value):
    return value is not None and value != [] and (not isinstance(value,str) or bool(value.strip()))


def supported(stage, response, chunks):
    # Valida cada citação individualmente e conserva os candidatos para diagnóstico.
    candidate_data = response.data.model_dump(mode='json')
    data = dict(candidate_data)
    by_id = {c['chunk_id']: c for c in chunks}
    sources, rejected_evidence = {}, []
    for evidence in response.evidence:
        chunk = by_id.get(evidence.chunk_id)
        reason = None
        if evidence.field not in data:
            reason = 'INVALID_FIELD'
        elif chunk is None:
            reason = 'INVALID_CHUNK_ID'
        elif len(normalize(evidence.quote)) < 12:
            reason = 'QUOTE_TOO_SHORT'
        elif normalize(evidence.quote) not in normalize(chunk['text']):
            reason = 'QUOTE_NOT_FOUND'
        if reason:
            rejected_evidence.append({**evidence.model_dump(), 'reason': reason, 'candidate_value':candidate_data.get(evidence.field)})
        else:
            sources.setdefault(evidence.field, []).append({**evidence.model_dump(), 'page_number': chunk.get('page_number')})
    rejected = []
    for field, value in data.items():
        if has_value(value) and not sources.get(field):
            rejected.append(field)
            if not any(e['field'] == field for e in rejected_evidence):
                rejected_evidence.append({'field': field, 'reason': 'MISSING_EVIDENCE', 'candidate_value':value})
            data[field] = [] if isinstance(value, list) else None
    data = DATA_SCHEMAS[stage].model_validate(data).model_dump(mode='json')
    return {'data': data, 'candidate_data': candidate_data,
            'evidence': {k:v for k,v in sources.items() if has_value(data[k])},
            'missing_fields': missing_fields(stage,data), 'unsupported_fields': rejected,
            'rejected_evidence': rejected_evidence}


def merge_stage_results(stage, previous, proposal):
    """Completa dados ausentes sem apagar valores anteriores sustentados por citação."""
    if not previous:
        return {**proposal, 'field_conflicts': []}
    data = dict(previous.get('data', {}))
    evidence = {k:list(v) for k,v in previous.get('evidence', {}).items()}
    conflicts = list(previous.get('field_conflicts', []))
    for field, value in proposal['data'].items():
        if not has_value(value):
            continue
        old = data.get(field)
        new_evidence = proposal['evidence'].get(field, [])
        if not has_value(old):
            data[field] = value
            evidence[field] = new_evidence
        elif comparable(old) == comparable(value):
            evidence[field] = list({(e['chunk_id'],e['quote']):e for e in
                                    [*evidence.get(field, []), *new_evidence]}.values())
        elif field == 'parcelas_amortizacao':
            # Tabelas podem estar fragmentadas. Só combina datas sem divergência.
            by_date = {row['data']: row for row in old}
            if len(by_date) == len(old) and len({row['data'] for row in value}) == len(value) and all(row['data'] not in by_date or by_date[row['data']] == row for row in value):
                by_date.update({row['data']: row for row in value})
                data[field] = sorted(by_date.values(), key=lambda row: row['data'])
                evidence[field] = list({(e['chunk_id'],e['quote']):e for e in
                                      [*evidence.get(field, []), *new_evidence]}.values())
            else:
                conflicts.append({'field':field,'previous':old,'proposed':value,'evidence':new_evidence})
        else:
            # Uma nova interpretação não substitui silenciosamente a anterior.
            conflicts.append({'field':field,'previous':old,'proposed':value,'evidence':new_evidence})
    data = DATA_SCHEMAS[stage].model_validate(data).model_dump(mode='json')
    unsupported = sorted(set(previous.get('unsupported_fields', []) + proposal.get('unsupported_fields', []))
                         - {field for field,value in data.items() if has_value(value)})
    return {**previous, **proposal, 'data':data, 'evidence':evidence,
            'missing_fields':missing_fields(stage,data), 'unsupported_fields':unsupported,
            'field_conflicts': [conflict for i,conflict in enumerate(conflicts) if conflict not in conflicts[:i]],
            'rejected_evidence':[*previous.get('rejected_evidence', []), *proposal.get('rejected_evidence', [])]}


def comparable(value):
    if isinstance(value,list) and value and all(isinstance(row,dict) and 'data' in row for row in value):
        return sorted(value,key=lambda row:row['data'])
    if isinstance(value, str):
        value = normalize(value)
        if value in {'taxa di', 'taxas di', 'cdi', 'di', 'taxa cdi'}:
            return 'di'
        if re.fullmatch(r'\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}', value):
            return re.sub(r'\D', '', value)
        if value in {'primeira série', '1ª série', '1a série', '1 série', '1a (primeira) série',
                     'série 1', 'série única', 'única'}:
            return 'first'
        return value
    return value


def policy_violations(stages):
    violations = []
    for stage, result in stages.items():
        data = result.get('data', {})
        for field, value in data.items():
            if has_value(value) and not result.get('evidence', {}).get(field):
                violations.append(f'{stage}.{field}: sem evidência.')
    identity = stages.get('identification', {}).get('data', {})
    if has_value(identity.get('serie')) and comparable(identity.get('serie')) != 'first':
        violations.append('Série informada incompatível com o escopo.')
    dates = stages.get('dates_values', {}).get('data', {})
    if dates.get('data_emissao') and dates.get('data_vencimento') and dates['data_emissao'] > dates['data_vencimento']:
        violations.append('Data de emissão posterior ao vencimento.')
    interest = stages.get('interest_correction', {}).get('data', {})
    if interest.get('possui_correcao_monetaria') is False and has_value(interest.get('indice_correcao')):
        violations.append('interest_correction.indice_correcao: índice informado apesar de ausência de correção monetária.')
    if comparable(interest.get('indice_correcao')) == 'di':
        violations.append('Taxa DI classificada como correção monetária: requer revisão.')
    return violations
