from langchain_core.runnables import RunnableConfig
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from app.agents.llm_service import structured
from app.models.contracts import AuditDecision, SCHEMAS, QUERIES
from app.governance.evidence import policy_violations, supported
from app.graphs.stage_graph import RULES, prompt_for
from app.services.vector_store_service import search, fetch_chunks


class AuditState(TypedDict, total=False):
    contract_id: str
    stages: dict
    audit: dict
    review: dict
    errors: list[str]
    target_stages: list[str]
    independent: dict
    mode: str


def inspect(state, config: RunnableConfig):
    if state.get('mode') == 'opinion':
        independent, errors = {}, []
        for stage in state.get('target_stages',[]):
            try:
                chunks = search(state['contract_id'],QUERIES[stage]+' condições contratuais texto original',8)
                response, _ = structured(SCHEMAS[stage],RULES+'\nTerceiro parecer independente. '+prompt_for(stage),{'chunks':chunks},config)
                independent[stage] = supported(stage,response,chunks)
            except Exception as exc:
                errors.append(f'audit.opinion.{stage}: {type(exc).__name__}')

        return {'independent':independent,'errors':errors}

    violations = policy_violations(state.get('stages',{}))
 
    from app.governance.evidence import normalize
    for stage, result in state.get('stages',{}).items():
        entries = [e for values in result.get('evidence',{}).values() for e in values]
        chunks = {c['chunk_id']:c for c in fetch_chunks(state['contract_id'],[e['chunk_id'] for e in entries])}
        for entry in entries:
            chunk = chunks.get(entry['chunk_id'])
            if not chunk or normalize(entry['quote']) not in normalize(chunk['text']):
                violations.append(f'{stage}.{entry["field"]}: citação não encontrada no contrato.')

    try:
        decision, _ = structured(AuditDecision,RULES+'\nAudite fidelidade às instruções, escopo da série e relação entre cada valor e sua citação. Liste apenas violações concretas. Se não houver, lista vazia. Não invente restrições.',
                                 {'stages':state.get('stages',{})},config)
        violations.extend(decision.violations)
    except Exception as exc:
        violations.append(f'Auditoria indisponível: {type(exc).__name__}.')
    return {'audit':{'passed':not violations,'violations':list(dict.fromkeys(violations))}}


builder = StateGraph(AuditState)
builder.add_node('instruction_fidelity', inspect)
builder.add_edge(START,'instruction_fidelity')
builder.add_edge('instruction_fidelity', END)
audit_graph = builder.compile()