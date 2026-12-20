from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from app.graphs.extraction_graph import graph as extraction_graph
from app.agents.audit_agent import audit_graph
from app.interoperability.a2a_adapter import delegate_validation


@tool
def execute_extraction_agent(contract_id: str, target_stages: list[str], focus: str, config: RunnableConfig) -> dict:
    """Delega extração de parâmetros financeiros ao subgrafo especializado."""
    return extraction_graph.invoke({'contract_id':contract_id,'target_stages':target_stages,'focus':focus},config=config)


@tool
def execute_validation_agent(contract_id: str, stages: dict, config: RunnableConfig) -> dict:
    """Delega validação independente via mensagem e tarefa A2A."""
    return delegate_validation({'contract_id':contract_id,'stages':stages},config)


@tool
def execute_audit_agent(contract_id: str, stages: dict, mode: str, target_stages: list[str], config: RunnableConfig) -> dict:
    """Delega auditoria de instruções ou terceiro parecer independente ao subgrafo."""
    return audit_graph.invoke({'contract_id':contract_id,'stages':stages,'mode':mode,'target_stages':target_stages},config=config)
