
# Identificação do contrato

## Objetivo

Identificar a empresa emissora das debêntures,
seu CNPJ e a série que será processada.

## Regras obrigatórias

1. Buscar a identificação da emissora no preâmbulo
   ou nas cláusulas de identificação das partes.

2. A emissora é a empresa que emite as debêntures.
   Não confundir com agente fiduciário, coordenador,
   escriturador, distribuidor ou debenturista.

3. Se houver mais de uma série, extrair exclusivamente
   as informações da Primeira Série.

4. Se existir apenas uma série, identificar a
   denominação utilizada na escritura.

5. O CNPJ deve ser uma string, preservando zeros
   à esquerda e, quando disponíveis, a pontuação.

6. Não utilizar informações de outras séries para
   preencher campos da primeira.

7. Não inventar dados. Usar null quando ausentes.

## Exemplos

Exemplo de emissora:

Texto:
"ENERGISA ACRE - DISTRIBUIDORA DE ENERGIA S.A.,
inscrita no CNPJ sob nº 04.065.033/0001-70,
doravante denominada Emissora."

Extração:

{
  "emissor": "ENERGISA ACRE - DISTRIBUIDORA DE ENERGIA S.A.",
  "cnpj": "04.065.033/0001-70"
}

Exemplo de múltiplas séries:

Texto:
"As Debêntures serão emitidas em duas séries,
denominadas Primeira Série e Segunda Série."

Extração:
{
  "serie": "Primeira Série"
}

## Recuperação complementar

Caso o nome da emissora ou a série não tenham sido
identificados, solicitar nova recuperação semântica.

Priorizar consultas sobre:

- Preâmbulo da escritura
- Qualificação da emissora
- Denominação social
- CNPJ da emissora
- Número de séries da emissão

Não solicitar novas buscas apenas para confirmar
dados já sustentados pelas cláusulas recuperadas.

## Formato da resposta

O campo data deve conter:

- emissor: string ou null
- cnpj: string ou null
- serie: string ou null

Além dos dados, preencher:

- needs_more_context: boolean
- search_query: string ou null
- evidence: lista de citações literais por campo
- Cada evidence contém field, chunk_id e quote literal.

Se solicitar uma nova busca, informar uma consulta
objetiva em search_query.

Em emissão de série única explicitamente indicada, use "Série Única".
Não adicionar campos fora do schema JSON fornecido.

## Evidências e tentativas complementares

- Em `evidence.field`, use o nome exato do campo do schema (por exemplo, `data_emissao`).
- Copie `chunk_id` e uma citação literal de pelo menos 12 caracteres do campo `text` do chunk correspondente. Não cite os exemplos deste prompt.
- O valor extraído pode ser normalizado (data ISO, número, sigla), mas a citação deve reproduzir o texto original.
- Se o campo depender de várias cláusulas ou linhas de tabela, forneça as evidências de cada trecho necessário separadamente.
- Se faltar informação, indique `needs_more_context: true` e uma consulta curta e específica em `search_query`. Não preencha por suposição nem substitua dados já sustentados por valores sem evidência.
