import asyncio
import json
import time

from agents import Agent, ModelSettings, OpenAIChatCompletionsModel, RunConfig, Runner, set_tracing_disabled
from openai import AsyncOpenAI

from app.config import required, setting
from pocs.common import clauses, report


TASK = (
    "Verifique se a proposta possui_correcao_monetaria=true é sustentada "
    "pela escritura. Informe o erro e cite a cláusula."
)


async def main():
    start = time.monotonic()
    set_tracing_disabled(True)

    # Reutiliza a configuração da OpenAI definida no .env do projeto.
    model_name = setting("OPENAI_MODEL", "gpt-4o-mini")
    timeout = float(setting("OPENAI_TIMEOUT_SECONDS", "120"))
    max_tokens = int(setting("OPENAI_MAX_OUTPUT_TOKENS", "4096"))

    # Utiliza a API oficial da OpenAI, sem depender do Ollama.
    client = AsyncOpenAI(
        api_key=required("OPENAI_API_KEY"),
        base_url="https://api.openai.com/v1",
        timeout=timeout,
        max_retries=2,
    )

    try:
        # Mantém a mesma API e os parâmetros utilizados na POC do LangGraph.
        model = OpenAIChatCompletionsModel(model=model_name, openai_client=client)
        model_settings = ModelSettings(temperature=0, max_tokens=max_tokens)

        specialist = Agent(
            name="Validation Agent",
            instructions=(
                "Validador financeiro independente. Retorne JSON com "
                "violations, citando as cláusulas. Não invente."
            ),
            model=model,
            model_settings=model_settings,
        )

        manager = Agent(
            name="Supervisor",
            instructions=(
                "Delegue a tarefa ao especialista com todas as cláusulas "
                "e devolva sua resposta JSON sem alterações."
            ),
            model=model,
            model_settings=model_settings,
            tools=[
                specialist.as_tool(
                    tool_name="delegate_validation",
                    tool_description=(
                        "Valida a interpretação financeira do contrato"
                    )
                )
            ]
        )

        # Preserva a tarefa e as cláusulas utilizadas na comparação original.
        payload = json.dumps({"task": TASK, "chunks": clauses()}, ensure_ascii=False)
        result = await Runner.run(manager, payload, max_turns=4, run_config=RunConfig(tracing_disabled=True))
        usage = result.context_wrapper.usage

        # Registra as métricas e o modelo configurado para a comparação.
        report(
            "openai_agents_orchestrator",
            {"output": result.final_output},
            start,
            {
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "total_tokens": usage.total_tokens
            },
            llm_calls=usage.requests,
            delegated=any(
                getattr(item, "type", "") == "tool_call_item" for item in result.new_items
            ),
            model=model_name
        )

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())