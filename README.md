# Debenture AI — Arquiteturas Multiagentes com LangGraph

Projeto acadêmico de Engenharia de IA, Machine Learning e Deep Learning, derivado de [agent_debentures](https://github.com/pedrogd96/agent_debentures).

O sistema automatiza a extração, validação e auditoria de informações de escrituras de debêntures. Recebe documentos PDF ou TXT, recupera cláusulas por RAG, coordena agentes especializados e disponibiliza um JSON estruturado com evidências e revisão humana. Quando há mais de uma série, considera somente a Primeira Série; em emissão de série única, considera essa série.

O projeto não realiza cálculos financeiros nem cadastra operações em sistemas externos. A interface de uso é a API REST (FastAPI), com Postman, LangSmith e Studio. Não há frontend nem suíte de testes automatizados.

## Sumário

- [1. Arquitetura](#1-arquitetura)
- [2. Pré-requisitos e instalação](#2-pré-requisitos-e-instalação)
- [3. Configuração do ambiente](#3-configuração-do-ambiente)
- [4. Executar as POCs](#4-executar-as-pocs)
- [5. Executar a aplicação](#5-executar-a-aplicação)
- [6. Testar a API no Postman](#6-testar-a-api-no-postman)
- [7. Status e interpretação do resultado](#7-status-e-interpretação-do-resultado)
- [8. Observabilidade e avaliação](#8-observabilidade-e-avaliação)
- [9. Deployment e persistência alternativa](#9-deployment-e-persistência-alternativa)
- [10. Solução de problemas](#10-solução-de-problemas)
- [11. Estrutura e limitações](#11-estrutura-e-limitações)

Para exemplos completos de `APPROVE`, `REJECT` e `EDIT`, consulte também [human_in_the_loop_resume.md](human_in_the_loop_resume.md), que deve ficar na raiz do repositório junto deste README.

## 1. Arquitetura

| Componente | Responsabilidade |
|---|---|
| FastAPI | Upload, indexação, início, consulta e retomada das execuções. |
| LangGraph Agent Server | Assistants, threads, runs e checkpoints do sistema multiagente. |
| GPT-4o-mini / OpenAI | Inferência, extração estruturada, roteamento semântico, validação e auditoria. |
| Ollama / BGE-M3 | Geração local dos embeddings de 1.024 dimensões, inclusive nas consultas. |
| Supabase / PostgreSQL / PGVector | Persistência dos contratos e chunks e recuperação híbrida (vetorial e lexical). |
| LangSmith / Studio | Tracing, inspeção dos grafos, acompanhamento da execução e apoio à avaliação. |
| Pydantic | Schemas dos parâmetros contratuais, evidências, decisões e resultado. |

```mermaid
flowchart TD
    U[Postman] --> API[FastAPI]
    API --> I[PDF ou TXT / OCR / chunking / BGE-M3]
    I --> PG[(Supabase PGVector)]
    API --> S[LangGraph Agent Server]
    S --> G[Supervisor StateGraph]
    G --> E[Extraction Agent: ReAct em quatro etapas]
    E --> PG
    E --> V[Validation Agent: delegação A2A interna]
    V --> PG
    V -->|Validação inicial ou reprocessamento| R[Agent Router]
    V -->|Após EDIT| A
    R -->|REEXTRACT| E
    R -->|REVALIDATE| V
    R -->|CONSENSUS| C[Consenso ponderado e terceiro parecer]
    C --> A[Audit Agent]
    R -->|AUDIT| A
    A --> PG
    A --> H[Checkpoint humano]
    H -->|EDIT: nova validação e auditoria| V
    H -->|APPROVE ou REJECT| F[Resultado JSON]
    F --> API
```

O Agent Server coordena os agentes, o FastAPI faz a validação de acesso e encaminha as operações, e o Supabase não é responsável pelos checkpoints da execução normal. As POCs são experimentos separados e não fazem parte do fluxo de análise.

## 2. Pré-requisitos e instalação

### 2.1. Ferramentas

- Python 3.14 (ambiente local utilizado no desenvolvimento). Se uma dependência nativa não estiver disponível para 3.14, use Python 3.12 em um ambiente virtual separado. O deployment está configurado para Python 3.12 em `langgraph.json`.
- [Ollama](https://ollama.com/download), executando localmente o modelo de embeddings BGE-M3.
- [Postman](https://www.postman.com/downloads/), preferencialmente o aplicativo Desktop.
- Contas na [OpenAI Platform](https://platform.openai.com/), [Supabase](https://supabase.com/dashboard) e [LangSmith](https://smith.langchain.com/).
- Tesseract instalado com o idioma português, somente se utilizar `OCR_ENGINE=tesseract` para PDFs. RapidOCR é a alternativa disponível; a entrada TXT não utiliza OCR.
- Docker Desktop com WSL2, somente para a validação opcional via `langgraph up`.

**Atenção:** na versão final, o Ollama é usado para embeddings e o modelo de linguagem é acessado pela API da OpenAI. Não é necessário baixar o Qwen para executar a versão final ou as POCs atualizadas.

### 2.2. Ambiente virtual e dependências

Abra o PowerShell na raiz do repositório (diretório que contém `app/`, `pocs/`, `requirements.txt` e `langgraph.json`):

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1

python --version
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# Dependências adicionais da POC OpenAI Agents SDK
python -m pip install -r pocs/02_orchestrator_comparison/requirements.txt

# Conferir o ambiente
python -m pip check
python -c "import langgraph, langchain_openai, fastapi, psycopg; print('Dependencias principais OK')"
python -c "import openai, agents; print('Dependencias da POC SDK OK')"
langgraph --help
```

O arquivo `requirements.txt` da versão atualizada já inclui `langchain-openai` e `langgraph-cli[inmem]`. As demais POCs reutilizam as dependências da aplicação principal. A biblioteca importada em Python como `agents` é instalada pelo pacote **openai-agents**, não pelo pacote `agents`.

Se estiver usando uma cópia anterior do código sem essas dependências, atualize o `requirements.txt` conforme a versão final ou instale as dependências faltantes:

```powershell
python -m pip install "langchain-openai>=1.0,<2" "langgraph-cli[inmem]>=0.4,<1"
python -m pip install "openai-agents>=0.2,<2" openai
```

Caso o PowerShell bloqueie a ativação do ambiente, você pode permiti-la somente no processo atual, sem alterar a política global:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

Caso seja necessário utilizar Python 3.12:

```powershell
py -3.12 -m venv .venv312
.\.venv312\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r pocs/02_orchestrator_comparison/requirements.txt
```

No VS Code, selecione o interpretador do mesmo ambiente em **Python: Select Interpreter**. Use esse ambiente em todos os terminais e nas POCs; verifique com `python -c "import sys; print(sys.executable)"`.

### 2.3. Ollama e entradas de documentos

Após instalar o Ollama, abra o aplicativo e execute:

```powershell
ollama pull bge-m3
ollama list
Invoke-RestMethod http://localhost:11434/api/tags
```

Se o serviço não estiver ativo, inicie `ollama serve` em um terminal separado. Não inicie uma segunda instância se a porta 11434 já estiver em uso pelo Ollama.

Para PDFs digitalizados com Tesseract:

1. Instale o executável do [Tesseract OCR](https://tesseract-ocr.github.io/tessdoc/Installation.html) e os dados do idioma português (`por.traineddata`).
2. Configure `OCR_ENGINE=tesseract` e `TESSERACT_CMD` com o caminho do executável, caso não esteja no PATH.
3. Confira a presença do idioma:

```powershell
& "C:/Program Files/Tesseract-OCR/tesseract.exe" --list-langs
```

Para o motor alternativo, configure `OCR_ENGINE=rapidocr`. As dependências RapidOCR e ONNX Runtime já estão no requirements principal.

Para o primeiro teste, utilize `evaluation/contracts/document_02.txt` (Energisa Acre), em UTF-8. Assim, evita-se o custo e as variações de qualidade do OCR. O extrator TXT preserva a página quando existem marcadores explícitos, como `=== PÁGINA 8 DE 90 ===`; sem marcadores, a página pode ser `null`.

## 3. Configuração do ambiente

### 3.1. Criar o arquivo .env.example e o .env

O arquivo `.env.example` é um modelo sem credenciais, que pode ser versionado. O arquivo `.env` é a configuração real e não deve ser enviado ao GitHub.

Se não existir o exemplo na raiz, crie-o com:

```powershell
if (-not (Test-Path .env.example)) { New-Item -ItemType File .env.example }
notepad .env.example
```

Preencha o exemplo com o conteúdo abaixo e salve em UTF-8 (sem BOM). Se já houver um exemplo da fase inicial, atualize-o para remover as variáveis obsoletas usadas pela LLM local.

```dotenv
# Modelo de linguagem — OpenAI
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
OPENAI_TIMEOUT_SECONDS=120
OPENAI_MAX_OUTPUT_TOKENS=4096

# Embeddings locais — Ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_EMBEDDING_MODEL=bge-m3

# Banco de conhecimento
SUPABASE_DB_URL=
# PostgreSQL separado para o modo standalone; opcional no modo Agent Server
CHECKPOINT_DB_URL=

# Observabilidade
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=debenture-ai-multiagent
# LANGSMITH_ENDPOINT=https://api.smith.langchain.com
# LANGSMITH_WORKSPACE_ID=

# API / Agent Server
AGENT_SERVER_URL=http://127.0.0.1:2024
APP_API_TOKEN=
REVIEW_API_TOKEN=
REVIEW_SIGNING_KEY=
REVIEWER_NAME=analista-local

# OCR e delegação A2A
OCR_ENGINE=tesseract
TESSERACT_CMD=
A2A_TIMEOUT_SECONDS=600
```

Crie o `.env` a partir do modelo **somente se ainda não existir**:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Preencha o `.env` com valores reais seguindo as próximas seções. Se ele já estiver configurado, atualize-o manualmente para não perder as credenciais existentes. Não adicione espaços ao redor de `=`. Reinicie os processos após modificar a configuração.

Verifique se o `.gitignore` contém as entradas abaixo (a exceção permite versionar apenas o exemplo sem segredos):

```gitignore
.env
.env.*
!.env.example
.venv/
.venv312/
uploads/
logs/
.langgraph_api/
__pycache__/
```

### 3.2. OpenAI — chave, cobrança e modelo

1. Acesse [OpenAI Platform](https://platform.openai.com/) e entre na organização/projeto que utilizará para a API.
2. Em [Billing](https://platform.openai.com/settings/organization/billing/overview), configure o pagamento e adicione créditos ou habilite o faturamento, conforme a opção da sua conta. Verifique a recarga automática e os limites/orçamentos aplicáveis. A assinatura do ChatGPT não substitui a cobrança da API.
3. Abra [API keys](https://platform.openai.com/api-keys), selecione o projeto correto e crie uma nova chave secreta.
4. Copie a chave no momento da criação e preencha `OPENAI_API_KEY` no `.env`.
5. Defina `OPENAI_MODEL=gpt-4o-mini`, modelo utilizado na versão final. Ao executar, o consumo da API gera cobrança. Consulte [Usage](https://platform.openai.com/usage) e os traces do LangSmith.

Parâmetros da implementação (`app/agents/llm_service.py`):

| Variável | Valor inicial / origem |
|---|---|
| `OPENAI_API_KEY` | Chave secreta criada no portal da OpenAI. |
| `OPENAI_MODEL` | `gpt-4o-mini`. Mantenha o mesmo modelo nas POCs comparativas. |
| `OPENAI_TIMEOUT_SECONDS` | `120`, limite de tempo por chamada ao modelo, em segundos. O serviço também configura até dois retries do cliente. |
| `OPENAI_MAX_OUTPUT_TOKENS` | `4096`, limite de tokens de saída por chamada. Não é o limite total de tokens da análise. |

Teste de conectividade (faz uma pequena chamada à API; executado na raiz):

```powershell
python -c "from app.agents.llm_service import model; print(model().invoke('Responda apenas OK.').content)"
```

Esperado: resposta textual correspondente a OK. Se receber 401, confira a chave; se receber 429, verifique o tipo de erro, saldo, quotas e limites de requisições no portal.

### 3.3. Ollama — serviço de embeddings

| Variável | Valor / origem |
|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` no ambiente local. Use a URL do serviço Ollama que atende à aplicação. |
| `OLLAMA_EMBEDDING_MODEL` | `bge-m3`, nome do modelo baixado via `ollama pull bge-m3`. |

O código exige vetores de 1.024 dimensões. Não troque o modelo de embeddings sem reavaliar a dimensão, o schema e a necessidade de reindexar os contratos. O modelo de geração da OpenAI pode ser alterado independentemente do BGE-M3.

Teste local de embeddings (não utiliza a chave da OpenAI):

```powershell
python -c "from app.services.embedding_service import create_embedding_model; print(len(create_embedding_model().embed_query('debentures')))"
```

Esperado: `1024`.

### 3.4. Supabase — criação do banco e SUPABASE_DB_URL

O Supabase é utilizado na nuvem; não é necessário subir um servidor Supabase local para este projeto.

1. Acesse [Supabase Dashboard](https://supabase.com/dashboard) e crie um projeto em uma organização.
2. Escolha o nome, a região e uma senha forte do banco PostgreSQL. Guarde-a em local seguro. Essa senha é a senha do banco, não a senha da sua conta Supabase.
3. No projeto, abra **SQL Editor → New query**. Copie todo o conteúdo de [migrations/001_pgvector.sql](migrations/001_pgvector.sql), execute e confira que não houve erro. A migration cria a extensão `vector`, o schema privado `debenture_private`, as tabelas `contracts` e `contract_chunks` e a proteção por RLS.
4. Clique em **Connect** no dashboard e selecione a connection string PostgreSQL (URI). Para redes IPv4, prefira **Session pooler** na porta 5432. A conexão direta é uma alternativa quando sua rede consegue alcançar o host direto (normalmente IPv6).
5. Copie a URI e substitua o marcador de senha pela senha do banco. Mantenha exatamente o host, usuário e nome de banco informados pelo painel. Adicione `sslmode=require` se não estiver presente na URI, usando `?` para o primeiro parâmetro ou `&` se já houver parâmetros.

Exemplo de URI do Session pooler (valores fictícios):

```dotenv
SUPABASE_DB_URL=postgresql://postgres.PROJECT_REF:SENHA_CODIFICADA@POOLER_HOST:5432/postgres?sslmode=require
```

Exemplo de conexão direta:

```dotenv
SUPABASE_DB_URL=postgresql://postgres:SENHA_CODIFICADA@db.PROJECT_REF.supabase.co:5432/postgres?sslmode=require
```

Se a senha contiver caracteres reservados de URL (como `@`, `#` ou `:`), codifique apenas a senha, não a URI inteira. Este comando solicita a senha sem eco e imprime a versão codificada; não compartilhe sua saída:

```powershell
python -c "from getpass import getpass; from urllib.parse import quote; print(quote(getpass('Senha do banco: '), safe=''))"
```

Não use `anon key`, chave pública, chave service_role ou uma URL HTTPS do Supabase como `SUPABASE_DB_URL`: o código usa psycopg e precisa da conexão PostgreSQL.

Validação da migration no SQL Editor:

```sql
SELECT extname, extnamespace::regnamespace AS schema
FROM pg_extension
WHERE extname = 'vector';

SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'debenture_private'
ORDER BY table_name;
```

Esperado: extensão `vector` no schema `extensions` e as duas tabelas. Caso o PGVector esteja em outro schema, confira a migration e as referências do código antes de alterar a instalação.

Teste da conexão da aplicação (sem imprimir a URI):

```powershell
python -c "from app.services.vector_store_service import connection; c=connection(); print(c.execute('SELECT 1 AS ok').fetchone()); c.close()"
```

Esperado: `{'ok': 1}`. Use a conexão de sessão ou direta, evitando o pooler de transação (porta 6543), principalmente para recursos que dependem de sessão.

Documentação oficial: [Connecting to Postgres](https://supabase.com/docs/guides/database/connecting-to-postgres) e [PGVector](https://supabase.com/docs/guides/ai/vector-columns).

### 3.5. CHECKPOINT_DB_URL — banco de checkpoints

As duas variáveis de banco têm finalidades diferentes:

| Variável | Uso |
|---|---|
| `SUPABASE_DB_URL` | Obrigatória tanto no FastAPI quanto no grafo. Armazena contratos, chunks e embeddings. |
| `CHECKPOINT_DB_URL` | Obrigatória apenas se executar `scripts/standalone.py`, que utiliza `PostgresSaver` explicitamente. |

No fluxo principal com `langgraph dev`, o Agent Server administra o estado local (inclusive no diretório `.langgraph_api/`, conforme a versão). Com `langgraph up`, o servidor administra seu PostgreSQL. O projeto não encaminha `CHECKPOINT_DB_URL` automaticamente para esses dois modos.

Para usar o modo standalone:

1. Crie um banco PostgreSQL dedicado aos checkpoints (por exemplo, um segundo projeto privado no Supabase, seguindo o processo de criação acima).
2. Obtenha sua URI PostgreSQL direta ou Session pooler via **Connect**.
3. Preencha `CHECKPOINT_DB_URL=postgresql://.../postgres?sslmode=require` usando as credenciais desse banco, com a mesma regra de codificação da senha.

Não é necessário executar a migration do RAG nesse banco dedicado. O script chama `PostgresSaver.setup()` para criar as tabelas de checkpoints, portanto a credencial precisa de permissões adequadas.

Se for utilizar somente a API e o Agent Server, deixe `CHECKPOINT_DB_URL=` em branco. Não confunda a persistência do índice vetorial com os checkpoints.

### 3.6. LangSmith — tracing e Studio

1. Acesse [LangSmith](https://smith.langchain.com/) e selecione o workspace do projeto.
2. Abra **Settings → API Keys** e crie uma chave com acesso ao workspace. Copie-a e configure `LANGSMITH_API_KEY`.
3. Em **Tracing**, crie ou selecione o projeto `debenture-ai-multiagent` (o primeiro trace também pode criar o projeto). O nome deve coincidir com `LANGSMITH_PROJECT`.
4. Mantenha `LANGSMITH_TRACING=true` para enviar os traces. Para utilizar uma região ou instalação diferente, configure `LANGSMITH_ENDPOINT` com o endpoint do workspace. Se a chave for de escopo organizacional e exigir um workspace, obtenha o ID nas configurações e preencha `LANGSMITH_WORKSPACE_ID`.

| Variável | Origem / finalidade |
|---|---|
| `LANGSMITH_API_KEY` | Chave do LangSmith, diferente da chave OpenAI. |
| `LANGSMITH_PROJECT` | Nome do projeto de tracing escolhido por você. |
| `LANGSMITH_TRACING` | `true` para observabilidade; `false` para desativar o envio de traces. |
| `LANGSMITH_ENDPOINT` / `LANGSMITH_WORKSPACE_ID` | Opcionais, de acordo com o workspace e a chave. |

Os traces podem conter prompts, respostas e trechos de documentos. Utilize contratos públicos e não envie credenciais ou documentos sigilosos. Mais informações em [LangSmith](https://docs.langchain.com/langsmith/observability).

### 3.7. Tokens da API, assinatura e demais parâmetros

Gere **três valores aleatórios diferentes**, executando o comando abaixo uma vez para cada segredo:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Não é necessário obter esses três segredos de nenhum serviço externo. São valores escolhidos localmente por você, mantidos fixos no `.env` enquanto utilizar a aplicação.

| Variável | Como definir e utilizar |
|---|---|
| `APP_API_TOKEN` | Primeiro segredo. Envie seu valor no header `X-API-Token` no Postman. |
| `REVIEW_API_TOKEN` | Segundo segredo. Envie seu valor no header `X-Review-Token` somente para `/resume`, além do token da API. |
| `REVIEW_SIGNING_KEY` | Terceiro segredo. Chave HMAC-SHA256 que o backend usa para assinar a decisão de revisão. Não enviar ao Postman. Deve ser igual no FastAPI e no Agent Server. |
| `REVIEWER_NAME` | Identificador do operador, por exemplo `analista-local`. Registrado na decisão, não é uma autenticação individual. |
| `AGENT_SERVER_URL` | `http://127.0.0.1:2024` para o servidor dev; altere se ele utilizar outra porta. |
| `OCR_ENGINE` | `tesseract` ou `rapidocr`; aplica-se aos PDFs. |
| `TESSERACT_CMD` | Caminho do executável instalado, ex.: `"C:/Program Files/Tesseract-OCR/tesseract.exe"`. Deixe em branco se estiver no PATH ou se não usar Tesseract. |
| `A2A_TIMEOUT_SECONDS` | `600` segundos para aguardar a tarefa de validação delegada ao executor interno. Ajuste caso necessário, com base no trace. |

Nunca compartilhe os tokens/chaves e mantenha os servidores acessíveis somente localmente. Uma alteração dos segredos deve ser aplicada a ambos os processos antes de iniciar ou retomar uma análise.

As variáveis antigas `OLLAMA_MODEL`, `OLLAMA_CONTEXT_SIZE` e `OLLAMA_TIMEOUT_SECONDS`, ligadas à versão de inferência local, não são necessárias na versão final com OpenAI.

## 4. Executar as POCs

As seis POCs utilizam um conjunto fixo de cláusulas contratuais em `pocs/fixtures/energisa_clauses.json` e não dependem do Agent Server, do FastAPI, do Supabase ou da execução do Ollama. Precisam das bibliotecas instaladas, da chave OpenAI e do modelo configurado.

Execute sempre da **raiz do projeto**, no ambiente virtual ativado, com `python -m`. Isso evita o erro `ModuleNotFoundError: No module named 'app'` causado pela execução direta de um arquivo localizado em uma subpasta.

### 4.1. ReAct × Reflexion

```powershell
python -m pocs.01_reasoning_architectures.react
python -m pocs.01_reasoning_architectures.reflexion
```

- `pocs/results/react.json`
- `pocs/results/reflexion.json`

Compare acertos dos campos de referência, ausências, latência, tokens, chamadas e rejeições de evidências.

### 4.2. LangGraph × OpenAI Agents SDK

```powershell
python -m pocs.02_orchestrator_comparison.langgraph_agent
python -m pocs.02_orchestrator_comparison.openai_agents_sdk
```

- `pocs/results/langgraph_orchestrator.json`
- `pocs/results/openai_agents_orchestrator.json`

A POC do SDK deve utilizar a API da OpenAI, não o endpoint `/v1` do Ollama. A versão anterior do arquivo `pocs/02_orchestrator_comparison/openai_agents_sdk.py` ainda utilizava `OLLAMA_MODEL`; confira se o código entregue contém a versão corrigida, com `AsyncOpenAI` autenticado por `OPENAI_API_KEY` e `OpenAIChatCompletionsModel` configurado com `OPENAI_MODEL`.

Se precisar reconhecer ou atualizar o ponto de configuração de uma cópia antiga, o trecho equivalente é:

```python
from openai import AsyncOpenAI
from agents import OpenAIChatCompletionsModel
from app.config import required, setting

model_name = setting("OPENAI_MODEL", "gpt-4o-mini")
client = AsyncOpenAI(
    api_key=required("OPENAI_API_KEY"),
    timeout=float(setting("OPENAI_TIMEOUT_SECONDS", "120")),
)
model = OpenAIChatCompletionsModel(model=model_name, openai_client=client)
```

Preserve o restante da lógica de delegação e registre `model=model_name` no relatório JSON da POC. O SDK utiliza seu próprio mecanismo de tracing, que pode estar desabilitado na POC; a ausência do trace dessa POC no LangSmith não significa que a execução falhou.

Se ocorrer `ModuleNotFoundError: No module named 'agents'`, execute no mesmo ambiente:

```powershell
python -m pip install -r pocs/02_orchestrator_comparison/requirements.txt
python -m pip show openai-agents openai
python -c "import agents, openai; print('OK')"
```

### 4.3. Pattern-First: centralizada × hierárquica

```powershell
python -m pocs.03_pattern_first.centralized_agent
python -m pocs.03_pattern_first.hierarchical_agent
```

- `pocs/results/centralized_pattern.json`
- `pocs/results/hierarchical_pattern.json`

Compare latência, chamadas, tokens, votação ponderada e resposta. Em todas as comparações, mantenha modelo e corpus equivalentes. As POCs sobrescrevem seus respectivos JSONs em `pocs/results/`; preserve uma cópia dos resultados que sustentam o relatório antes de executar novamente. Não há comparação com CrewAI.

## 5. Executar a aplicação

Após configurar o ambiente, mantenha o Ollama ativo e o Supabase acessível. Abra dois terminais PowerShell na raiz do projeto e ative o mesmo ambiente virtual em cada um.

**Terminal 1 — Agent Server (LangGraph):**

```powershell
.\.venv\Scripts\Activate.ps1
langgraph dev --host 127.0.0.1 --port 2024 --no-reload
```

Aguarde a confirmação de que o servidor está pronto. Endereços:

- Agent Server: `http://127.0.0.1:2024`
- Documentação do Agent Server: `http://127.0.0.1:2024/docs`
- Studio: utilize a URL exibida pela CLI.

O arquivo `langgraph.json` disponibiliza os grafos `debenture_ai` (supervisor) e `extraction` (extração isolada). A API principal utiliza o assistant associado a `debenture_ai`. No Studio, selecione esse grafo para visualizar a coordenação completa.

**Terminal 2 — FastAPI:**

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- API de negócio: `http://127.0.0.1:8000`
- Swagger: `http://127.0.0.1:8000/docs`

Caso tenha optado por `.venv312`, substitua o caminho de ativação nos comandos. Não confunda a porta do FastAPI (8000) com a do Agent Server (2024). O Postman deve utilizar a porta **8000** para as requisições do projeto e a configuração normal deve ser `AGENT_SERVER_URL=http://127.0.0.1:2024`.

Teste rápido:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

O health check confirma que a API FastAPI está ativa, mas não valida automaticamente as conexões com Supabase, LangGraph, OpenAI ou Ollama.

## 6. Testar a API no Postman

### 6.1. Preparar a collection

Importe o arquivo [docs/Debenture_AI.postman_collection.json](docs/Debenture_AI.postman_collection.json) pelo menu **Import** do Postman. Configure as variáveis da collection ou do ambiente local:

| Variável | Valor inicial |
|---|---|
| `base_url` | `http://127.0.0.1:8000` |
| `api_token` | Valor real de `APP_API_TOKEN` no `.env`. |
| `review_token` | Valor real de `REVIEW_API_TOKEN` no `.env`. |
| `contract_id` | Vazio inicialmente; copiar do upload. |
| `thread_id` | Vazio inicialmente; copiar do início da análise. |
| `run_id` | Vazio inicialmente; copiar do início e atualizar após cada resume. |

Mantenha os valores dos tokens privados no ambiente local do Postman. Não exporte ou publique uma collection preenchida com segredos.

**Todas as rotas protegidas exigem `X-API-Token: {{api_token}}`. A retomada exige também `X-Review-Token: {{review_token}}`.** O health check é público. Nenhuma requisição deve receber a chave OpenAI, a URI do Supabase ou a chave HMAC.

O fluxo normal é:

```text
HEALTH → UPLOAD → START → STATUS / STREAM (opcional)
                       → WAITING_REVIEW → RESUME (EDIT, APPROVE ou REJECT)
                       → STATUS → RESULT
```

### 6.2. Requisição 1 — Verificar saúde da API

```http
GET {{base_url}}/health
```

Headers: nenhum obrigatório. Body: nenhum.

Resposta HTTP 200:

```json
{
  "status": "OK",
  "component": "FastAPI"
}
```

### 6.3. Requisição 2 — Upload e indexação do contrato

```http
POST {{base_url}}/contracts/upload
X-API-Token: {{api_token}}
```

No Postman:

1. Abra **Body → form-data**.
2. Adicione a key **`file`**.
3. Altere o tipo da key de **Text** para **File**.
4. Selecione `evaluation/contracts/document_02.txt` e clique em Send.

Não configure manualmente o boundary de `Content-Type`; o Postman gera o multipart/form-data.

A API aceita arquivos `.pdf` e `.txt`, com limite de 25 MiB. O upload realiza a leitura, OCR quando necessário, chunking, embeddings e gravação no Supabase. Essa etapa é síncrona para o cliente e pode demorar; ajuste o timeout do Postman se necessário.

Exemplo de resposta HTTP 201 (UUID e quantidade de chunks exemplificativos):

```json
{
  "contract_id": "11111111-1111-4111-8111-111111111111",
  "status": "INDEXED",
  "filename": "document_02.txt",
  "chunks": 280
}
```

Copie o **`contract_id` real** retornado para a variável do Postman. O status INDEXED confirma a indexação, não a análise financeira.

Para conferir o banco, execute no Supabase:

```sql
SELECT contract_id, filename, embedding_model, created_at
FROM debenture_private.contracts
ORDER BY created_at DESC;

-- Substitua pelo UUID real retornado no upload
SELECT contract_id, count(*) AS quantidade_chunks
FROM debenture_private.contract_chunks
WHERE contract_id = '11111111-1111-4111-8111-111111111111'
GROUP BY contract_id;
```

### 6.4. Requisição 3 — Iniciar análise multiagente

```http
POST {{base_url}}/contracts/{{contract_id}}/runs
X-API-Token: {{api_token}}
```

Body: **none** (sem JSON). Use um contrato já indexado.

Exemplo de resposta HTTP 202:

```json
{
  "thread_id": "22222222-2222-4222-8222-222222222222",
  "run_id": "33333333-3333-4333-8333-333333333333",
  "contract_id": "11111111-1111-4111-8111-111111111111"
}
```

Copie os IDs reais de `thread_id` e `run_id`. A thread identifica o estado persistente da análise; a run identifica a execução iniciada. A resposta 202 confirma que a execução foi aceita; ainda não contém os dados extraídos.

Cada chamada a este endpoint cria uma nova thread. É possível reanalisar o mesmo contrato sem repetir o upload, desde que a indexação permaneça disponível e compatível com o modelo de embeddings configurado.

### 6.5. Requisição 4 — Consultar estado da execução

```http
GET {{base_url}}/threads/{{thread_id}}/status
X-API-Token: {{api_token}}
```

Body: nenhum. HTTP 200 retorna o snapshot do Agent Server. Consulte periodicamente, sem iniciar outra análise.

Exemplo **abreviado** do estado aguardando revisão (o retorno real contém informações adicionais):

```json
{
  "values": {
    "contract_id": "11111111-1111-4111-8111-111111111111",
    "status": "WAITING_REVIEW",
    "review_rounds": 0,
    "stages": {},
    "findings": [],
    "consensus": [],
    "audit": {
      "passed": false,
      "violations": [],
      "pending": ["Pendência a conferir."]
    },
    "errors": []
  },
  "next": ["human_review"],
  "interrupts": [
    {
      "value": {
        "allowed": ["APPROVE", "REJECT", "EDIT"]
      }
    }
  ]
}
```

No resultado real, `stages` contém as etapas extraídas e suas evidências. Verifique:

| Campo | Interpretação |
|---|---|
| `values.stages` | Dados das quatro etapas: `identification`, `dates_values`, `interest_correction`, `amortization`. |
| `data` e `candidate_data` (por etapa) | Valores aceitos pela validação de evidências e candidatos originalmente produzidos pelo extrator. Um candidato pode ser descartado ou substituído. |
| `evidence` | Campo, referência do chunk, citação e página quando conhecida. |
| `missing_fields`, `unsupported_fields`, `rejected_evidence`, `field_conflicts` | Campos pendentes, dados sem sustentação, rejeições de citações e divergências entre tentativas. |
| `findings` e `finding_history` | Apontamentos entre agentes e histórico das validações. |
| `consensus` | Votos, pesos, proposta vencedora e aceitação. Um consenso pode ser incorreto. Após EDIT, o consenso anterior é limpo para a nova validação. |
| `audit` | Resultado da auditoria (`passed`), violações, pendências e campos confirmados. |
| `a2a` e `trajectory` | Tarefas delegadas, transições e eventos entre agentes. |
| `errors` | Falhas operacionais registradas. |
| `review_rounds` | Número de rodadas de edição humana utilizadas (máximo de uma). |
| `next` e `interrupts` | Próximos nós e interrupções. Confirmam se o grafo está realmente pausado. |

**Somente envie /resume quando houver `values.status = WAITING_REVIEW` e `human_review` em `next`.** Consulte também as ações permitidas em `interrupts[].value.allowed` (a estrutura de interrupções pode variar conforme a versão do servidor).

### 6.6. Requisição 5 — Acompanhamento por streaming (SSE, opcional)

```http
GET {{base_url}}/threads/{{thread_id}}/runs/{{run_id}}/stream
X-API-Token: {{api_token}}
Accept: text/event-stream
```

Body: nenhum. O endpoint transmite os eventos do Agent Server como Server-Sent Events em vez de esperar pelo JSON completo. Utiliza o `run_id` da execução atual; atualize-o depois de cada resume. Utilize uma aba separada no Postman para acompanhar a requisição.

Exemplo de uso alternativo pelo PowerShell (informe os IDs e o token reais; não compartilhe o comando expandido):

```powershell
$apiToken = Read-Host "APP_API_TOKEN"
$threadId = Read-Host "thread_id"
$runId = Read-Host "run_id"
curl.exe -N -H "X-API-Token: $apiToken" -H "Accept: text/event-stream" "http://127.0.0.1:8000/threads/$threadId/runs/$runId/stream"
```

O cliente pode encerrar o stream quando a execução termina ou é interrompida. O endpoint foi implementado, mas não foi validado no Postman durante os testes acadêmicos registrados. Se não estiver disponível ou o cliente estiver armazenando os eventos antes de exibi-los, utilize a consulta de status e o LangSmith; confira a compatibilidade da versão do Agent Server.

### 6.7. Requisição 6 — Revisão humana e retomada

```http
POST {{base_url}}/threads/{{thread_id}}/resume
X-API-Token: {{api_token}}
X-Review-Token: {{review_token}}
Content-Type: application/json
```

No Postman, selecione **Body → raw → JSON**. As decisões são mutuamente exclusivas na mesma interrupção.

Exemplo de aprovação após conferência:

```json
{
  "decision": "APPROVE",
  "reason": "Conferi as informações extraídas e suas evidências na escritura.",
  "edits": []
}
```

Exemplo de rejeição:

```json
{
  "decision": "REJECT",
  "reason": "A análise contém divergências que não podem ser confirmadas com as evidências disponíveis.",
  "edits": []
}
```

A decisão `EDIT` permite corrigir um ou mais campos na mesma rodada e exige evidências contratuais para os valores preenchidos. Consulte o guia [human_in_the_loop_resume.md](human_in_the_loop_resume.md) para o body de edição, SQL de consulta das cláusulas e exemplos reais.

Todas as decisões aceitas retornam HTTP 202 e o identificador de uma nova execução **na mesma thread**:

```json
{
  "thread_id": "22222222-2222-4222-8222-222222222222",
  "run_id": "44444444-4444-4444-8444-444444444444"
}
```

Atualize `run_id`, não altere `thread_id`, e volte a consultar o status. Após EDIT, aguarde a nova validação e auditoria, até a próxima interrupção `WAITING_REVIEW`; então escolha APPROVE ou REJECT. Há no máximo uma rodada de edição por análise.

Não envie `review_id`, assinatura, `REVIEW_SIGNING_KEY`, `run_id` ou nome do revisor no body. O FastAPI obtém o estado, registra a identificação do revisor e assina a decisão internamente.

### 6.8. Requisição 7 — Consultar o resultado final

```http
GET {{base_url}}/threads/{{thread_id}}/result
X-API-Token: {{api_token}}
```

Body: nenhum. HTTP 200.

Enquanto o processamento não finalizou, o formato normalmente será:

```json
{
  "status": "WAITING_REVIEW",
  "result": null
}
```

Exemplo ilustrativo de resultado final com pendência (etapas e detalhes abreviados):

```json
{
  "status": "NEEDS_REVIEW",
  "result": {
    "contract_id": "11111111-1111-4111-8111-111111111111",
    "status": "NEEDS_REVIEW",
    "stages": {
      "dates_values": {
        "data": {
          "data_emissao": "2024-12-15",
          "data_vencimento": "2029-12-15",
          "valor_total_emissao_maximo": 140000000.0
        }
      }
    },
    "findings": [],
    "consensus": [],
    "audit": {
      "passed": false,
      "violations": [],
      "pending": ["amortization.parcelas_amortizacao: evidência insuficiente na auditoria."]
    },
    "review": {
      "decision": {
        "decision": "APPROVE",
        "reason": "Conferi as cláusulas disponíveis.",
        "edits": []
      }
    },
    "errors": []
  }
}
```

O objeto real contém as etapas e respectivas evidências, decisões de consenso, auditoria, decisão humana (se registrada) e falhas operacionais. Use `/status` para obter também o histórico, as tarefas A2A e a trajetória, pois `/result` é a estrutura consolidada.

**NEEDS_REVIEW com `next: []` é um resultado finalizado, não uma execução pausada.** Não tente enviá-lo diretamente para `/resume` novamente. Investigue as pendências e, se necessário, inicie uma nova análise com o mesmo contract_id.

## 7. Status e interpretação do resultado

### 7.1. Status da aplicação

| Status | Momento / significado | Próxima ação |
|---|---|---|
| `OK` | Health check do FastAPI. | Prosseguir com os testes. |
| `INDEXED` | Upload e indexação concluídos. | Iniciar análise. |
| `PENDING` | Valor padrão de `/result` quando o estado ainda não contém status. | Consultar novamente o estado. |
| `RUNNING` | O supervisor inicializou o processamento. | Acompanhar o status/tracing. |
| `WAITING_REVIEW` | Grafo interrompido para revisão humana. | Confirmar `next` e enviar uma decisão permitida. |
| `EDITED` | Alterações humanas aplicadas; revalidação e auditoria em andamento. | Aguardar novo checkpoint. |
| `REVIEWED` | Aprovação humana recebida; finalização verifica os guardrails. | Aguardar resultado final. |
| `APPROVED` | Status terminal: aprovação humana, quatro etapas presentes, campos obrigatórios completos, auditoria aprovada e ausência de erros operacionais. | Conferir e armazenar o JSON final. |
| `REJECTED` | Status terminal: análise rejeitada pelo revisor. | Armazenar resultado ou iniciar nova análise se necessário. |
| `NEEDS_REVIEW` | Status terminal: aprovação definitiva não concedida devido a pendências, faltas, auditoria reprovada ou falha na revisão/processamento. | Investigar `audit`, `errors` e `findings`; abrir nova thread se precisar de outra análise. |
| `FAILED` | Status admitido pelo schema final `ContractResult`, mas não atribuído explicitamente pelo fluxo atual do supervisor. Uma falha inesperada pode aparecer no status técnico do run sem produzir JSON final. | Consultar trace, console e status técnico do Agent Server. |

`RUNNING`, `WAITING_REVIEW`, `EDITED` e `REVIEWED` são estados do processamento; os dois últimos podem ser transitórios e passar sem aparecer em uma consulta manual. Os códigos HTTP (200, 201, 202 etc.) não representam a aprovação do contrato.

Os estados técnicos de uma run do próprio Agent Server são independentes do campo `values.status`. Um trace pode estar marcado como sucesso porque o processamento chegou ao checkpoint humano, mesmo quando a auditoria financeira falhou.

### 7.2. Estados das tarefas A2A

| Estado | Significado |
|---|---|
| `submitted` | Tarefa submetida ao agente validador. |
| `working` | Validação em execução. |
| `completed` | Tarefa retornada sem erros reportados pelo validador. |
| `failed` | Falha, timeout ou erros reportados na tarefa. |

As tarefas A2A são estruturas internas de cooperação. Uma tarefa completed não garante que os valores foram confirmados.

### 7.3. Tipos de apontamentos (findings)

| Tipo | Significado |
|---|---|
| `missing` | Campo ausente no extrator. |
| `unsupported` | Proposta sem evidência literal verificável. |
| `unconfirmed` | Validador não conseguiu confirmar o valor; isso não equivale automaticamente a erro. |
| `conflict` | Interpretações divergentes. |
| `instruction` | Violação de instrução ou regra de negócio. |

O supervisor pode escolher reextração (`REEXTRACT`), revalidação (`REVALIDATE`), consenso (`CONSENSUS`) ou auditoria (`AUDIT`), com limites determinísticos de reprocessamento. A opção interna `HUMAN` do roteador é normalizada para consenso ou auditoria, pois o checkpoint humano ocorre depois da auditoria.

### 7.4. Concorrência

A API configura `multitask_strategy: reject` no Agent Server para início e retomada. Na mesma thread, solicitações sobrepostas são rejeitadas ou não atendem mais às condições de revisão. Diferentes chamadas de início criam threads diferentes: não existe um bloqueio global por contrato.

Para testar as três decisões, abra uma nova análise do mesmo contrato se a thread anterior já tiver terminado. Não envie APPROVE e REJECT simultaneamente. O mecanismo de concorrência está configurado, mas não foi exercitado em teste específico pelo autor do relatório.

## 8. Observabilidade e avaliação

### 8.1. LangSmith, logs e evidências

No workspace LangSmith, selecione **Tracing → debenture-ai-multiagent**. Localize a execução de indexação (`index_contract`) e o grafo supervisor (`debenture_ai`).

Ao expandir os nós, confira as consultas e cláusulas recuperadas, chamadas GPT-4o-mini, tokens, latências, resultados intermediários, roteamento e estado do checkpoint. Utilize o Studio para visualizar a estrutura dos grafos. Os logs locais de indexação e análise são salvos em `logs/` com referência ao contrato; mantenha-os privados quando contiverem informações sensíveis.

Para documentar um teste, preserve os snapshots de `/status` antes e após a revisão, a resposta de `/result`, os IDs correspondentes, as evidências contratuais e os traces. Registre o modelo realmente utilizado e a unidade do tempo: por exemplo, 2,23 h são horas decimais, não 2 h 23 min.

### 8.2. Dataset e avaliadores

O corpus em `evaluation/contracts/` contém Energisa Acre em PDF/TXT e Alcoeste em PDF (dois contratos distintos). Os testes acadêmicos desta disciplina foram feitos com a versão TXT da Energisa Acre; os demais documentos estão disponíveis para ampliar a avaliação.

Salve a resposta completa de `GET /threads/{{thread_id}}/status` em arquivo UTF-8, por exemplo em `evaluation/results/state.json`, e execute na raiz:

```powershell
python -m evaluation.run_evaluation evaluation/results/state.json evaluation/ground_truth/energisa_partial.json --output evaluation/results/evaluation_energisa.json
```

Para Alcoeste, use `evaluation/ground_truth/alcoeste_partial.json` após executar o contrato correspondente.

O script gera avaliação heurística por resposta, por passos e por trajetória (respectivamente `response`, `steps` e `trajectory`). Uma referência parcial não mede a acurácia de todos os campos; a existência de citações não garante sua fidelidade semântica. A avaliação de trajetória aplica verificações condicionais que não exercitam todos os ramos.

Opcionalmente, após verificar manualmente as referências e alterar seu `review_status` para `VERIFIED`, publique o dataset:

```powershell
python -m evaluation.publish_dataset --name debenture-ai-gold-01
```

O script ignora referências não verificadas. Não publique como padrão ouro dados ainda não conferidos, nem afirme que houve publicação se ela não foi executada. Veja [evaluation/README.md](evaluation/README.md). Os avaliadores são scripts acionados manualmente; não há Pytest ou CI automatizada.

## 9. Deployment e persistência alternativa

### 9.1. Validação de deployment local em Docker (opcional)

O desenvolvimento e os testes do projeto foram realizados com `langgraph dev`. O arquivo `langgraph.json` está preparado para deployment com Python 3.12; a validação de Docker permanece uma etapa opcional não exercitada no relatório. A execução abaixo é um roteiro, não uma evidência de implantação validada.

1. Pare o Agent Server dev e o FastAPI (Ctrl+C). Inicie o Docker Desktop e confirme que está ativo: `docker version`.
2. Mantenha Ollama no host. No `.env` usado pelo Agent Server Docker, configure `OLLAMA_BASE_URL=http://host.docker.internal:11434` para que o contêiner consulte o host. Se necessário, ajuste a escuta do Ollama e as regras de firewall para permitir apenas a rede Docker confiável — não exponha Ollama na internet. Mantenha os segredos e a URI do Supabase válidos.
3. No terminal do Agent Server, com ambiente ativo, execute:

```powershell
langgraph up --port 8123
```

O comando prepara o ambiente de execução com API, PostgreSQL e Redis. Pode exigir uma chave LangSmith válida ou licença conforme o modo de uso; siga os avisos da CLI.

4. No terminal do FastAPI no host, defina as variáveis daquele processo antes de subir a API. O código carrega dotenv sem sobrescrever variáveis já definidas no ambiente:

```powershell
$env:AGENT_SERVER_URL = "http://127.0.0.1:8123"
$env:OLLAMA_BASE_URL = "http://localhost:11434"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

5. Utilize o mesmo fluxo Postman com um contrato já indexado. Faça uma análise nova, confira Studio e tracing e exercite a retomada após a revisão.

Os estados do Agent Server Docker não são os mesmos do servidor dev. Não espere que threads antigas fiquem automaticamente disponíveis. Ao voltar para dev, restaure o `.env` local e os valores de ambiente (ou abra terminais novos), pare o Docker Server e execute `langgraph dev` novamente. O FastAPI continua no host; apenas a fatia do Agent Server é validada neste roteiro.

Documentação de referência: [LangGraph CLI](https://docs.langchain.com/langsmith/cli) e [persistência local](https://docs.langchain.com/langsmith/telemetry-and-local-data).

### 9.2. Execução standalone com PostgresSaver (opcional)

Utilize esta alternativa para demonstrar persistência explícita no PostgreSQL sem Agent Server. Confirme `CHECKPOINT_DB_URL`, `SUPABASE_DB_URL`, chaves, tokens e Ollama configurados. É necessário ter um contrato já indexado.

No PowerShell, defina seu contract_id real e gere um UUID para uma nova thread:

```powershell
$contractId = "11111111-1111-4111-8111-111111111111"
$threadId = (New-Guid).Guid
$threadId

python -m scripts.standalone start $threadId --contract-id $contractId
python -m scripts.standalone status $threadId
```

Substitua o contract_id de exemplo. Após a interrupção, anote o UUID e encerre o processo; em outro terminal, com ambiente ativo e o mesmo UUID, consulte e retome:

```powershell
python -m scripts.standalone status $threadId
python -m scripts.standalone resume $threadId --decision-file docs/approve.json
```

Em um terminal novo, atribua novamente `$threadId` com o valor anotado. O script solicitará o token do revisor. A decisão JSON segue o mesmo schema do guia HITL. Use apenas uma execução por thread nesse modo. Threads do modo standalone não são as threads do Agent Server.

## 10. Solução de problemas

| Sintoma | O que conferir |
|---|---|
| `ModuleNotFoundError: No module named 'app'` | Executar na raiz com `python -m pocs...`, não pelo caminho direto do arquivo. |
| `ModuleNotFoundError: No module named 'agents'` ou `openai` | Instalar o requirements da POC e conferir `sys.executable` e `python -m pip show openai-agents openai`. |
| Erro de instalação em Python 3.14 | Verificar wheels/dependências e utilizar ambiente 3.12 separado se necessário. |
| `langgraph` não reconhecido | Ativar o venv e conferir `langgraph-cli[inmem]`. |
| OpenAI 401 ou 429 | Conferir chave, organização/projeto, faturamento ativo e limites. |
| Ollama indisponível ou embedding com dimensão incorreta | Conferir URL, serviço ativo, modelo BGE-M3 instalado e dimensão 1024. |
| Supabase timeout / erro de autenticação | Conferir host, porta, IP/rede, URI e senha codificada, SSL e migration. O Session pooler é uma alternativa para IPv4. |
| HTTP 400 / upload inválido | Arquivo deve ser PDF ou TXT válido e não vazio. |
| HTTP 413 | Limite de 25 MiB excedido. |
| HTTP 401 / API | Token do header X-API-Token incorreto. |
| HTTP 403 / revisão | Token adicional X-Review-Token incorreto. |
| HTTP 404 | Contrato não indexado, embedding incompatível ou identificador/thread/run inexistente. |
| HTTP 409 | Thread não está aguardando revisão, ou execução sobreposta rejeitada. |
| HTTP 422 | Body, UUID, arquivo, decisão, tipo de campo ou evidência inválidos; ou limite de EDIT atingido. |
| HTTP 500 / 502 / 503 | Falha inesperada, erro do Agent Server/streaming ou indisponibilidade do servidor. Conferir logs nos dois terminais. |
| A2A TimeoutError / OpenAI ReadTimeout | Investigar a última etapa no trace; conferir conectividade, latência e timeouts. Não aumentar indiscriminadamente as tentativas. |
| `review: RuntimeError` ou `revisão_inválida` | Conferir chave de assinatura em ambos os processos e o checkpoint vigente. Se a thread terminou com NEEDS_REVIEW, inicie nova análise. |
| `NEEDS_REVIEW` após APPROVE | Conferir `audit.pending`, `audit.violations`, `missing_fields` e `errors`. A aprovação do revisor não ignora as verificações finais. |
| Ausência de traces | Conferir LANGSMITH_TRACING, LANGSMITH_API_KEY, projeto/workspace e reiniciar os processos. |

## 11. Estrutura e limitações

| Caminho | Conteúdo |
|---|---|
| `app/graphs/` | Supervisor, grafo de extração, etapas ReAct e roteamento. |
| `app/agents/` | Serviço OpenAI, validador e auditor. |
| `app/tools/` | AgentTools de delegação. |
| `app/governance/` | Verificações de evidências, consenso e assinatura da decisão humana. |
| `app/interoperability/` | Adaptador interno A2A. |
| `app/services/` | Upload, OCR, chunking, embeddings, armazenamento PGVector e logs. |
| `app/models/`, `app/prompts/` | Schemas Pydantic e prompts em português. |
| `app/routes/` | API de negócio. |
| `migrations/` | SQL do Supabase. |
| `pocs/` | Comparações de arquiteturas, orquestradores e padrões. |
| `evaluation/` | Contratos, referências parciais, dataset e avaliadores. |
| `docs/` | Collection Postman, decisões e exemplos. |
| `scripts/` | Execução standalone persistente. |

O sistema é um protótipo acadêmico. As três decisões humanas foram exercitadas em testes locais; a avaliação do pipeline principal utilizou o TXT da Energisa Acre. Deployment Docker, streaming no Postman e concorrência não foram validados nos testes registrados. A aprovação não equivale à certificação financeira. Agentes que compartilham um modelo podem produzir erros correlacionados; citações e consenso não eliminam a necessidade de revisão humana.

Use exclusivamente um ambiente confiável de desenvolvimento. Os tokens da API são controles de operador único, e acessar diretamente o Agent Server/Studio não equivale à autenticação do FastAPI.

### Referências

- [Projeto anterior](https://github.com/pedrogd96/agent_debentures) e [contratos públicos da ANBIMA](https://data.anbima.com.br/busca/debentures).
- [OpenAI: chaves de API](https://help.openai.com/en/articles/4936850-where-do-i-find-my-openai-api-key) e [faturamento da API](https://help.openai.com/pt-br/articles/8264644-setting-up-and-managing-prepaid-api-billing).
- [Ollama CLI](https://docs.ollama.com/cli) e [BGE-M3](https://ollama.com/library/bge-m3).
- [Supabase: conexão PostgreSQL](https://supabase.com/docs/guides/database/connecting-to-postgres).
- [LangGraph: visão geral](https://docs.langchain.com/oss/python/langgraph/overview), [persistência](https://docs.langchain.com/oss/python/langgraph/persistence) e [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts).
- [LangSmith: Studio](https://docs.langchain.com/langsmith/quick-start-studio), [CLI](https://docs.langchain.com/langsmith/cli) e [tipos de avaliação](https://docs.langchain.com/langsmith/evaluation-types).
- [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/quickstart/) e [A2A 0.3](https://a2a-protocol.org/v0.3.0/specification/).
