from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4
from a2a.types import AgentCard, Message, Task, Artifact
from langsmith import traceable, get_current_run_tree, tracing_context
from app.agents.validation_agent import validation_graph
from app.config import setting
from app.services.run_log import log_event


CARD = AgentCard.model_validate({
    'protocolVersion':'0.3.0','name':'Validation Agent','description':'Validação financeira independente de escrituras',
    'url':'http://localhost:8000/internal/a2a-not-exposed','version':'1.0.0',
    'capabilities':{'streaming':False,'pushNotifications':False},'defaultInputModes':['application/json'],
    'defaultOutputModes':['application/json'],'skills':[{'id':'validate','name':'Validação contratual','description':'Verifica campos e evidências','tags':['debentures','validation']}]})


def wire(value):
    return value.model_dump(mode='json',by_alias=True,exclude_none=True)


def status(state):
    return {'state':state,'timestamp':datetime.now(timezone.utc).isoformat()}


@traceable(name='a2a_validation_task')
def delegate_validation(payload, config=None):
    card = AgentCard.model_validate(wire(CARD))
    if not any(skill.id == 'validate' for skill in card.skills):
        raise ValueError('Agente não possui a habilidade solicitada.')

    task_id, context_id = str(uuid4()), str(uuid4())
    message = Message.model_validate({'messageId':str(uuid4()),'contextId':context_id,'role':'user','parts':[{'kind':'data','data':payload}]})
    task = Task.model_validate({'id':task_id,'contextId':context_id,'status':status('submitted'),'history':[wire(message)]})
    events = [wire(task)]

    def run():
        with tracing_context(parent=parent):
            decoded = wire(message)['parts'][0]['data']
            return validation_graph.invoke(decoded,config=config)

    parent = get_current_run_tree()
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(run)
    try:
        task = Task.model_validate({**wire(task),'status':status('working')})
        events.append(wire(task))
        output = future.result(timeout=float(setting('A2A_TIMEOUT_SECONDS','600')))
        artifact = Artifact.model_validate({'artifactId':str(uuid4()),'name':'validation_result','parts':[{'kind':'data','data':output}]})
        task = Task.model_validate({**wire(task),'status':status('completed' if not output.get('errors') else 'failed'),'artifacts':[wire(artifact)]})
    except Exception as exc:
        future.cancel()
        output = {'errors':[f'A2A: {type(exc).__name__}'],'findings':[],'independent':{}}
        task = Task.model_validate({**wire(task),'status':status('failed')})
    finally:
        pool.shutdown(wait=False,cancel_futures=True)

    events.append(wire(task))
    log_event(payload['contract_id'],'Tarefa A2A concluída',task_id=task_id,status=wire(task)['status']['state'])
    if wire(task).get('artifacts'):
        output = wire(task)['artifacts'][0]['parts'][0]['data']
    output['a2a'] = {'card':wire(card),'task_id':task_id,'context_id':context_id,
                     'message_id':wire(message)['messageId'],'statuses':[e['status'] for e in events],
                     'artifact_id':wire(task).get('artifacts',[{}])[0].get('artifactId')}

    return output