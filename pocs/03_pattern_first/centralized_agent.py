import time
from pydantic import BaseModel
from app.agents.llm_service import structured
from pocs.common import clauses,report

class Answer(BaseModel):
    possui_correcao_monetaria:bool|None=None
    justification:str
    clause_ids:list[str]
    violations:list[str]

if __name__=='__main__':
    start=time.monotonic()
    result, usage=structured(Answer,'Em uma única chamada, extraia o campo de correção monetária, revise a própria resposta e audite a fidelidade à Primeira Série. Cite cláusulas. Não invente.', {'chunks':clauses()})
    report('centralized_pattern', result.model_dump(), start, usage, llm_calls=1, correct=result.possui_correcao_monetaria is False)
