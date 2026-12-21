from langchain_core.runnables import RunnableConfig
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from app.graphs.stage_graph import stage_graph
from app.models.contracts import STAGES
from app.services.run_log import log_event


class ExtractionState(TypedDict, total=False):
    contract_id: str
    target_stages: list[str]
    focus: str
    stages: dict
    previous_stages: dict
    errors: list[str]


def extract_stage(stage):
    def node(state, config: RunnableConfig):
        if stage not in state.get('target_stages', list(STAGES)):
            return {}
        log_event(state['contract_id'], 'Iniciando etapa do extrator', stage=stage)
        try:
            result = stage_graph.invoke({'contract_id':state['contract_id'], 'stage':stage,'focus':state.get('focus',''),
                                         'previous_result':state.get('previous_stages',{}).get(stage,{})}, config=config)
            update = {}
            if result.get('result'):
                update['stages'] = {**state.get('stages',{}),stage:result['result']}
            if result.get('error'):
                update['errors'] = [*state.get('errors',[]),f"{stage}: {result['error']}"]
            return update
        except Exception as exc:
            log_event(state['contract_id'], 'Falha na etapa de extração', stage=stage, error=type(exc).__name__)
            return {'errors':[*state.get('errors',[]), f'{stage}: {type(exc).__name__}']}
    return node


builder = StateGraph(ExtractionState)
previous = START
for stage in STAGES:
    builder.add_node(stage, extract_stage(stage))
    builder.add_edge(previous, stage)
    previous = stage
builder.add_edge(previous, END)
graph = builder.compile()
