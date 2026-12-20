# Roteiro de execução e evidências manuais

## Preparação

Configure `.env`, SQL e Ollama. Inicie os dois servidores conforme README. Importe a coleção Postman e preencha segredos somente na sua sessão local. Os exemplos abaixo são comandos/entradas, não resultados.

1. `POST /contracts/upload` multipart `file`, selecione `evaluation/contracts/document_02.txt`. Registre o contract_id, número de chunks, log e trace de indexação. A coleção salva `contract_id`.
2. `POST /contracts/{{contract_id}}/runs`. Registre thread_id/run_id; a coleção salva ambos. Acompanhe `GET /threads/{{thread_id}}/runs/{{run_id}}/stream` ou Studio. O servidor pode emitir apenas os modos de stream configurados pelo run; confira os eventos reais.
3. `GET /threads/{{thread_id}}/status`: examine os nós, `stages`, `findings`, `finding_history`, `consensus`, `a2a`, `audit` e `trajectory`. Aguarde `WAITING_REVIEW` com `human_review` em `next`. Observe a troca A2A submitted → working → completed/failed; registre o task_id. Não trate falha como sucesso.
4. Exercite aprovação em uma thread e rejeição em outra. `POST /threads/{{thread_id}}/resume` com os dois tokens e `{"decision":"APPROVE","reason":"Conferi as cláusulas e divergências."}` ou REJECT. Uma aprovação humana não supera ausência de dados obrigatórios, falha operacional ou auditoria reprovada.
5. Para EDIT, informe campo, valor e evidência do próprio contrato (copie IDs e trechos reais do estado/trace). Exemplo de estrutura, valores ilustrativos:

```json
{"decision":"EDIT","reason":"Conferência do texto original.","edits":[{"stage":"interest_correction","field":"possui_correcao_monetaria","value":false,"evidence":[{"field":"possui_correcao_monetaria","chunk_id":"COPIAR_ID_REAL","quote":"COPIAR_CITACAO_LITERAL_REAL"}]}]}
```

A edição revalida e audita; gera um novo interrupt, depois aprove ou rejeite. Apenas uma rodada de edição é permitida. Se as divergências persistirem, inicie nova análise após corrigir a causa. Consulte `/result` e salve `/status` em arquivo JSON para avaliação.

## Cenários para documentar

| Requisito | Ação manual | Evidência esperada |
|---|---|---|
| StateGraph individual | Studio, grafo `extraction`, input `{"contract_id":"UUID_REAL"}` | Quatro etapas, ToolNode quando modelo chama ferramenta |
| Tool calling | Conferir trace de `reason` e `tools`; POC 01 | AIMessage com tool call e ToolMessage real; se modelo não chamar, registrar limitação |
| Trimming | Inspecionar entrada `reason` em chamadas subsequentes | Último par e chunks limitados, sem histórico completo |
| Persistência | Script standalone ou Docker: parar processo durante checkpoint humano e reiniciar | Mesmo thread_id e estado anterior; não repetir nós concluídos |
| Reflexion | Executar POC 01 | Feedback persistido na execução, medidas reais |
| Coordenação | Analisar findings e histórico de propostas no trace | Comparação independente e eventual mudança de resultado |
| A2A | Abrir trace a2a_validation_task e estado `a2a` | Card, message ID, task ID, status e artifact ID |
| HITL | Aprovar/rejeitar/editar pelo Postman | Interrupt, token autorizado e retomada, revalidação de edição |
| Concorrência | Enviar duas retomadas da mesma thread simultaneamente | Agent Server rejeita a sobreposta ou gateway rejeita a thread não interrompida; registrar status real |
| Guardrails | Enviar edição sem evidência ou evidência de outro contrato; tentar sem token | Rejeição de entrada/autorização; estado não é aprovado indevidamente |
| PGVector | Conferir tabela e IDs dos chunks do contrato | Vetores 1024 dimensões e isolamento por contrato |
| Deployment | Executar `langgraph up` com contrato já indexado | Assistant, thread, run, trace, persistência |
| Avaliação | Exportar estado e executar avaliadores | Resultados por resposta, passo e trajetória |
| Pattern-First | Executar POC 03 e identificar router/consenso na aplicação | Votos, delegações, decisão, comparação antes/depois representativa |

## Diagnóstico de falha real (não preenchido)

Escolha um trace de execução real que tenha divergência ou falha, por exemplo DI classificado como correção monetária, data da série errada, ausência de evidência, chamada de ferramenta malformada ou OCR. Documente: ID do trace, nó causador, entrada e saída reais (dados públicos), causa confirmada, alteração de código/prompt, segundo trace usando mesma entrada e comparação. Não invente falha nem afirme que foi corrigida sem repetir a execução. Se houver erro de ambiente, registre também a versão das dependências e os passos de reprodução.

## Registro do relatório

Preencha as tabelas da avaliação apenas com dados observados. Compare propostas antes/depois da coordenação; se não houver melhoria, relate isso. Um conjunto pequeno de contratos não comprova generalização. A revisão humana faz parte da trajetória, logo documente sua ação real, não a simule como aprovação autônoma.
