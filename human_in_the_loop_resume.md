# Debenture AI — Human-in-the-loop: exemplos de resume

Este documento complementa a documentação do projeto `multiagent_debentures` e apresenta exemplos para testar, pelo Postman, as três decisões humanas admitidas pelo supervisor LangGraph: `APPROVE`, `REJECT` e `EDIT`.

## 1. Execução utilizada como referência

O arquivo `resultado_json_completo.txt` (retorno de `GET /threads/{thread_id}/status`) mostra uma execução interrompida no nó `human_review`, apta a receber uma decisão. O tempo informado pelo operador foi de 2,23 horas.

| Informação | Valor observado |
|---|---|
| `contract_id` | `45a53a8e-e20e-410f-84e4-31c124606bae` |
| `thread_id` | `01a29136-de09-71fd-9cb1-e173eb410df6` |
| `run_id` original | `01a29136-e01b-736e-a656-5e9811cc3c42` |
| `review_id` atual | `8566127f-de20-4fb2-b6a0-98c43390f407` |
| Status | `WAITING_REVIEW` |
| Próximo nó | `human_review` |
| Rodadas de edição humana | 0 |
| Erros operacionais registrados | 0 |
| Etapas de extração executadas | 4 de 4, sem campos preenchidos |
| Divergências registradas | 28 |
| Consensos aceitos | 0 de 19 |
| Tarefas A2A concluídas | 2 de 2 |
| Auditoria | Reprovada: Primeira Série não confirmada |

Diferentemente da execução anterior com timeouts, esta análise chegou ao checkpoint humano sem registrar erros operacionais. No entanto, todos os campos ficaram nulos ou vazios, nenhuma evidência foi aceita e os três participantes se abstiveram nos 19 casos de consenso. Concluir a execução dos agentes não equivale a obter uma extração correta.

Os exemplos abaixo demonstram a funcionalidade de revisão. **Para esse resultado específico, a decisão adequada é REJECT se não houver evidências contratuais verificadas manualmente, ou EDIT se o operador conseguir identificar e corrigir os campos com evidências reais.** O exemplo APPROVE serve para testar a proteção contra aprovação indevida, não para certificar os dados vazios.

## 2. Pré-requisitos e configuração do Postman

Mantenha o FastAPI e o Agent Server em execução. Use a thread original enquanto ela estiver interrompida; não é necessário reenviar o contrato ao Supabase.

Na collection do Postman, configure as variáveis:

| Variável da collection | Valor |
|---|---|
| `base_url` | `http://localhost:8000` |
| `thread_id` | `01a29136-de09-71fd-9cb1-e173eb410df6` |
| `contract_id` | `45a53a8e-e20e-410f-84e4-31c124606bae` |
| `api_token` | Valor de `APP_API_TOKEN` no .env |
| `review_token` | Valor de `REVIEW_API_TOKEN` no .env |

Confirme o estado antes de qualquer envio:

```http
GET {{base_url}}/threads/{{thread_id}}/status
X-API-Token: {{api_token}}
```

Verifique `values.status = WAITING_REVIEW`, `next` contendo `human_review` e as ações permitidas em `interrupts[].value.allowed`. Nesta execução, as três ações estão disponíveis.

### Configuração comum do endpoint de retomada

| Configuração | Valor |
|---|---|
| Método HTTP | POST |
| URL | `{{base_url}}/threads/{{thread_id}}/resume` |
| Header `X-API-Token` | `{{api_token}}` |
| Header `X-Review-Token` | `{{review_token}}` |
| Header `Content-Type` | `application/json` |
| Body | raw → JSON |

URL concreta para a execução analisada:

```http
POST http://localhost:8000/threads/01a29136-de09-71fd-9cb1-e173eb410df6/resume
```

Não envie `REVIEW_SIGNING_KEY`, `review_id`, `run_id` ou uma assinatura no Body. O FastAPI obtém o checkpoint, identifica o revisor com `REVIEWER_NAME`, assina a decisão internamente e encaminha a retomada ao Agent Server. A chave de assinatura precisa estar configurada e ser igual nos dois processos.

## 3. Exemplo 1 — APPROVE

### Objetivo

Registrar a decisão humana de aprovação dos dados apresentados, sem modificar nenhum campo. Em uma execução válida, essa opção é utilizada após a conferência dos dados e das evidências da escritura.

### Body (raw JSON)

```json
{
  "decision": "APPROVE",
  "reason": "Revisei os dados extraídos, as evidências contratuais e o resultado da auditoria."
}
```

Para o teste específico com o resultado vazio, utilize a seguinte justificativa se a intenção for exercitar o bloqueio de aprovação (não certifica os dados):

```json
{
  "decision": "APPROVE",
  "reason": "Teste controlado do guardrail: verificar se a aprovação humana é bloqueada quando os campos obrigatórios e as evidências estão ausentes."
}
```

### Resultado esperado

- HTTP 202: retomada aceita; a resposta ainda não é o resultado final.
- O nó `human_review` registra a decisão e o nó `finalize` verifica as condições para aprovação.
- Na execução atual, espera-se `NEEDS_REVIEW`, pois a auditoria está reprovada e os campos obrigatórios não foram preenchidos.
- Em uma execução sem erros, com as quatro etapas completas e auditoria aprovada, o status poderá ser `APPROVED`.

A aprovação humana não desativa os guardrails nem preenche os campos automaticamente. Não envie `edits` não vazio com APPROVE.

## 4. Exemplo 2 — REJECT

### Objetivo

Rejeitar o resultado da análise quando os dados não forem confiáveis, estiverem incompletos ou não possuírem evidências suficientes.

### Body (raw JSON)

```json
{
  "decision": "REJECT",
  "reason": "As quatro etapas de extração não retornaram dados válidos. Não há evidências aceitas, os consensos não foram atingidos e a auditoria não confirmou a Primeira Série."
}
```

### Resultado esperado

- HTTP 202: retomada aceita.
- O supervisor registra a decisão, encerra o grafo e retorna `REJECTED` após a finalização.
- O JSON final preserva as informações da análise, os findings, a auditoria e a decisão humana.
- A rejeição não apaga o contrato nem os chunks indexados no Supabase e não inicia uma nova extração automaticamente.

Esse é o exemplo de encerramento mais adequado para o resultado anexado caso não se pretenda corrigir os campos manualmente. Não envie `edits` não vazio com REJECT.

## 5. Exemplo 3 — EDIT

### Objetivo

Permitir que o revisor preencha um campo ausente ou corrija uma informação incorreta, apresentando a evidência literal da escritura. O sistema preserva a alteração no estado, executa novamente o validador e o auditor e abre um novo checkpoint humano.

### 5.1. Identificar o campo e a evidência

Neste caso, todos os objetos `evidence` estão vazios. O anexo contém identificadores de chunks recuperados, mas não contém o texto de suas cláusulas. Portanto, não é possível afirmar que determinado chunk sustenta um valor com base apenas no JSON.

É possível localizar as cláusulas no SQL Editor do Supabase. A consulta abaixo é somente leitura e está restrita ao contrato da execução analisada:

```sql
SELECT chunk_id, page_number, content
FROM debenture_private.contract_chunks
WHERE contract_id = '45a53a8e-e20e-410f-84e4-31c124606bae'
  AND (
    content ILIKE '%atualiz%monetari%'
    OR content ILIKE '%correção monetária%'
  )
ORDER BY chunk_index;
```

Leia os resultados e confira a escritura original. Se houver uma cláusula que estabeleça expressamente a ausência de atualização monetária para a primeira série (ou uma cláusula geral aplicável a ela), copie o `chunk_id` real e um trecho literal de `content`. Não copie apenas uma descrição da cláusula nem misture trechos de diferentes chunks.

Também é possível localizar evidências de outros campos, por exemplo:

```sql
SELECT chunk_id, page_number, content
FROM debenture_private.contract_chunks
WHERE contract_id = '45a53a8e-e20e-410f-84e4-31c124606bae'
  AND (
    content ILIKE '%data de emissão%'
    OR content ILIKE '%data de vencimento%'
    OR content ILIKE '%valor nominal unitário%'
    OR content ILIKE '%primeira série%'
  )
ORDER BY chunk_index;
```

A evidência pode ser de qualquer chunk do mesmo contrato, não apenas daqueles listados em `retrieved_chunk_ids`. Confirme que sustenta o campo e pertence à série correta.

### 5.2. Body para editar um campo

**Exemplo condicional:** preencher `possui_correcao_monetaria` com `false`, exclusivamente se a escritura realmente comprovar esse valor.

```json
{
  "decision": "EDIT",
  "reason": "Corrigir o campo de atualização monetária após conferência manual da cláusula correspondente.",
  "edits": [
    {
      "stage": "interest_correction",
      "field": "possui_correcao_monetaria",
      "value": false,
      "evidence": [
        {
          "field": "possui_correcao_monetaria",
          "chunk_id": "SUBSTITUIR_PELO_CHUNK_ID_REAL",
          "quote": "SUBSTITUIR_PELO_TRECHO_LITERAL_DO_CHUNK"
        }
      ]
    }
  ]
}
```

**Antes de enviar:** substitua os dois marcadores pelos dados reais retornados pelo Supabase. O valor `false` é ilustrativo, não uma conclusão extraída do anexo. Se a cláusula estabelecer atualização monetária, ajuste o valor e inclua o índice correspondente quando estiver comprovado.

A citação precisa ter ao menos 12 caracteres após normalização, existir no chunk referenciado e pertencer ao contrato atual. O campo informado em `evidence.field` deve coincidir com `edits[].field`. Não informe `page_number` no Body: o backend obtém a página do chunk.

### 5.3. Body para editar múltiplos campos na mesma rodada

Como a aplicação permite somente uma rodada de edição humana por análise, reúna todas as correções verificadas em uma única lista `edits`.

O exemplo abaixo demonstra o preenchimento da série e da data de emissão. Os valores são ilustrativos, baseados nos dados de referência do MVP anterior; só devem ser utilizados se confirmados na escritura desta execução.

```json
{
  "decision": "EDIT",
  "reason": "Preencher a série e a data de emissão com evidências verificadas manualmente.",
  "edits": [
    {
      "stage": "identification",
      "field": "serie",
      "value": "Primeira Série",
      "evidence": [
        {
          "field": "serie",
          "chunk_id": "SUBSTITUIR_PELO_CHUNK_ID_DA_SERIE",
          "quote": "SUBSTITUIR_PELA_CITACAO_LITERAL_DA_SERIE"
        }
      ]
    },
    {
      "stage": "dates_values",
      "field": "data_emissao",
      "value": "2024-12-15",
      "evidence": [
        {
          "field": "data_emissao",
          "chunk_id": "SUBSTITUIR_PELO_CHUNK_ID_DA_DATA",
          "quote": "SUBSTITUIR_PELA_CITACAO_LITERAL_DA_DATA"
        }
      ]
    }
  ]
}
```

Use os tipos previstos no schema: datas no formato ISO `YYYY-MM-DD`, números sem aspas, booleanos `true`/`false` sem aspas e arrays para a tabela de amortização. Cada campo possui evidências próprias. A ausência de informação não deve ser convertida em zero, false ou outro valor arbitrário.

### 5.4. Resultado esperado da edição

1. O FastAPI verifica se a edição é permitida, valida o campo e consulta a citação no Supabase.
2. Se aceita, retorna HTTP 202 e um novo `run_id` para a mesma thread.
3. O supervisor aplica a edição, incrementa `review_rounds` e executa novamente a validação independente e a auditoria.
4. Aguarde um novo estado `WAITING_REVIEW` com `human_review` em `next`. A revalidação envolve novas chamadas à LLM e pode levar vários minutos.
5. Envie APPROVE ou REJECT para a mesma thread. No código atual, a segunda rodada não permite EDIT.
6. Consulte o resultado final. Corrigir apenas um ou dois campos não garante `APPROVED` enquanto outros campos obrigatórios estiverem ausentes, houver falha operacional ou a auditoria continuar reprovada.

Se a edição for inválida, o endpoint pode retornar HTTP 422 antes de retomar o grafo. Corrija o Body e consulte o estado novamente. Não force uma citação fictícia. A validação literal é condição necessária, mas não substitui a conferência semântica do revisor.

## 6. Consultar a retomada e o JSON final

O retorno esperado de um resume aceito tem este formato (o identificador de run abaixo é apenas um marcador):

```json
{
  "thread_id": "01a29136-de09-71fd-9cb1-e173eb410df6",
  "run_id": "NOVO_RUN_ID_RETORNADO_PELA_API"
}
```

Acompanhe o estado:

```http
GET {{base_url}}/threads/{{thread_id}}/status
X-API-Token: {{api_token}}
```

Opcionalmente, acompanhe a execução em streaming usando o **novo** `run_id`:

```http
GET {{base_url}}/threads/{{thread_id}}/runs/{{run_id}}/stream
X-API-Token: {{api_token}}
```

Quando o grafo finalizar, consulte:

```http
GET {{base_url}}/threads/{{thread_id}}/result
X-API-Token: {{api_token}}
```

| Status | Próxima ação |
|---|---|
| `WAITING_REVIEW` e próximo nó `human_review` | Enviar decisão humana permitida |
| `APPROVED` | Consultar e conferir JSON final |
| `REJECTED` | Preservar resultado para documentação |
| `NEEDS_REVIEW` com `next: []` | Investigar pendências; iniciar nova análise se necessário |

HTTP 202 não significa que o resultado foi aprovado. Significa que a execução de retomada foi aceita.

## 7. Como testar as três decisões

APPROVE e REJECT são alternativas terminais. Não execute os três exemplos consecutivamente na mesma interrupção. Depois de EDIT, é permitido realizar uma decisão final na nova interrupção.

Para aproveitar a execução atual, que já levou mais de duas horas, teste EDIT (se tiver evidências verificadas) e posteriormente APPROVE ou REJECT. Se preferir encerrar agora sem corrigir os dados, utilize REJECT.

Para testar a outra decisão terminal, inicie uma nova análise com o mesmo contrato, sem repetir OCR, upload ou indexação:

```http
POST {{base_url}}/contracts/45a53a8e-e20e-410f-84e4-31c124606bae/runs
X-API-Token: {{api_token}}
```

Body: nenhum. A API gera nova thread e nova run. Atualize as variáveis no Postman. Não confunda a nova thread com a execução anterior. Essa operação reutiliza o RAG, porém volta a executar os agentes, portanto pode ser demorada.

## 8. Erros e evidências acadêmicas

| Retorno | Verificação |
|---|---|
| HTTP 401 | `X-API-Token` ausente ou diferente de `APP_API_TOKEN` |
| HTTP 403 | `X-Review-Token` ausente ou diferente de `REVIEW_API_TOKEN` |
| HTTP 409 | Thread não está aguardando revisão ou há execução concorrente |
| HTTP 422 | Body inválido, campo/valor incompatível, citação ausente ou inválida, ou limite de edição atingido |
| `review: RuntimeError` no estado | Investigar log/trace; conferir `REVIEW_SIGNING_KEY` no FastAPI e Agent Server |

Guarde o estado antes da intervenção, o Body sem credenciais, o retorno HTTP, o trace original e o trace da retomada, o estado após a decisão e o JSON final. No teste EDIT, documente também o trecho original no Supabase e a revalidação. Registre o que efetivamente aconteceu, não apenas os resultados esperados deste roteiro.

O anexo já demonstra que o aumento dos timeouts permitiu a conclusão das tarefas A2A e que a auditoria bloqueou um resultado sem evidências. A recuperação semântica e a eliminação dos valores sem citações ainda precisam ser investigadas; a revisão humana é uma camada de governança, não uma correção automática do RAG.

---

Documento de apoio para testes manuais. Elaborado conforme a estrutura da API e do fluxo de revisão da versão entregue do projeto, utilizando o estado JSON fornecido. Os exemplos de retomada não foram executados contra a aplicação local nesta elaboração.
