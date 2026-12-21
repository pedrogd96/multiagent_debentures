from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from app.graphs.extraction_graph import graph as extraction_graph
from app.agents.audit_agent import audit_graph
from app.interoperability.a2a_adapter import delegate_validation


@tool
def execute_extraction_agent(contract_id: str, target_stages: list[str], focus: str, config: RunnableConfig, previous_stages: dict | None = None) -> dict:
    """Delega extração de parâmetros financeiros ao subgrafo especializado."""
    return extraction_graph.invoke({'contract_id':contract_id,'target_stages':target_stages,'focus':focus,'previous_stages':previous_stages or {}},config=config)


@tool
def execute_validation_agent(contract_id: str, stages: dict, config: RunnableConfig, target_stages: list[str] | None = None) -> dict:
    """Delega validação independente via mensagem e tarefa A2A."""
    payload = {'contract_id':contract_id,'stages':stages}
    if target_stages is not None:
        payload['target_stages'] = target_stages
    return delegate_validation(payload,config)


@tool
def execute_audit_agent(contract_id: str, stages: dict, mode: str, target_stages: list[str], config: RunnableConfig, findings: list[dict] | None = None, consensus: list[dict] | None = None, source_chunk_ids: dict[str,list[str]] | None = None) -> dict:
    """Delega auditoria de instruções ou terceiro parecer independente ao subgrafo."""
    return audit_graph.invoke({'contract_id':contract_id,'stages':stages,'mode':mode,'target_stages':target_stages,'findings':findings or [],'consensus':consensus or [],'source_chunk_ids':source_chunk_ids or {}},config=config)
