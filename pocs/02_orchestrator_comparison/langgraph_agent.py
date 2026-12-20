import time
from typing import TypedDict
from langgraph.graph import START, END, StateGraph
from langchain_core.tools import tool
from app.agents.llm_service import structured
from app.models.contracts import AuditDecision
from pocs.common import clauses, report, total_usage

TASK='Verifique se a proposta possui_correcao_monetaria=true é sustentada pela escritura. Informe o erro e cite a cláusula.'

class State(TypedDict,total=False):
    task:str
    result:dict
    usage:list[dict]


def validate(state):
    result,usage=structured(AuditDecision,'Validador financeiro independente. Liste violações e as cláusulas. Se não houver, lista vazia.',{'task':state['task'],'chunks':clauses()})
    return {'result':result.model_dump(), 'usage':[usage]}

builder=StateGraph(State);
builder.add_node('validate', validate);
builder.add_edge(START, 'validate');
builder.add_edge('validate', END)
validation_graph=builder.compile()

@tool
def delegate_validation(task:str)->dict:
    """Delega análise independente ao especialista."""
    return validation_graph.invoke({'task':task})


def supervisor(state):
    output=delegate_validation.invoke({'task':state['task']})
    return {'result':output['result'],'usage':output['usage']}

if __name__=='__main__':
    start=time.monotonic();
    graph=StateGraph(State);
    graph.add_node('supervisor', supervisor);
    graph.add_edge(START, 'supervisor');
    graph.add_edge('supervisor', END)
    state=graph.compile().invoke({'task':TASK});
    report('langgraph_orchestrator', state['result'], start, total_usage(state['usage']), llm_calls=len(state['usage']), delegated=True)
