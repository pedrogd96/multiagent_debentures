import time
from typing import TypedDict
from pydantic import BaseModel
from langchain_core.tools import tool
from langgraph.graph import StateGraph,START,END
from app.agents.llm_service import structured
from pocs.common import clauses, report, total_usage

class Answer(BaseModel):
    possui_correcao_monetaria:bool|None=None
    justification:str
    clause_ids:list[str]
    violations:list[str]

class State(TypedDict,total=False):
    role:str
    result:dict
    usage:list[dict]
    proposals:list[dict]


def specialist(state):
    answer,usage=structured(Answer,'Especialista independente de '+state['role']+'. Interprete a correção monetária da Primeira Série e cite cláusulas. Não invente.',{'chunks':clauses()})
    return {'result':answer.model_dump(),'usage':[usage]}

builder=StateGraph(State);
builder.add_node('specialist',specialist);
builder.add_edge(START,'specialist');
builder.add_edge('specialist',END);
agent=builder.compile()

@tool
def delegate(role:str)->dict:
    """Executa um especialista isolado como ferramenta do supervisor."""
    return agent.invoke({'role':role})


def supervisor(state):
    results=[delegate.invoke({'role':role}) for role in ['extração','validação','auditoria']]
    proposals=[r['result'] for r in results]
    valid_ids={c['chunk_id'] for c in clauses()}
    scores={True:0,False:0}

    for proposal,weight in zip(proposals,[35,40,25]):
        value=proposal['possui_correcao_monetaria']
        if value is not None and proposal['clause_ids'] and set(proposal['clause_ids'])<=valid_ids:
            scores[value]+=weight

    winner=max(scores,key=scores.get)
    return {'result':{'possui_correcao_monetaria':winner if scores[winner]>=65 else None,'scores':scores,'review_required':True},'proposals':proposals,'usage':[u for r in results for u in r['usage']]}

if __name__=='__main__':
    start=time.monotonic();
    graph=StateGraph(State);
    graph.add_node('supervisor', supervisor);
    graph.add_edge(START,'supervisor');
    graph.add_edge('supervisor', END)
    state=graph.compile().invoke({'role':'supervisor'});
    report('hierarchical_pattern', state['result'], start, total_usage(state['usage']), llm_calls=len(state['usage']), proposals=state['proposals'], correct=state['result']['possui_correcao_monetaria'] is False)