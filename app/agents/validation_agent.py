from langchain_core.runnables import RunnableConfig
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from app.models.contracts import STAGES, QUERIES, SCHEMAS, Finding
from app.graphs.stage_graph import RULES, prompt_for
from app.agents.llm_service import structured
from app.services.vector_store_service import search
from app.governance.evidence import supported, comparable, policy_violations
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
            chunks = search(state['contract_id'], QUERIES[stage] + ' cláusula específica condições da primeira série', 8)
            response, usage = structured(SCHEMAS[stage], RULES + '\nVocê é um validador independente. ' + prompt_for(stage), {'chunks':chunks}, config)
            result = supported(stage,response,chunks)
            result['retrieved_chunk_ids'] = [c['chunk_id'] for c in chunks]
            log_event(state['contract_id'],'Validação independente',stage=stage,tokens=usage)
            return {'independent':{**state.get('independent',{}),stage:result}}
        except Exception as exc:
            return {'errors':[*state.get('errors',[]),f'validation.{stage}: {type(exc).__name__}']}

    return node


def compare(state):
    findings = []
    for stage in state.get('target_stages',list(STAGES)):
        candidate = state.get('stages',{}).get(stage,{})
        alternative = state.get('independent',{}).get(stage,{})
        for field in candidate.get('missing_fields',[]):
            findings.append(Finding(stage=stage,field=field,kind='missing',reason='Campo obrigatório ausente.',proposed_value=alternative.get('data',{}).get(field)).model_dump())
        for field in candidate.get('unsupported_fields',[]):
            findings.append(Finding(stage=stage,field=field,kind='unsupported',reason='Campo descartado por falta de citação verificável.',proposed_value=alternative.get('data',{}).get(field)).model_dump())
        for field, proposed in alternative.get('data',{}).items():
            actual = candidate.get('data',{}).get(field)
            if proposed is not None and proposed != [] and comparable(actual) != comparable(proposed):
                findings.append(Finding(stage=stage,field=field,kind='conflict',reason='Interpretações independentes divergentes.',extracted_value=actual,proposed_value=proposed).model_dump())
            elif actual is not None and actual != [] and (proposed is None or proposed == []):
                findings.append(Finding(stage=stage,field=field,kind='unsupported',reason='Validador não confirmou o campo.',extracted_value=actual).model_dump())
    for violation in policy_violations(state.get('stages',{})):
        stage = 'identification' if 'Série' in violation else 'dates_values' if 'Data' in violation else 'interest_correction' if 'Taxa' in violation else violation.split('.')[0]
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
