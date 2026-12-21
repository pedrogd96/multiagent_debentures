from langchain_core.runnables import RunnableConfig
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from app.agents.llm_service import structured
from app.models.contracts import AuditDecision, SCHEMAS, INITIAL_QUERIES, STAGES
from app.governance.evidence import policy_violations, supported, has_value, normalize
from app.graphs.stage_graph import RULES, prompt_for
from app.services.vector_store_service import search_many, fetch_chunks, merge_chunks


class AuditState(TypedDict, total=False):
    contract_id: str
    stages: dict
    audit: dict
    review: dict
    errors: list[str]
    target_stages: list[str]
    independent: dict
    mode: str
    findings: list[dict]
    consensus: list[dict]
    source_chunk_ids: dict[str, list[str]]


def inspect(state, config: RunnableConfig):
    if state.get('mode') == 'opinion':
        independent, errors = {}, []
        for stage in state.get('target_stages',[]):
            try:
                chunks = search_many(state['contract_id'],INITIAL_QUERIES[stage])
                # Terceiro parecer vê fontes pertinentes, não as respostas dos outros agentes.
                cited_ids = state.get('source_chunk_ids',{}).get(stage,[])
                chunks = merge_chunks(chunks,fetch_chunks(state['contract_id'],cited_ids))
                response, _ = structured(SCHEMAS[stage],RULES+'\nTerceiro parecer independente. '+prompt_for(stage),{'chunks':chunks},config)
                independent[stage] = supported(stage,response,chunks)
            except Exception as exc:
                errors.append(f'audit.opinion.{stage}: {type(exc).__name__}')
        return {'independent':independent,'errors':errors}
    stages = state.get('stages',{})
    violations = policy_violations(stages)
    pending = []
    accepted = {(d['stage'],d['field']) for d in state.get('consensus',[]) if d.get('accepted')}
    unconfirmed = set()
    for finding in state.get('findings',[]):
        pair = (finding['stage'],finding['field'])
        if pair in accepted:
            continue
        if finding['kind'] == 'unconfirmed':
            unconfirmed.add(f'{pair[0]}.{pair[1]}')
        elif finding['kind'] == 'conflict' or (finding['kind'] in {'missing','unsupported'} and has_value(finding.get('proposed_value'))):
            pending.append(f"{pair[0]}.{pair[1]}: {finding['reason']}")
    for stage in STAGES:
        if stage not in stages:
            pending.append(f'{stage}: etapa não concluída.')
            continue
        for field in stages[stage].get('missing_fields',[]):
            pending.append(f'{stage}.{field}: campo obrigatório não confirmado.')
        for conflict in stages[stage].get('field_conflicts',[]):
            if (stage,conflict['field']) not in accepted:
                pending.append(f"{stage}.{conflict['field']}: divergência entre tentativas.")
    if not stages.get('identification',{}).get('data',{}).get('serie'):
        pending.append('Primeira Série ou Série Única ainda não confirmada.')
    source_context = {}
    # Reconsulta as citações no banco, inclusive quando alteradas pelo humano.
    for stage, result in state.get('stages',{}).items():
        entries = [e for values in result.get('evidence',{}).values() for e in values]
        chunks = {c['chunk_id']:c for c in fetch_chunks(state['contract_id'],[e['chunk_id'] for e in entries])}
        source_context[stage] = list(chunks.values())
        for entry in entries:
            chunk = chunks.get(entry['chunk_id'])
            if not chunk or len(normalize(entry['quote'])) < 12 or normalize(entry['quote']) not in normalize(chunk['text']):
                violations.append(f'{stage}.{entry["field"]}: citação não encontrada no contrato.')
    filled = {f'{stage}.{field}' for stage,result in stages.items()
              for field,value in result.get('data',{}).items() if has_value(value)}
    confirmed = set()
    if filled:
        try:
            decision, _ = structured(
                AuditDecision,
                RULES+'\nAudite os valores preenchidos confrontando cada valor, sua citação e o chunk original. '
                'Em confirmed_fields, liste somente campos efetivamente confirmados pelo texto, usando stage.field. '
                'Em pending_fields, liste campos preenchidos cuja evidência é insuficiente para afirmar o valor; '
                'em violations, registre valores incompatíveis com a fonte, série errada ou outras violações concretas, indicando campo e motivo. '
                'Não considere campos vazios uma violação. Os campos não confirmados pelo validador requerem verificação explícita das fontes, '
                'e não aprovação automática. Verifique cada parcela de amortização. Aceite normalizações corretas de datas e números.',
                {'stages':{stage:{'data':result['data'],'evidence':result['evidence']}
                           for stage,result in stages.items()},
                 'source_chunks':source_context, 'fields_to_verify':sorted(filled)},config)
            violations.extend(decision.violations)
            confirmed = set(decision.confirmed_fields) & filled
            audit_pending = set(decision.pending_fields) & filled
            confirmed -= audit_pending
            for field in sorted(audit_pending):
                pending.append(f'{field}: evidência insuficiente na auditoria.')
        except Exception as exc:
            violations.append(f'Auditoria indisponível: {type(exc).__name__}.')
    # Uma abstenção não constitui divergência. Só deixa de ser pendência se o auditor
    # confirmar de forma explícita o mesmo valor a partir de sua fonte.
    for field in sorted(unconfirmed-confirmed):
        pending.append(f'{field}: não confirmado pelo validador nem pelo auditor.')
    return {'audit':{'passed':not violations and not pending,
                     'violations':list(dict.fromkeys(violations)), 'pending':list(dict.fromkeys(pending)),
                     'confirmed_fields':sorted(confirmed)}}



builder = StateGraph(AuditState)
builder.add_node('instruction_fidelity',inspect)
builder.add_edge(START,'instruction_fidelity')
builder.add_edge('instruction_fidelity',END)
audit_graph = builder.compile()
