import time
from typing import TypedDict
from pydantic import BaseModel
from langgraph.graph import StateGraph,START,END
from app.agents.llm_service import structured
from pocs.common import lookup, extract, report, total_usage

class Feedback(BaseModel):
    accepted: bool
    reflection: str
    query: str

class State(TypedDict,total=False):
    chunks:list[dict]
    result:dict
    reflections:list[str]
    usage:list[dict]
    revisions:int
    accepted:bool


def generate(state):
    result, usage=extract(state['chunks'],'\n'.join(state['reflections']))
    return {'result':result, 'usage':[*state['usage'], usage]}


def reflect(state):
    feedback, usage=structured(Feedback, 'Avalie criticamente o resultado com as evidências. Identifique erro ou ausência, proponha consulta. Não use respostas de referência.', {'result':state['result'], 'chunks':state['chunks']})
    chunks={c['chunk_id']:c for c in [*state['chunks'], *lookup(feedback.query)]}
    return {'reflections':[*state['reflections'], feedback.reflection], 'accepted':feedback.accepted, 'chunks':list(chunks.values()), 'usage':[*state['usage'],usage], 'revisions':state['revisions']+1}


def run():
    builder=StateGraph(State);
    builder.add_node('generate', generate);
    builder.add_node('reflect', reflect)
    builder.add_edge(START, 'generate');
    builder.add_conditional_edges('generate', lambda s:'reflect' if s['revisions']<2 else END, {'reflect':'reflect', END:END});
    builder.add_conditional_edges('reflect', lambda s:END if s['accepted'] else 'generate', {'generate':'generate', END:END})
    return builder.compile().invoke({'chunks':lookup('remuneração juros Taxa DI primeira série'), 'reflections':[], 'usage':[], 'revisions':0})

if __name__=='__main__':
    start=time.monotonic();
    state=run();
    report('reflexion', state['result'], start, total_usage(state['usage']), llm_calls=len(state['usage']), reflections=state['reflections'])