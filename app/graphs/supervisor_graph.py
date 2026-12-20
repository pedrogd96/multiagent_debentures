from langchain_core.runnables import RunnableConfig
from typing import TypedDict
from uuid import uuid4, UUID
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from app.models.contracts import STAGES, RouteDecision, ContractResult
from app.tools.agent_tools import execute_extraction_agent, execute_validation_agent, execute_audit_agent
from app.agents.llm_service import structured
from app.services.vector_store_service import contract_exists
from app.services.run_log import log_event
from app.governance.consensus import resolve
from app.governance.review import verify, apply_edits


class SupervisorInput(TypedDict):
    contract_id: str


class SupervisorState(TypedDict, total=False):
    contract_id: str
    status: str
    stages: dict
    independent: dict
    findings: list[dict]
    finding_history: list[dict]
    a2a: list[dict]
    errors: list[str]
    rounds: int
    route: dict
    consensus: list[dict]
    audit: dict
    review_id: str
    review: dict
    review_rounds: int
    trajectory: list[dict]
    result: dict


def event(state, name, **details):
    log_event(state['contract_id'],name,**details)
    return [*state.get('trajectory',[]),{'node':name,**details}]


def initialize(state):
    contract_id = str(UUID(state['contract_id']))
    if not contract_exists(contract_id):
        raise ValueError('Contrato não indexado ou modelo de embeddings incompatível.')

    return {'contract_id':contract_id,'status':'RUNNING','stages':{},'independent':{},'findings':[],
            'finding_history':[],'a2a':[],'errors':[],'rounds':0,'consensus':[],'audit':{},
            'review':{},'review_rounds':0,'trajectory':[],'result':{}}


def extract(state, config: RunnableConfig):
    target = [state['route']['stage']] if state['rounds'] else list(STAGES)
    try:
        output = execute_extraction_agent.invoke({'contract_id':state['contract_id'],'target_stages':target,
                                                  'focus':state.get('route',{}).get('reason','')},config=config)
        stages = {**state['stages'],**output.get('stages',{})}

        return {'stages':stages,'errors':[*state['errors'],*output.get('errors',[])],
                'trajectory':event(state,'extração',stages=target)}
    except Exception as exc:
        return {'errors':[*state['errors'],f'extraction: {type(exc).__name__}'], 'trajectory':event(state,'falha_extração')}


def validate(state, config: RunnableConfig):
    try:
        output = execute_validation_agent.invoke({'contract_id':state['contract_id'],'stages':state['stages']},config=config)
        findings = output.get('findings',[])

        return {'independent':output.get('independent',{}),'findings':findings,
                'finding_history':[*state['finding_history'],{'round':state['rounds'],'findings':findings,'proposals':output.get('independent',{}),'extraction':state['stages']}],
                'a2a':[*state['a2a'],output['a2a']] if output.get('a2a') else state['a2a'],
                'errors':[*state['errors'],*output.get('errors',[])], 'trajectory':event(state,'validação',findings=len(findings))}
    except Exception as exc:
        return {'errors':[*state['errors'],f'validation: {type(exc).__name__}'],'trajectory':event(state,'falha_validação')}


def route(state, config: RunnableConfig):
    findings = state['findings']
    if state['errors'] or not findings:
        decision = {'action':'AUDIT','stage':'identification','reason':'Falha operacional ou ausência de divergências.'}
    else:
        try:
            parsed, _ = structured(RouteDecision,
                 'Você é o roteador supervisor. Classifique as divergências. REEXTRACT para campo ausente, REVALIDATE para evidência insuficiente, CONSENSUS para interpretações concorrentes, AUDIT para violação de instruções, HUMAN se impossível. Escolha uma etapa afetada. Não modifique dados.',
                 {'findings':findings,'rounds':state['rounds']},config)
            decision = parsed.model_dump()
        except Exception:
            decision = {'action':'CONSENSUS','stage':findings[0]['stage'],'reason':'Fallback do roteador.'}
        if decision['stage'] not in {f['stage'] for f in findings}:
            decision['stage'] = findings[0]['stage']
        if decision['action'] == 'AUDIT' and any(f['kind']=='conflict' for f in findings):
            decision['action'] = 'CONSENSUS'
        if state['rounds'] >= 1 and decision['action'] in {'REEXTRACT','REVALIDATE'}:
            decision['action'] = 'CONSENSUS'
        if decision['action'] == 'HUMAN':
            decision['action'] = 'CONSENSUS' if any(f['kind']=='conflict' for f in findings) else 'AUDIT'

    rounds = state['rounds'] + int(decision['action'] in {'REEXTRACT','REVALIDATE'})
    return {'route':decision, 'rounds':rounds, 'trajectory':event(state, 'roteamento', action=decision['action'], stage=decision['stage'])}


def consensus(state, config: RunnableConfig):
    try:
        targets = sorted({f['stage'] for f in state['findings'] if f['stage'] in STAGES})
        output = execute_audit_agent.invoke({'contract_id':state['contract_id'],'stages':{},'mode':'opinion','target_stages':targets},config=config)
        stages, decisions = resolve(state['stages'],state['independent'],output.get('independent',{}),state['findings'])

        return {'stages':stages,'consensus':decisions,'errors':[*state['errors'],*output.get('errors',[])],
                'trajectory':event(state,'consenso',accepted=sum(d['accepted'] for d in decisions))}
    except Exception as exc:
        return {'errors':[*state['errors'],f'consensus: {type(exc).__name__}'],'trajectory':event(state,'falha_consenso')}


def audit(state, config: RunnableConfig):
    try:
        output = execute_audit_agent.invoke({'contract_id':state['contract_id'],'stages':state['stages'],'mode':'audit','target_stages':[]},config=config)
        audit_result = output['audit']
    except Exception as exc:
        audit_result = {'passed':False,'violations':[f'Auditoria indisponível: {type(exc).__name__}']}
    if state['errors']:
        audit_result['passed'] = False
        audit_result['violations'].append('Falha operacional registrada: inicie nova análise após corrigir a causa.')
    if set(state['stages']) != set(STAGES):
        audit_result['passed'] = False
        audit_result['violations'].append('Nem todas as etapas de extração foram concluídas.')

    return {'audit':audit_result,'trajectory':event(state,'auditoria',passed=audit_result['passed'])}


def prepare_review(state):
    return {'review_id':str(uuid4()),'status':'WAITING_REVIEW','trajectory':event(state,'checkpoint_humano')}


def human_review(state):
    envelope = interrupt({'review_id':state['review_id'],'contract_id':state['contract_id'],
        'stages':state['stages'],'findings':state['findings'],'consensus':state['consensus'],'audit':state['audit'],
        'allowed':['APPROVE','REJECT','EDIT'] if state['review_rounds'] < 1 else ['APPROVE','REJECT']})
    try:
        decision, payload = verify(envelope,state['review_id'],state['contract_id'])
        if decision.decision == 'EDIT':
            if state['review_rounds'] >= 1 or not decision.edits:
                raise ValueError('Limite de edição atingido ou edição vazia.')
            updated = apply_edits(state['contract_id'],state['stages'],decision.edits)
            return {'stages':updated,'review':payload,'review_rounds':state['review_rounds']+1,'status':'EDITED',
                    'trajectory':event(state,'edição_humana',reviewer=payload['reviewer'])}
        status = 'REJECTED' if decision.decision == 'REJECT' else 'REVIEWED'
        return {'review':payload,'status':status,'trajectory':event(state,'decisão_humana',decision=decision.decision,reviewer=payload['reviewer'])}
    except Exception as exc:
        return {'review':{},'status':'NEEDS_REVIEW','errors':[*state['errors'],f'review: {type(exc).__name__}'],
                'trajectory':event(state,'revisão_inválida')}


def finalize(state):
    status = state['status']
    if status == 'REVIEWED':
        complete = set(state['stages']) == set(STAGES) and all(not s['missing_fields'] for s in state['stages'].values())
        status = 'APPROVED' if complete and state['audit'].get('passed') and not state['errors'] else 'NEEDS_REVIEW'
    result = ContractResult(contract_id=state['contract_id'],status=status,stages=state['stages'],
         findings=state['findings'],consensus=state['consensus'],audit=state['audit'],review=state.get('review') or None,errors=state['errors'])
    return {'status':status,'result':result.model_dump(mode='json'),'trajectory':event(state,'finalização',status=status)}


builder = StateGraph(SupervisorState,input_schema=SupervisorInput)
for name,fn in [('initialize',initialize),('extract',extract),('validate',validate),('route',route),('consensus',consensus),
                ('audit',audit),('prepare_review',prepare_review),('human_review',human_review),('finalize',finalize)]:
    builder.add_node(name,fn)
builder.add_edge(START,'initialize')
builder.add_edge('initialize','extract')
builder.add_edge('extract','validate')
builder.add_conditional_edges('validate', lambda s:'audit' if s.get('status')=='EDITED' else 'route', {'audit':'audit', 'route':'route'})
builder.add_conditional_edges('route', lambda s:s['route']['action'], {'REEXTRACT':'extract', 'REVALIDATE':'validate', 'CONSENSUS':'consensus', 'AUDIT':'audit'})
builder.add_edge('consensus','audit')
builder.add_edge('audit','prepare_review')
builder.add_edge('prepare_review','human_review')
builder.add_conditional_edges('human_review',lambda s:'validate' if s['status']=='EDITED' else 'finalize',{'validate':'validate','finalize':'finalize'})
builder.add_edge('finalize',END)
graph = builder.compile()