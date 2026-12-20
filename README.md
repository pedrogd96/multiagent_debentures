# Debenture AI — Arquiteturas Multiagentes com LangGraph

Projeto acadêmico independente, derivado de `agent_debentures`. Automatiza a extração, validação e auditoria de escrituras de debêntures, sem executar cálculos financeiros nem cadastrar operações. Considera apenas a Primeira Série quando há várias séries; em emissão de série única, considera a série única. Mantém as quatro etapas e os campos de domínio em português para compatibilidade com o JSON anterior. Identificadores de implementação em inglês; comentários, prompts, logs e documentação em português.

## 1. Arquitetura

```mermaid
flowchart TD
  U[Postman / FastAPI] --> I[PDF / TXT / OCR / chunking / BGE-M3]
  I --> PG[(Supabase PGVector)]
  U --> S[Agent Server: assistants, threads, runs]
  S --> G[Supervisor StateGraph]
  G --> E[AgentTool: Extraction StateGraph]
  E --> R[ReAct por etapa: ToolNode / tools_condition]
  R --> PG
  G --> V[AgentTool: Validation StateGraph via A2A]
  V --> PG
  G --> T[Agent Router]
  T --> E
  T --> V
  T --> C[Consenso ponderado]
  C --> A[AgentTool: Audit StateGraph / terceiro parecer]
  A --> PG
  T --> A
  A --> H[Interrupt / aprovação humana]
  H -->|Editar| V
  H -->|Aprovar ou rejeitar| F[JSON final]
```

O Agent Server é a única autoridade sobre threads/runs na API. O FastAPI recebe o arquivo, indexa e encaminha operações de execução ao servidor. O grafo também pode ser executado isoladamente com PostgresSaver (`scripts/standalone.py`). Não há frontend nem suíte de testes automatizados. As POCs não integram o fluxo principal.

## 2. Pré-requisitos

- Python 3.14 para desenvolvimento local, conforme definição do projeto. As dependências não foram resolvidas em um ambiente 3.14 nesta entrega; se uma biblioteca nativa (ONNX Runtime, psycopg, OCR ou LangGraph API) ainda não tiver wheel compatível, utilize Python 3.12 em ambiente separado. Deployment Docker utiliza Python 3.12.
- Ollama executando Qwen 2.5 7B e BGE-M3; Tesseract com idioma português para PDFs escaneados (opcional se utilizar RapidOCR ou TXT).
- Conta Supabase com acesso à conexão PostgreSQL, LangSmith para tracing e Docker Desktop com WSL2 somente para a validação do deployment.
- Postman para requisições manuais. Use contratos públicos; não envie documentos sigilosos a serviços externos.

### Windows / PowerShell

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
Copy-Item .env.example .env
ollama pull qwen2.5:7b
ollama pull bge-m3
ollama list
```

Se necessário: `py -3.12 -m venv .venv312` e instale as mesmas dependências. Não altere o modelo sem registrar a alteração nas POCs.

## 3. Supabase

Crie um projeto em https://supabase.com. No SQL Editor execute `migrations/001_pgvector.sql`. Em Connect, obtenha a URI PostgreSQL direta (IPv6 quando disponível) ou o Session Pooler (porta 5432). Preencha `SUPABASE_DB_URL` com senha codificada para URL quando necessário. O SQL usa a extensão `vector` no schema `extensions` (padrão esperado no Supabase); se a extensão já existir em outro schema, ajuste as referências SQL e Python de forma consistente. Não use o anon key nem exponha a senha. A tabela usa RLS sem política pública, destinada apenas ao backend confiável. A conexão privilegiada acessa todos os contratos; a aplicação filtra todas as consultas por UUID e modelo. Esta é uma aplicação acadêmica de operador único, não um sistema multi-tenant.

Para demonstração standalone, use outro banco PostgreSQL ou uma conexão com `search_path` dedicado e configure `CHECKPOINT_DB_URL`; não misture tabelas de checkpoints manuais com o banco administrado pelo Agent Server.

## 4. Configuração

Edite `.env` conforme `.env.example`. Nunca envie `.env` para GitHub. Gere três segredos diferentes (`APP_API_TOKEN`, `REVIEW_API_TOKEN`, `REVIEW_SIGNING_KEY`) com:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Repita o comando para cada segredo. `REVIEWER_NAME` identifica o operador humano autorizado. O token de revisor é adicional ao token da API. O segredo de assinatura é compartilhado exclusivamente pelos dois processos locais, não pelo Postman. Configure `LANGSMITH_API_KEY` e `LANGSMITH_PROJECT`. Para desativar temporariamente o envio de traces, `LANGSMITH_TRACING=false`. Traces podem incluir documentos públicos, mensagens e resultados; configure acesso e retenção, não insira dados confidenciais.

Para Tesseract no Windows, informe o caminho em `TESSERACT_CMD` (ex.: `C:\Program Files\Tesseract-OCR\tesseract.exe`) e instale `por.traineddata`. `OCR_ENGINE=rapidocr` seleciona o motor alternativo; valide sua qualidade em português. O pipeline TXT preserva os marcadores `=== PÁGINA N DE M ===` presentes no corpus; sem marcadores, página é null.

## 5. Executar localmente

Em dois terminais ativados, na raiz:

```powershell
langgraph dev --host 127.0.0.1 --no-reload
```

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

O primeiro inicia o Agent Server local (2024), com grafo `debenture_ai` e grafo individual `extraction`; use a URL do Studio impressa pela CLI. O segundo expõe a API em 8000 e a documentação Swagger em `/docs`. Confirme `AGENT_SERVER_URL=http://127.0.0.1:2024`. A API usa os endpoints nativos de threads/runs. A persistência do servidor dev depende da versão e dos arquivos locais: não apague o diretório de dados do servidor; para prova inequívoca de persistência PostgreSQL utilize também Docker ou o script standalone.

### Fluxo Postman

Importe `docs/Debenture_AI.postman_collection.json`. Preencha `api_token`, `review_token` e `base_url`; não salve segredos em coleções compartilhadas. Veja `docs/manual_execution.md` para a ordem e os exemplos de decisão. Upload somente indexa, processamento é iniciado em outra requisição. Use primeiro o TXT `evaluation/contracts/document_02.txt`. A análise pode demorar dezenas de minutos em CPU; configure timeout do Ollama/A2A conforme sua máquina e evite paralelismo. O endpoint de streaming repassa eventos SSE do Agent Server e não exibe raciocínio interno privado como explicação.

## 6. Deployment Docker

A mesma definição `langgraph.json` usa Python 3.12 e o Agent Server administra PostgreSQL e Redis. Não execute `langgraph dev` e `langgraph up` usando o mesmo conjunto de threads como se compartilhassem os estados.

1. Inicie Docker Desktop. Mantenha Ollama no host e confirme que o contêiner consegue acessar o serviço; use `OLLAMA_BASE_URL=http://host.docker.internal:11434` no ambiente do contêiner. Não exponha Ollama à internet. Em algumas instalações, será necessário ajustar `OLLAMA_HOST` e firewall para acesso apenas pela rede local Docker.
2. Preserve o `.env` local com os segredos; configure a URL Docker apenas no ambiente usado pelo `langgraph up` (o FastAPI host deve continuar acessando `localhost:11434`). O arquivo `.env` carregado pelo CLI deve conter a URL acessível ao contêiner durante o build/up; mantenha o mesmo segredo de revisão nos dois processos.
3. Execute `langgraph up` (porta padrão 8123; observe a saída da CLI). Se a CLI solicitar autenticação/licença, siga o fluxo oficial; não há licença fornecida neste pacote.
4. No terminal do FastAPI, configure `$env:AGENT_SERVER_URL="http://127.0.0.1:8123"` e `$env:OLLAMA_BASE_URL="http://localhost:11434"`, reinicie Uvicorn e inicie uma análise de contrato já indexado. O arquivo original não precisa ser compartilhado com o contêiner para essa fatia: o grafo consulta o Supabase.
5. Documente Studio, trace, thread/run, reinício e retomada. Não exponha as portas para a internet. A validação local não equivale a produção pública com autenticação, backup e monitoramento operacional completos. Logs dentro do contêiner são efêmeros se não houver volume; exporte-os ou use o trace.

O FastAPI fica no host; OCR e Tesseract não precisam ser executados no contêiner do grafo. Se a imagem do Agent Server recusar alguma dependência, ajuste versões e registre o lock da instalação efetivamente validada com `pip freeze`. Consulte https://docs.langchain.com/langsmith/local-server e https://docs.langchain.com/langsmith/cli.

### Persistência independente do Agent Server

Com `CHECKPOINT_DB_URL` preenchida e um UUID de thread escolhido:

```powershell
python -m scripts.standalone start <THREAD_UUID> --contract-id <CONTRACT_UUID>
python -m scripts.standalone status <THREAD_UUID>
python -m scripts.standalone resume <THREAD_UUID> --decision-file docs/approve.json
```

Encerre o processo após o interrupt e execute `status` em outro processo para provar persistência. O script pede token do revisor. Use apenas um processo por thread no modo standalone; concorrência oficial demonstrada via Agent Server.

## 7. POCs e avaliação

Veja [pocs/README.md](pocs/README.md) para os comandos das três POCs: ReAct × Reflexion, LangGraph × OpenAI Agents SDK, centralização × hierarquia. Não há CrewAI nem dependência exclusiva de outro framework na aplicação principal. A comparação com SDK também ilustra Agent-as-a-Tool.

Veja [evaluation/README.md](evaluation/README.md) para os contratos originais, referências parciais, dataset e avaliadores. As métricas dependem da execução manual. O repositório não contém testes Pytest, CI/CD ou resultados simulados.

## 8. Organização

| Pasta | Conteúdo |
|---|---|
| app/graphs | StateGraphs, roteamento, estado, ReAct |
| app/agents | Modelo, validador e auditor |
| app/tools | AgentTools de delegação |
| app/governance | Citações, consenso e decisão humana assinada |
| app/interoperability | Adaptador interno A2A 0.3 |
| app/services | Serviços reaproveitados, indexação e PGVector |
| app/models | Schemas Pydantic |
| app/prompts | Prompts originais adaptados |
| app/routes | FastAPI e acesso ao Agent Server |
| pocs | Comparações independentes |
| evaluation | Contratos, datasets, referências e avaliadores |
| docs | Decisões, execução manual e roteiro do relatório |
| migrations | SQL do Supabase |
| scripts | Execução persistente standalone |

## 9. Limitações e status da entrega

A implementação foi preparada a partir do ZIP e relatório originais. A verificação realizada neste ambiente foi estática (sintaxe e integridade dos arquivos), não houve acesso ao Ollama do usuário, Supabase, Docker ou LangSmith. As dependências precisam ser instaladas e validadas no ambiente alvo. O projeto não é certificado para uso financeiro real: citações literais não garantem interpretação correta, modelos podem errar de forma correlacionada e o adaptador A2A é interno (não um servidor interoperável público). O modo Studio/Agent Server direto é reservado a um operador local confiável; não é uma fronteira de autenticação segura. Não declare métricas, erro corrigido com tracing ou deployment executado antes de realizar as evidências reais descritas em `docs/manual_execution.md`.

## 10. Referências

- https://github.com/pedrogd96/agent_debentures — projeto original
- https://data.anbima.com.br/busca/debentures — escrituras públicas
- https://docs.langchain.com/oss/python/langgraph/overview
- https://docs.langchain.com/oss/python/langgraph/persistence
- https://docs.langchain.com/oss/python/langgraph/interrupts
- https://docs.langchain.com/oss/python/langchain/multi-agent/subagents
- https://a2a-protocol.org/v0.3.0/specification/
- https://openai.github.io/openai-agents-python/multi_agent/
- https://openai.github.io/openai-agents-python/models/
- https://supabase.com/docs/guides/ai/semantic-search
- https://docs.langchain.com/langsmith/evaluation-types
