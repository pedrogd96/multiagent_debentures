from app.governance.evidence import comparable, has_value
from app.models.contracts import missing_fields, DATA_SCHEMAS

WEIGHTS = {'extraction':35,'validation':40,'audit':25}
THRESHOLD = 65


def resolve(stages, independent, third, findings):
    updated = {stage:{**result,'data':dict(result['data']),'evidence':dict(result['evidence'])} for stage,result in stages.items()}
    decisions = []
    for stage, field in sorted({(f['stage'],f['field']) for f in findings if f['field'] != 'policy'}):
        if stage not in updated or field not in updated[stage]['data']:
            continue
        groups, votes = [], []
        for agent, results in [('extraction',stages),('validation',independent),('audit',third)]:
            result = results.get(stage,{})
            value = result.get('data',{}).get(field)
            evidence = result.get('evidence',{}).get(field,[])
            if not has_value(value) or not evidence:
                votes.append({'agent':agent,'weight':WEIGHTS[agent],'abstain':True})
                continue
            votes.append({'agent':agent,'weight':WEIGHTS[agent],'value':value,'evidence':evidence})
            group = next((g for g in groups if comparable(g['value']) == comparable(value)),None)
            if group is None:
                group = {'value':value,'weight':0,'evidence':[]}
                groups.append(group)
            group['weight'] += WEIGHTS[agent]
            group['evidence'].extend(evidence)
        winner = max(groups,key=lambda g:g['weight'],default=None)
        accepted = bool(winner and winner['weight'] >= THRESHOLD)
        if accepted:
            updated[stage]['data'][field] = winner['value']
            updated[stage]['evidence'][field] = winner['evidence']
            updated[stage]['unsupported_fields'] = [f for f in updated[stage].get('unsupported_fields',[]) if f!=field]
            updated[stage]['field_conflicts'] = [c for c in updated[stage].get('field_conflicts',[]) if c['field']!=field]
        decisions.append({'stage':stage,'field':field,'votes':votes,'accepted':accepted,'winner':winner if accepted else None})
    for stage,result in updated.items():
        result['data'] = DATA_SCHEMAS[stage].model_validate(result['data']).model_dump(mode='json')
        result['missing_fields'] = missing_fields(stage,result['data'])
    return updated, decisions
