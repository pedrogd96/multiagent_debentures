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
from app.governance.evidence import has_value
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
                                                  'focus':state.get('route',{}).get('reason',''),
                                                  'previous_stages':state['stages']},config=config)
        stages = {**state['stages'],**output.get('stages',{})}
        # Mantém o histórico de divergências para que uma nova proposta não o apague.
        return {'stages':stages,'errors':[*state['errors'],*output.get('errors',[])],
                'trajectory':event(state,'extração',stages=target)}
    except Exception as exc:
        return {'errors':[*state['errors'],f'extraction: {type(exc).__name__}'], 'trajectory':event(state,'falha_extração')}


def validate(state, config: RunnableConfig):
    try:
        # Uma nova rodada valida somente a etapa encaminhada pelo supervisor.
        target = ([state['route']['stage']] if state['rounds'] and state.get('status')!='EDITED'
                  else list(STAGES))
        output = execute_validation_agent.invoke({'contract_id':state['contract_id'],'stages':state['stages'],
                                                  'target_stages':target},config=config)
        findings = [f for f in state.get('findings',[]) if f['stage'] not in target] + output.get('findings',[])
        independent = {**{k:v for k,v in state.get('independent',{}).items() if k not in target},
                       **output.get('independent',{})}
        return {'independent':independent,'findings':findings,
                'finding_history':[*state['finding_history'],{'round':state['rounds'],'findings':findings,'proposals':output.get('independent',{}),'extraction':state['stages']}],
                'a2a':[*state['a2a'],output['a2a']] if output.get('a2a') else state['a2a'],
                'errors':[*state['errors'],*output.get('errors',[])], 'trajectory':event(state,'validação',findings=len(findings))}
    except Exception as exc:
        return {'errors':[*state['errors'],f'validation: {type(exc).__name__}'],'trajectory':event(state,'falha_validação')}


def route(state, config: RunnableConfig):
    # O roteador interpreta a natureza da divergência; a política limita destinos e ciclos.
    findings = state['findings']
    if state['errors'] or not findings:
        decision = {'action':'AUDIT','stage':'identification','reason':'Falha operacional ou ausência de divergências.'}
    else:
        try:
            parsed, _ = structured(RouteDecision,
                 'Você é o roteador supervisor. Classifique as divergências. REEXTRACT para campo ausente, REVALIDATE para campo não confirmado (unconfirmed, não significa erro), CONSENSUS para interpretações concorrentes, AUDIT para violação de instruções, HUMAN se impossível. Escolha uma etapa afetada. Não modifique dados.',
                 {'findings':findings,'rounds':state['rounds']},config)
            decision = parsed.model_dump()
        except Exception:
            decision = {'action':'CONSENSUS','stage':findings[0]['stage'],'reason':'Fallback do roteador.'}
        if decision['stage'] not in {f['stage'] for f in findings}:
            decision['stage'] = findings[0]['stage']
        divergent = any(f['kind']=='conflict' or
                        (f['kind'] in {'missing','unsupported'} and has_value(f.get('proposed_value'))) for f in findings)
        if decision['action'] == 'AUDIT' and divergent:
            decision['action'] = 'CONSENSUS'
        if state['rounds'] >= 1 and decision['action'] in {'REEXTRACT','REVALIDATE'}:
            decision['action'] = 'CONSENSUS'
        if decision['action'] == 'HUMAN':
            decision['action'] = 'CONSENSUS' if divergent else 'AUDIT'
    rounds = state['rounds'] + int(decision['action'] in {'REEXTRACT','REVALIDATE'})
    return {'route':decision,'rounds':rounds,'trajectory':event(state,'roteamento',action=decision['action'],stage=decision['stage'])}


def consensus(state, config: RunnableConfig):
    try:
        # A mera abstenção vai para a auditoria de evidência, não para uma votação.
        eligible = [f for f in state['findings'] if f['stage'] in STAGES and f['field'] != 'policy'
                    and (f['kind']=='conflict' or
                         (f['kind'] in {'missing','unsupported'} and has_value(f.get('proposed_value'))))]
        targets = sorted({f['stage'] for f in eligible})
        if not targets:
            return {'trajectory':event(state,'consenso',accepted=0)}
        source_ids = {}
        for stage in targets:
            fields = {f['field'] for f in eligible if f['stage']==stage}
            source_ids[stage] = list(dict.fromkeys(
                e['chunk_id']
                for results in (state['stages'],state['independent'])
                for field,entries in results.get(stage,{}).get('evidence',{}).items()
                if field in fields for e in entries
            ))
        output = execute_audit_agent.invoke({'contract_id':state['contract_id'],'stages':{},
                                             'mode':'opinion','target_stages':targets,'source_chunk_ids':source_ids},config=config)
        stages, decisions = resolve(state['stages'],state['independent'],output.get('independent',{}),eligible)
        return {'stages':stages,'consensus':decisions,'errors':[*state['errors'],*output.get('errors',[])],
                'trajectory':event(state,'consenso',accepted=sum(d['accepted'] for d in decisions))}
    except Exception as exc:
        return {'errors':[*state['errors'],f'consensus: {type(exc).__name__}'],'trajectory':event(state,'falha_consenso')}


def audit(state, config: RunnableConfig):
    try:
        output = execute_audit_agent.invoke({'contract_id':state['contract_id'],'stages':state['stages'],'mode':'audit','target_stages':[],'findings':state['findings'],
                                             'consensus':state['consensus']},config=config)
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
    # A interrupção é persistida antes de receber uma decisão; nenhuma escrita ocorre antes dela.
    envelope = interrupt({'review_id':state['review_id'],'contract_id':state['contract_id'],
        'stages':state['stages'],'findings':state['findings'],'consensus':state['consensus'],'audit':state['audit'],
        'allowed':['APPROVE','REJECT','EDIT'] if state['review_rounds'] < 1 else ['APPROVE','REJECT']})
    try:
        decision, payload = verify(envelope,state['review_id'],state['contract_id'])
        if decision.decision == 'EDIT':
            if state['review_rounds'] >= 1 or not decision.edits:
                raise ValueError('Limite de edição atingido ou edição vazia.')
            updated = apply_edits(state['contract_id'],state['stages'],decision.edits)
            return {'stages':updated,'review':payload,'review_rounds':state['review_rounds']+1,'status':'EDITED','consensus':[],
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
builder.add_conditional_edges('validate',lambda s:'audit' if s.get('status')=='EDITED' else 'route',{'audit':'audit','route':'route'})
builder.add_conditional_edges('route',lambda s:s['route']['action'],{'REEXTRACT':'extract','REVALIDATE':'validate','CONSENSUS':'consensus','AUDIT':'audit'})
builder.add_edge('consensus','audit')
builder.add_edge('audit','prepare_review')
builder.add_edge('prepare_review','human_review')
builder.add_conditional_edges('human_review',lambda s:'validate' if s['status']=='EDITED' else 'finalize',{'validate':'validate','finalize':'finalize'})
builder.add_edge('finalize',END)
# O Agent Server fornece o checkpointer. O script standalone fornece PostgresSaver.
graph = builder.compile()
