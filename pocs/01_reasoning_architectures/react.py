import time
from typing import TypedDict, Annotated
from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import START,END,StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from app.agents.llm_service import model, as_json
from pocs.common import clauses, lookup, extract, report, total_usage
import json

class State(TypedDict,total=False):
    messages: Annotated[list[AnyMessage],add_messages]
    chunks: list[dict]
    searches: int
    usage: list[dict]
    result: dict

@tool
def retrieve_clauses(query:str)->str:
    """Recupera cláusulas do corpus fixo da escritura."""
    return as_json(lookup(query))


def reason(state):
    from langchain_core.messages import AIMessage

    if state['searches']>=3:
        return {'messages':[AIMessage(content='PRONTO')]}
    
    response=model().bind_tools([retrieve_clauses]).invoke([SystemMessage(content='Busque evidências de juros e correção da Primeira Série. Use uma ferramenta por turno ou responda PRONTO.'),HumanMessage(content=as_json(state['chunks'])),*state['messages']])
    
    if len(response.tool_calls)>1:
        response=response.model_copy(update={'tool_calls':response.tool_calls[:1],'additional_kwargs':{}})

    return {'messages':[response],'usage':[*state['usage'],dict(response.usage_metadata or {})]}


def collect(state):
    found=json.loads(state['messages'][-1].content)
    chunks={c['chunk_id']:c for c in [*state['chunks'], *found]}
    return {'chunks':list(chunks.values()), 'searches':state['searches']+1}


def finish(state):
    result,usage=extract(state['chunks'])
    return {'result':result,'usage':[*state['usage'],usage]}


def run():
    builder=StateGraph(State)
    builder.add_node('reason', reason);
    builder.add_node('tools', ToolNode([retrieve_clauses]));
    builder.add_node('collect', collect);
    builder.add_node('finish', finish);
    builder.add_edge(START, 'reason');
    builder.add_conditional_edges('reason', tools_condition, {'tools':'tools', END:'finish'});
    builder.add_edge('tools', 'collect');
    builder.add_edge('collect', 'reason');
    builder.add_edge('finish', END)
    return builder.compile().invoke({'messages':[], 'chunks':lookup('remuneração juros Taxa DI primeira série'), 'searches':0, 'usage':[]})

if __name__=='__main__':
    start=time.monotonic();
    state=run();
    report('react', state['result'], start, total_usage(state['usage']), llm_calls=len(state['usage']), additional_searches=state['searches'])