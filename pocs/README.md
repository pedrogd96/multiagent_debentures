# POCs independentes

Execute da raiz com `python -m pocs.01_reasoning_architectures.react` (módulos com nome iniciado por número são aceitos por `-m`; não use `import` convencional desses diretórios). Todas usam cláusulas do MVP fornecido e não dependem de Supabase, OCR ou Agent Server. Cada execução salva o resultado real em `pocs/results/`. Não há resultados pré-fabricados.

## 01 — ReAct x Reflexion

```powershell
python -m pocs.01_reasoning_architectures.react
python -m pocs.01_reasoning_architectures.reflexion
```

Mesmo corpus e modelo; busca lexical fixa apenas para controlar a variável arquitetura. ReAct usa ToolNode; Reflexion mantém feedback e revisa até duas vezes. Compare acertos, campos ausentes, tokens e latência; são orçamentos de chamadas diferentes (registre-os). O padrão ouro parcial provém das cláusulas 4.2.1–4.4.1. Acrescente casos IPCA e prefixado validados manualmente para uma conclusão generalizável.

## 02 — LangGraph x OpenAI Agents SDK

```powershell
python -m pocs.02_orchestrator_comparison.langgraph_agent
pip install -r pocs/02_orchestrator_comparison/requirements.txt
python -m pocs.02_orchestrator_comparison.openai_agents_sdk
```

Ambos delegam a validação de uma proposta propositalmente incorreta. LangGraph usa delegação explícita a um StateGraph encapsulado em ferramenta; SDK usa Agent.as_tool e decisão do manager. Compare execução, chamada efetiva ao especialista, saída e observabilidade. O SDK usa `/v1` do Ollama, não API comercial. Se tool calling falhar, registre a incompatibilidade; não substitua silenciosamente o modelo. O SDK pode exigir ambiente Python 3.12 separado. As métricas não são um benchmark puro do framework, pois as políticas de delegação diferem.

## 03 — Pattern-First

```powershell
python -m pocs.03_pattern_first.centralized_agent
python -m pocs.03_pattern_first.hierarchical_agent
```

Compara um único ponto de raciocínio com especialistas encapsulados em ferramentas e consenso. O protótipo verifica IDs, não toda a fidelidade semântica; a aplicação principal é mais restritiva. Registre resultados, votos, limitações e justifique a hierarquia. A POC constitui a comparação representativa antes/depois, não uma versão histórica implantada.
