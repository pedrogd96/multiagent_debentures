import json
import logging
import time

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

from app.config import setting, required


logger = logging.getLogger("debenture.llm")


def model():
    model_name = setting("OPENAI_MODEL", "gpt-4o-mini")

    model_options = {
        "model": model_name,
        "api_key": required("OPENAI_API_KEY"),
        "temperature": 0,
        "timeout": float(
            setting("OPENAI_TIMEOUT_SECONDS", "120")
        ),
        "max_tokens": int(
            setting("OPENAI_MAX_OUTPUT_TOKENS", "4096")
        ),
        "max_retries": 2,
        "use_responses_api": False
    }

    if model_name.startswith("gpt-6-luna"):
        model_options["reasoning_effort"] = "none"

    return ChatOpenAI(**model_options)


def as_json(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def structured(schema, system, payload, config=None):
    start = time.monotonic()
    logger.info("Iniciando chamada estruturada: %s.", schema.__name__)

    structured_model = model().with_structured_output(schema, method="function_calling", strict=False, include_raw=True)

    result = structured_model.invoke(
        [
            SystemMessage(content=system),
            HumanMessage(content=as_json(payload))
        ],
        config=config
    )

    if (result.get("parsed") is None or result.get("parsing_error")):
        logger.error("Falha na estruturação da resposta: %s", result.get("parsing_error"))
        raise ValueError("Resposta estruturada inválida da LLM.")

    raw = result["raw"]
    usage = raw.usage_metadata or {}
    logger.info("Chamada concluída: %.2fs | tokens=%s.", time.monotonic() - start, usage)
    return result["parsed"], dict(usage)