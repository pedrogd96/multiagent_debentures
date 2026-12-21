# Debenture AI — Revisão humana e retomada (Human-in-the-Loop)

Este guia complementa o [README.md](README.md) e descreve como testar, pelo Postman, as três modalidades de revisão implementadas no supervisor LangGraph: `APPROVE`, `REJECT` e `EDIT`.

O checkpoint humano é obrigatório após a auditoria. A revisão permite conferir as informações, rejeitar uma análise ou editar campos sustentados por evidências. A aprovação humana, isoladamente, não autoriza o sistema a ignorar as verificações finais.

## 1. Preparação do Postman

O FastAPI e o LangGraph Agent Server devem estar ativos. Abra a collection `docs/Debenture_AI.postman_collection.json` ou crie as requisições manualmente.

| Variável Postman | Como obter |
|---|---|
| `base_url` | `http://127.0.0.1:8000` |
| `api_token` | Valor de APP_API_TOKEN no .env. |
| `review_token` | Valor de REVIEW_API_TOKEN no .env. |
| `contract_id` | Retornado por POST /contracts/upload. |
| `thread_id` | Retornado por POST /contracts/{contract_id}/runs. |
| `run_id` | Retornado ao iniciar a análise e atualizado a cada retomada. |

Antes de tomar uma decisão, consulte:

```http
GET {{base_url}}/threads/{{thread_id}}/status
X-API-Token: {{api_token}}
```

Confirme as três informações abaixo:

- `values.status = WAITING_REVIEW`;
- `next` contém o nó `human_review`;
- A decisão está entre as opções em `interrupts[].value.allowed`, quando disponíveis no retorno do servidor.

Com `values.review_rounds = 0`, APPROVE, REJECT e EDIT estão disponíveis. Com `review_rounds = 1`, somente APPROVE e REJECT são permitidos.

Analise os dados, as citações, a série, os apontamentos (`findings`), os votos (`consensus`), as violações e pendências de auditoria e os erros registrados antes de escolher a decisão.

## 2. Configuração comum da requisição

| Parâmetro | Configuração |
|---|---|
| Método | POST |
| URL | `{{base_url}}/threads/{{thread_id}}/resume` |
| Headers | `X-API-Token: {{api_token}}` e `X-Review-Token: {{review_token}}` |
| Content-Type | `application/json` |
| Body | raw → JSON |

A API utiliza os tokens de acesso e registra a decisão assinada por HMAC-SHA256. O revisor é obtido da variável `REVIEWER_NAME` e a assinatura usa `REVIEW_SIGNING_KEY`, que deve ser a mesma nos dois processos.

**Não envie a chave de assinatura, a assinatura, review_id, contract_id, run_id ou reviewer no body.** A API identifica a revisão vigente pela thread. O único identificador na URL é o thread_id.

As chaves admitidas no body são `decision` e `reason` (obrigatórias) e `edits` (lista opcional; obrigatoriamente não vazia para EDIT). O campo reason deve ter entre 3 e 2.000 caracteres. Utilize os valores das decisões em maiúsculas.

## 3. Decisão APPROVE — Aprovar

Use quando o revisor tiver conferido as informações e suas fontes contratuais. Essa decisão registra a aprovação humana sem alterar os dados.

### Body

```json
{
  "decision": "APPROVE",
  "reason": "Conferi as informações extraídas, as evidências contratuais e o resultado da auditoria.",
  "edits": []
}
```

O campo edits pode ser omitido, mas não pode conter alterações.

### Comportamento esperado

1. A API aceita a retomada e retorna HTTP 202, uma nova run e a mesma thread.
2. O supervisor registra a aprovação humana, entrando no estado transitório REVIEWED.
3. O nó finalize verifica as quatro condições: as quatro etapas foram concluídas, os campos obrigatórios estão preenchidos, a auditoria foi aprovada e não existem erros operacionais.
4. Se todas as condições forem satisfeitas, o resultado será APPROVED. Se houver impedimentos, será NEEDS_REVIEW.

Exemplo de resultado possível:

```json
{
  "status": "APPROVED",
  "result": {
    "status": "APPROVED"
  }
}
```

O exemplo está abreviado. No retorno verdadeiro, o resultado inclui contrato, etapas, dados, evidências, apontamentos, consenso, auditoria, revisão e erros.

### APPROVE com auditoria pendente (guardrail)

Apenas para teste controlado — não como certificação de informações pendentes — a requisição abaixo exercita a proteção contra aprovação indevida:

```json
{
  "decision": "APPROVE",
  "reason": "Teste controlado de governança: verificar se as pendências de auditoria impedem a aprovação definitiva.",
  "edits": []
}
```

Se a auditoria estiver reprovada, o status esperado é NEEDS_REVIEW. Foi esse o comportamento observado na execução real após a edição do contrato da Energisa Acre.

## 4. Decisão REJECT — Rejeitar

Use quando a análise estiver incorreta, sem sustentação suficiente ou não puder ser corrigida com segurança durante a revisão.

### Body

```json
{
  "decision": "REJECT",
  "reason": "A análise apresenta divergências contratuais que não podem ser confirmadas pelas evidências disponíveis.",
  "edits": []
}
```

### Comportamento esperado

- HTTP 202: retomada aceita.
- Após a finalização, status REJECTED e `next: []`.
- O resultado mantém os registros da extração, auditoria e decisão humana.
- A rejeição não apaga os chunks ou o contrato no Supabase, nem reinicia o processamento automaticamente.

Para tentar novamente, inicie uma nova análise com o mesmo contract_id já indexado.

## 5. Decisão EDIT — Corrigir campos

Use quando o revisor localizar uma informação incorreta ou faltante e possuir evidências contratuais para embasar a correção.

O sistema permite **uma rodada de edição por análise**, mas essa rodada pode conter vários campos em `edits`. Após aplicar a edição, executa novamente o validador independente e o auditor. O supervisor não conserva os consensos da rodada anterior como se ainda valessem para os valores editados. Uma nova interrupção permite apenas APPROVE ou REJECT.

### 5.1. Localizar campos e evidências

Os campos estão definidos em `app/models/contracts.py`. Cada edição precisa do nome interno da etapa, nome exato do campo, valor no tipo esperado e suas evidências.

| Etapa (`stage`) | Campos editáveis |
|---|---|
| `identification` | emissor, cnpj, serie |
| `dates_values` | data_emissao, data_vencimento, valor_total_emissao_maximo, valor_nominal_unitario, quantidade_maxima_debentures, moeda |
| `interest_correction` | possui_correcao_monetaria, indice_correcao, indexador, percentual_indexador, spread_anual_percentual, taxa_prefixada_anual_percentual, base_dias_uteis, capitalizacao, metodologia_juros, formula_juros, periodicidade_juros |
| `amortization` | metodologia_amortizacao, parcelas_amortizacao |

Tipos esperados:

- Datas: `"2024-12-15"`, formato ISO YYYY-MM-DD.
- Números: `140000000.0`, `1000.0`, `140000` ou `0.95`, sem separador de milhares ou vírgula decimal.
- Booleanos: `true` ou `false`, sem aspas.
- Textos: entre aspas.
- Parcelas de amortização: lista de objetos com `data`, `percentual` (0 a 100) e `base`.
- Informação desconhecida: `null` quando o schema permite, ou lista vazia para parcelas. Não substitua um valor desconhecido por zero ou false. Limpar um campo pode gerar nova pendência.

Recupere a evidência em `values.stages.<etapa>.evidence` na resposta de `/status` ou consulte o texto original no Supabase. A citação deve ser literal e possuir pelo menos 12 caracteres após normalização, estar no chunk informado e pertencer ao contrato atual. A validação do sistema compara o texto com normalização Unicode, de maiúsculas/minúsculas e espaços.

Consulta SQL somente leitura para encontrar as cláusulas (substitua o UUID pelo contract_id real do upload):

```sql
SELECT chunk_id, page_number, content
FROM debenture_private.contract_chunks
WHERE contract_id = '11111111-1111-4111-8111-111111111111'
  AND (
    content ILIKE '%data de emissão%'
    OR content ILIKE '%data de vencimento%'
    OR content ILIKE '%valor total da emissão%'
    OR content ILIKE '%quantidade de debêntures%'
    OR content ILIKE '%amortização%'
    OR content ILIKE '%atualização monetária%'
  )
ORDER BY chunk_index;
```

O revisor pode citar qualquer chunk do mesmo contrato, mesmo que ele não esteja na lista `retrieved_chunk_ids`. Utilize o texto exato do resultado e confirme que ele sustenta semanticamente o campo e a série correta. Não invente identificadores, citações ou valores.

### 5.2. Body genérico: editar um campo

Exemplo para corrigir `possui_correcao_monetaria`, caso a escritura confirme que não existe atualização monetária do principal.

```json
{
  "decision": "EDIT",
  "reason": "Corrigir a classificação da atualização monetária após conferência da cláusula.",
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

Substitua os dois marcadores e ajuste o valor de acordo com a escritura. O campo `evidence[].field` deve ser igual ao `edits[].field`. Não envie `page_number` — o backend obtém essa informação do chunk consultado. Campos extras não são aceitos pelo schema. Inclua pelo menos uma evidência para cada valor não vazio.

### 5.3. Body real: edição de múltiplos campos da Energisa Acre

O body abaixo reproduz a decisão EDIT armazenada em `resultado_json_completo_openai_review.txt`, referente ao teste da Energisa Acre com o modelo da OpenAI. Foram corrigidas data de emissão, quantidade máxima de debêntures e data da parcela de amortização; a data de vencimento já estava correta e foi reafirmada como evidência de vencimento aplicável à Primeira Série.

**Os identificadores de chunks são reais, mas pertencem exclusivamente à indexação do contrato com ID `45a53a8e-e20e-410f-84e4-31c124606bae`.** Se realizar um novo upload, o contrato receberá outro UUID e os chunks serão diferentes. Nesse caso, mesmo para o mesmo arquivo, consulte o Supabase e substitua todos os identificadores e citações pelo conteúdo da indexação atual. Não reutilize automaticamente as condições financeiras deste exemplo em outro contrato.

```json
{
  "decision": "EDIT",
  "reason": "Após a conferência da escritura, foram identificadas divergências na data de emissão, na quantidade máxima de debêntures e na data de amortização da primeira série. Os valores foram corrigidos conforme as cláusulas contratuais.",
  "edits": [
    {
      "stage": "dates_values",
      "field": "data_emissao",
      "value": "2024-12-15",
      "evidence": [
        {
          "field": "data_emissao",
          "chunk_id": "45a53a8e-e20e-410f-84e4-31c124606bae_00059",
          "quote": "a data de emissão das Debêntures será o dia 15 de dezembro de 2024"
        }
      ]
    },
    {
      "stage": "dates_values",
      "field": "quantidade_maxima_debentures",
      "value": 140000,
      "evidence": [
        {
          "field": "quantidade_maxima_debentures",
          "chunk_id": "45a53a8e-e20e-410f-84e4-31c124606bae_00025",
          "quote": "Serão emitidas até 140.000 (cento e quarenta mil) Debêntures"
        }
      ]
    },
    {
      "stage": "dates_values",
      "field": "data_vencimento",
      "value": "2029-12-15",
      "evidence": [
        {
          "field": "data_vencimento",
          "chunk_id": "45a53a8e-e20e-410f-84e4-31c124606bae_00060",
          "quote": "no dia 15 de dezembro de 2029 (“Data de Vencimento das Debêntures da Primeira Série”)"
        }
      ]
    },
    {
      "stage": "amortization",
      "field": "parcelas_amortizacao",
      "value": [
        {
          "data": "2029-12-15",
          "percentual": 100.0,
          "base": "Valor Nominal Unitário"
        }
      ],
      "evidence": [
        {
          "field": "parcelas_amortizacao",
          "chunk_id": "45a53a8e-e20e-410f-84e4-31c124606bae_00078",
          "quote": "Em relação às Debêntures da Primeira Série, em 1 (uma) parcela, na Data de Vencimento das Debêntures da Primeira Série"
        },
        {
          "field": "parcelas_amortizacao",
          "chunk_id": "45a53a8e-e20e-410f-84e4-31c124606bae_00060",
          "quote": "no dia 15 de dezembro de 2029 (“Data de Vencimento das Debêntures da Primeira Série”)"
        }
      ]
    }
  ]
}
```

Essa edição demonstra também como fornecer duas evidências para um campo: a cláusula de amortização vincula o pagamento à data de vencimento, e outra cláusula informa a data correspondente. O schema aceita um array de parcelas, de modo que múltiplas datas/percentuais podem ser informados quando a escritura assim estabelecer.

### 5.4. Comportamento esperado após EDIT

1. O FastAPI valida a decisão, o limite de edição, os tipos dos campos e a existência literal das evidências.
2. A API retorna HTTP 202 e um novo run_id para a mesma thread.
3. O supervisor aplica as alterações, registra as evidências, recalcula os campos faltantes e incrementa review_rounds. O estado EDITED indica que começou o novo processamento.
4. O sistema reexecuta o validador e o auditor. Aguarde a nova interrupção WAITING_REVIEW.
5. Confirme as alterações em values.stages, as novas divergências e a auditoria. O campo review registra a decisão aplicada; review_rounds será 1.
6. Envie APPROVE ou REJECT na mesma thread. Um segundo EDIT não é permitido.

Se o sistema responder HTTP 422, confira o body e as citações. A validação literal é necessária, mas não garante que a interpretação da cláusula seja correta. A edição humana pode continuar sujeita a pendências de auditoria.

## 6. Acompanhar e obter o JSON final

Após qualquer resume aceito, o retorno será semelhante ao seguinte (UUIDs fictícios):

```json
{
  "thread_id": "22222222-2222-4222-8222-222222222222",
  "run_id": "44444444-4444-4444-8444-444444444444"
}
```

Atualize o run_id do Postman, preserve o thread_id e consulte:

```http
GET {{base_url}}/threads/{{thread_id}}/status
X-API-Token: {{api_token}}
```

Opcionalmente, use o stream com a nova run:

```http
GET {{base_url}}/threads/{{thread_id}}/runs/{{run_id}}/stream
X-API-Token: {{api_token}}
Accept: text/event-stream
```

Quando a execução finalizar (`next: []`), solicite o objeto consolidado:

```http
GET {{base_url}}/threads/{{thread_id}}/result
X-API-Token: {{api_token}}
```

| Estado do supervisor | Significado na revisão | Próxima ação |
|---|---|---|
| `WAITING_REVIEW` | Interrupção vigente. | Conferir next e decisões disponíveis. |
| `EDITED` | Correções aplicadas e nova validação/auditoria iniciada. | Aguardar o novo checkpoint. |
| `REVIEWED` | Aprovação humana recebida; verificações finais em andamento. | Aguardar resultado. |
| `APPROVED` | Aprovação definitiva dentro das verificações implementadas. | Consultar o resultado e preservar evidências. |
| `REJECTED` | Análise rejeitada e encerrada. | Consultar resultado e, se necessário, iniciar nova análise. |
| `NEEDS_REVIEW` | Análise finalizada sem aprovação definitiva. | Investigar as pendências. Não realizar outro resume na mesma thread finalizada. |

**WAITING_REVIEW não é NEEDS_REVIEW.** O primeiro é um estado pausado que admite retomada. O segundo é terminal no fluxo atual, mesmo quando o revisor escolheu APPROVE. A distinção evita o erro HTTP 409 ao tentar retomar uma thread que já foi encerrada.

O HTTP 202 significa que o pedido de retomada foi aceito, não que a aprovação financeira foi concluída. Enquanto o grafo estiver interrompido, `/result` pode retornar result null; utilize `/status` para examinar detalhes e evidências.

## 7. Roteiro de testes manuais

| Cenário | Procedimento | Resultado esperado |
|---|---|---|
| Aprovação | Analisar → WAITING_REVIEW → APPROVE → RESULT. | APPROVED se sem impedimentos; caso contrário, NEEDS_REVIEW. |
| Rejeição | Nova análise → WAITING_REVIEW → REJECT → RESULT. | REJECTED. |
| Edição seguida de aprovação | Nova análise → WAITING_REVIEW → EDIT → novo WAITING_REVIEW → APPROVE → RESULT. | Campos corrigidos, nova auditoria e APPROVED ou NEEDS_REVIEW. |
| Edição seguida de rejeição | Nova análise → WAITING_REVIEW → EDIT → novo WAITING_REVIEW → REJECT → RESULT. | REJECTED, preservando a análise editada. |
| Segundo EDIT | Na nova interrupção após EDIT, tentar outra edição. | HTTP 422; ainda é possível escolher APPROVE ou REJECT. |
| Evidência inválida | No primeiro checkpoint, enviar EDIT com chunk/citação inválidos. | HTTP 422; corrigir o body sem forçar retomada. |
| Token inválido | Enviar resume com token de API ou revisão inválido. | HTTP 401 (API) ou 403 (revisor). |
| Thread terminal | Tentar resume após APPROVED, REJECTED ou NEEDS_REVIEW. | HTTP 409. |

Os cenários da tabela são um roteiro, não uma declaração de que todos foram testados. APPROVE, REJECT e EDIT foram exercitados no ambiente local do autor; os cenários adicionais podem ser executados para verificar os guardrails.

Como as decisões terminais são mutuamente exclusivas, não envie as três possibilidades consecutivamente na mesma interrupção. Para uma nova análise, reabra o fluxo com o mesmo contrato indexado:

```http
POST {{base_url}}/contracts/{{contract_id}}/runs
X-API-Token: {{api_token}}
```

Body: nenhum. Copie a nova thread_id e a nova run_id. Essa operação reutiliza os embeddings, mas volta a executar os agentes e as chamadas à LLM.

## 8. Resultado real de referência (Energisa Acre)

A execução final registrada no projeto apresentou o seguinte comportamento antes/depois do EDIT. Não é um resultado fixo que todo novo processamento necessariamente reproduzirá.

| Informação | Antes | Após EDIT |
|---|---|---|
| Status | WAITING_REVIEW | WAITING_REVIEW |
| Rodadas de edição | 0 | 1 |
| Data de emissão | 06/12/2024 | 15/12/2024 |
| Quantidade máxima de debêntures | 480.000 | 140.000 |
| Data da parcela de amortização | 15/12/2030 | 15/12/2029 |
| Valor máximo de emissão | R$ 140.000.000 (após consenso) | R$ 140.000.000 |
| Apontamentos | 7 | 5 |
| Campos confirmados pela auditoria | 19 | 19 |
| Pendências de auditoria | 1 | 2 |
| Tarefas A2A concluídas | 2 de 2 | 3 de 3 |
| Erros operacionais | 0 | 0 |

Após o EDIT, a mesma thread foi retomada com uma nova run. A decisão final APPROVE retornou NEEDS_REVIEW devido às pendências remanescentes sobre a amortização. Esse comportamento mostra que a aprovação humana não ignora os guardrails automáticos.

Arquivos de evidência na entrega do projeto:

- `resultado_json_completo_openai.txt` — estado no primeiro checkpoint com OpenAI.
- `resultado_json_completo_openai_review.txt` — estado após edição.
- `save_response_after_approve.txt` — resultado final após a aprovação.

## 9. Erros frequentes na revisão

| Retorno | Verificação |
|---|---|
| HTTP 401 | X-API-Token ausente ou diferente de APP_API_TOKEN. |
| HTTP 403 | X-Review-Token ausente ou diferente de REVIEW_API_TOKEN. |
| HTTP 409 | Thread não aguarda decisão humana, já finalizou ou a execução concorrente foi rejeitada. |
| HTTP 422 | JSON inválido, decisão diferente das permitidas, reason inválida, campo/valor incompatível, evidência inválida ou limite de edição atingido. |
| HTTP 502 / 503 | Agent Server indisponível ou falhou ao processar a requisição. |
| `review: RuntimeError`, `review: ValueError` | Verificar configuração de REVIEW_SIGNING_KEY nos dois serviços e o checkpoint correto. Consultar logs/traces. Uma revisão inválida detectada no grafo pode finalizar com NEEDS_REVIEW. |
| `NEEDS_REVIEW` após APPROVE | Auditoria não aprovada, campos obrigatórios ausentes, erros operacionais ou outra pendência. Conferir audit.passed, audit.pending, audit.violations, stages e errors. |

Registre, para a documentação do projeto, o estado antes da intervenção, a decisão enviada sem credenciais, o retorno HTTP, o estado depois da retomada e o trace correspondente. Os registros são evidências da execução efetiva; os exemplos deste guia não substituem a realização dos testes.
