import asyncio
import json
import time
from agents import Agent, Runner, OpenAIChatCompletionsModel, set_tracing_disabled, RunConfig
from openai import AsyncOpenAI
from app.config import setting
from pocs.common import clauses, report

TASK='Verifique se a proposta possui_correcao_monetaria=true é sustentada pela escritura. Informe o erro e cite a cláusula.'

async def main():
    start=time.monotonic()
    set_tracing_disabled(True)
    client=AsyncOpenAI(base_url=setting('OLLAMA_BASE_URL', 'http://localhost:11434').rstrip('/')+'/v1', api_key='ollama', timeout=float(setting('OLLAMA_TIMEOUT_SECONDS','180')))
 
    try:
        model=OpenAIChatCompletionsModel(model=setting('OLLAMA_MODEL','qwen2.5:7b'), openai_client=client)
        specialist=Agent(name='Validation Agent', instructions='Validador financeiro independente. Retorne JSON com violations, citando as cláusulas. Não invente.', model=model)
        manager=Agent(name='Supervisor', instructions='Delegue a tarefa ao especialista com todas as cláusulas e devolva sua resposta JSON sem alterações.', model=model,
                      tools=[specialist.as_tool(tool_name='delegate_validation', tool_description='Valida a interpretação financeira do contrato')])
        result=await Runner.run(manager, json.dumps({'task':TASK, 'chunks':clauses()}, ensure_ascii=False), max_turns=4, run_config=RunConfig(tracing_disabled=True))
        usage=result.context_wrapper.usage
        report('openai_agents_orchestrator', {'output':result.final_output}, start, {'input_tokens':usage.input_tokens, 'output_tokens':usage.output_tokens, 'total_tokens':usage.total_tokens}, llm_calls=usage.requests, delegated=any(getattr(i,'type','')=='tool_call_item' for i in result.new_items))
    finally:
        await client.close()

if __name__=='__main__':
    asyncio.run(main())