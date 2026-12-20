# Decisões arquiteturais e roteiro de relatório

## 1 — Agente ao grafo

O agente anterior usava quatro chains LCEL sequenciais e controle Python de buscas complementares, portanto era Chain com roteamento condicional, não um AgentExecutor nem um Router autônomo completo. `stage_graph.py` representa o ciclo ReAct explícito; `extraction_graph.py` coordena as quatro etapas. A busca inicial é fixa, até três adicionais (ToolNode ou fallback determinístico); não há seleção semântica de ferramentas, pois só uma ferramenta RAG. `reason` filtra histórico e limita chunks; a LLM estrutural é separada da LLM de ferramentas. A memória contratual permanece no RAG, enquanto o Agent Server/PostgresSaver mantém o estado e threads. Compare ReAct e Reflexion pela POC 01, não conclua antes dos resultados.

## 2 — Composição multiagente

Supervisor delega a grafos especializados via AgentTools; a validação usa RAG independente, sem receber a interpretação do extrator durante a geração do parecer. O workflow híbrido combina sequência, revisão e hierarquia. Compartilhado: contrato, resultados, citações, divergências, propostas e metadados A2A. Privado: mensagens, consultas intermediárias, prompts e contexto de cada chamada. O histórico de propostas não é apagado quando o extrator é chamado novamente. A LLM decide a categoria/etapa no Agent Router, sob allowlist e orçamento máximo; código controla transições obrigatórias e rejeita finalização sem auditoria. POC 02 compara LangGraph com OpenAI Agents SDK por delegação, código, tracing, latência e controle. Não comparar CrewAI.

## 3 — Interoperabilidade e ética

A2A 0.3 usa modelos do SDK (AgentCard, Message, Task, Artifact) e um executor assíncrono em processo. A troca possui descoberta de habilidade, submissão, status e artefato; o supervisor aguarda o resultado. Não existe transporte JSON-RPC público: a URL no card é um identificador ilustrativo local, não um endpoint acessível. Timeout marca falha; Python não consegue interromper uma thread que já começou, portanto a chamada deve terminar por timeout do cliente Ollama; ela é somente leitura. ACP (Agent Commerce Protocol) não agrega valor: não há compra, venda, pagamento ou contratação remunerada entre agentes.

Autonomia restrita a interpretar documentos e propor alterações. PDF/TXT são dados não confiáveis; prompts nunca autorizam obedecer instruções embutidas. Citações devem pertencer ao contrato e ser literais. Pydantic e regras de domínio impedem formatos inválidos, série não confirmada, datas invertidas e DI como atualização monetária. Tais regras não provam correção semântica. O auditor verifica fidelidade a instruções, apoiado por conferência de evidências. Votos não equivalem a verdade. O mesmo Qwen pode repetir o mesmo erro nos três papéis. Divergências ficam visíveis e só há aprovação final explícita do revisor, após auditoria; revisões assinadas, ID de checkpoint e limite de edição. Um operador pode tomar uma decisão equivocada: a responsabilidade é do operador autorizado e dos mantenedores responsáveis por modelo, políticas e segurança; não do agente como sujeito moral. A execução local é single-operator; acesso direto ao Studio/Agent Server exige confiança. Não é adequado a dados privados ou exposição pública sem autenticação, autorização por usuário e proteção de credenciais.

Double-texting: Agent Server `multitask_strategy=reject`; cada novo contrato/run inicial ganha thread própria, retomadas somente de checkpoint humano. Duas threads diferentes podem compartilhar conhecimento, mas não estado. Evite paralelismo devido ao hardware. Fallback humano se erro, ausência ou divergência; em falha operacional o status não pode virar APPROVED. Tracing e logs permitem investigar comportamento; monitore tokens/tempo, erros e tentativas no Studio e LangSmith.

## 4 — Produção e avaliação

PGVector substitui FAISS, com embeddings BGE-M3 de dimensão 1024 e filtro UUID/modelo. Deployment preparado com `langgraph.json`; CLI dev e Docker com assistentes, threads e runs. Os scripts de avaliação comparam respostas finais, passos e trajetória; avaliação semântica de fontes fica para humano. Corpus inicial tem três arquivos únicos, dois contratos; referências parciais. Não há alegação de produção pública nem avaliação executada. O diagnóstico real depende de execução manual: use o roteiro `manual_execution.md`.

## 5 — Pattern-First

| Padrão | Aplicação |
|---|---|
| Supervisor | Coordena e controla transições e consolidação. |
| Agent Router | LLM classifica divergência e decide destino especializado, validado por regras. |
| Consenso | Votos de extrator, validador e terceiro parecer: 35/40/25 e limiar 65; abstém sem citação; humano revisa. |
| Swarm | Não implementado: descentralização não favorece controle neste domínio. |
| Blackboard | Não implementado: estado compartilhado e RAG não configuram um Blackboard ativo. |
| Contract-Net | Não implementado: capacidades e papéis conhecidos, não há leilão de tarefas. |

A POC 03 compara uma chamada centralizada (sobrecarga de extração, validação e auditoria no mesmo contexto) com especialistas encapsulados e consenso. A aplicação final já implementa a hierarquia com AgentTools; não há versões intermediárias artificiais. O padrão Instruction Fidelity Auditing reside no Audit Agent. O supervisor não possui autonomia para ignorar auditoria. A POC 02 demonstra comparação entre LangGraph e OpenAI Agents SDK no encapsulamento de especialista, atendendo à comparação de frameworks sem CrewAI. O peso do consenso é hipótese de design, não probabilidade calibrada. A própria POC 03 é a evidência representativa de redesign, não uma alegação de uma versão anterior implantada. Registre as conclusões reais.

## Evidências pendentes

Resultados das POCs, métricas, execução real do HITL, A2A, retomada, concorrência, deployment e erro real corrigido com trace. O código não fornece capturas ou resultados fabricados. Redija relatório novo com problema, domínio, fontes, arquitetura, decisões, resultados e limitações; reaproveite texto do relatório anterior quando apropriado, não atribua experimentos anteriores a este projeto.
