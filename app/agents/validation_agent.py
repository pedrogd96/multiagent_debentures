from langchain_core.runnables import RunnableConfig
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from app.models.contracts import STAGES, INITIAL_QUERIES, SCHEMAS, Finding
from app.graphs.stage_graph import RULES, prompt_for
from app.agents.llm_service import structured
from app.services.vector_store_service import search_many, fetch_chunks, merge_chunks
from app.governance.evidence import supported, comparable, policy_violations, has_value, merge_stage_results
from app.services.run_log import log_event


class ValidationState(TypedDict, total=False):
    contract_id: str
    stages: dict
    target_stages: list[str]
    independent: dict
    findings: list[dict]
    errors: list[str]


def independent_stage(stage):
    def node(state, config: RunnableConfig):
        if stage not in state.get('target_stages',list(STAGES)):
            return {}
        try:
            # A interpretação independente não recebe a proposta do extrator.
            chunks = search_many(state['contract_id'], INITIAL_QUERIES[stage])
            response, usage = structured(SCHEMAS[stage], RULES + '\nVocê é um validador independente. ' + prompt_for(stage), {'chunks':chunks}, config)
            result = supported(stage,response,chunks)
            candidate = state.get('stages',{}).get(stage,{})
            # Primeiro interpreta de forma independente. Se faltar confirmação,
            # recupera as fontes originais do extrator, sem receber os valores propostos.
            unresolved = [field for field,value in candidate.get('data',{}).items()
                          if has_value(value) and comparable(value) != comparable(result['data'].get(field))]
            cited_ids = list(dict.fromkeys(e['chunk_id'] for field in unresolved
                       for e in candidate.get('evidence',{}).get(field,[])))
            errors = list(state.get('errors',[]))
            try:
                cited_chunks = fetch_chunks(state['contract_id'],cited_ids)
                expanded = merge_chunks(chunks,cited_chunks)
                if len(expanded) > len(chunks):
                    second, second_usage = structured(SCHEMAS[stage], RULES+'\nReleia as fontes adicionais de forma independente. '+prompt_for(stage),
                                                        {'chunks':expanded},config)
                    result = merge_stage_results(stage,result,supported(stage,second,expanded))
                    chunks = expanded
                    log_event(state['contract_id'],'Validação com fontes complementares',stage=stage,
                              tokens=second_usage,fields=unresolved)
            except Exception as exc:
                errors.append(f'validation.{stage}.complementary: {type(exc).__name__}')
                log_event(state['contract_id'],'Falha na validação complementar',stage=stage,error=type(exc).__name__)
            result['retrieved_chunk_ids'] = [c['chunk_id'] for c in chunks]
            log_event(state['contract_id'],'Validação independente',stage=stage,tokens=usage)
            return {'independent':{**state.get('independent',{}),stage:result},'errors':errors}
        except Exception as exc:
            return {'errors':[*state.get('errors',[]),f'validation.{stage}: {type(exc).__name__}']}
    return node


def compare(state):
    findings = []
    for stage in state.get('target_stages',list(STAGES)):
        candidate = state.get('stages',{}).get(stage,{})
        alternative = state.get('independent',{}).get(stage,{})
        actual_data, proposed_data = candidate.get('data',{}), alternative.get('data',{})
        fields = sorted(set(actual_data) | set(proposed_data)
                        | set(candidate.get('missing_fields',[])) | set(candidate.get('unsupported_fields',[])))
        for field in fields:
            actual, proposed = actual_data.get(field), proposed_data.get(field)
            kind, reason = None, None
            if not has_value(actual):
                if field in candidate.get('unsupported_fields',[]):
                    kind, reason = 'unsupported', 'Proposta do extrator sem citação verificável.'
                elif field in candidate.get('missing_fields',[]) or has_value(proposed):
                    kind, reason = 'missing', 'Campo ausente no extrator.'
            elif not has_value(proposed):
                kind, reason = 'unconfirmed', 'Validador não obteve evidência suficiente; não implica contradição.'
            elif comparable(actual) != comparable(proposed):
                kind, reason = 'conflict', 'Dois valores sustentados por citações, mas interpretações divergentes.'
            if kind:
                findings.append(Finding(stage=stage,field=field,kind=kind,reason=reason,
                                        extracted_value=actual,proposed_value=proposed).model_dump())
        for conflict in candidate.get('field_conflicts',[]) + alternative.get('field_conflicts',[]):
            field = conflict['field']
            if not any(f['stage']==stage and f['field']==field and f['kind']=='conflict' for f in findings):
                findings.append(Finding(stage=stage,field=field,kind='conflict',
                    reason='Interpretações divergentes entre tentativas de um agente.',
                    extracted_value=conflict['previous'],proposed_value=conflict['proposed']).model_dump())
    for violation in policy_violations(state.get('stages',{})):
        stage = 'identification' if 'Série' in violation else 'dates_values' if 'Data' in violation else 'interest_correction' if 'Taxa' in violation else violation.split('.')[0]
        if stage in state.get('target_stages',list(STAGES)):
            findings.append(Finding(stage=stage,field='policy',kind='instruction',reason=violation).model_dump())
    return {'findings':findings}


builder = StateGraph(ValidationState)
previous = START
for stage in STAGES:
    builder.add_node(stage,independent_stage(stage))
    builder.add_edge(previous,stage)
    previous = stage
builder.add_node('compare',compare)
builder.add_edge(previous,'compare')
builder.add_edge('compare',END)
validation_graph = builder.compile()
