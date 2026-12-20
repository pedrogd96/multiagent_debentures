# Avaliação manual

Há três arquivos únicos, correspondendo a dois contratos: Energisa Acre em PDF e TXT e Alcoeste em PDF (série única). O manifesto registra origem e SHA-256. As referências são parciais, não ground truth completo validado. Complete os campos consultando os PDFs e marque `review_status: VERIFIED` após revisão. Não atribua páginas inexistentes. Use contratos novos para avaliar generalização e reserve um conjunto não utilizado no ajuste de prompts.

Exporte a resposta de `GET /threads/{thread_id}/status` após terminar a revisão, como `evaluation/results/state.json`. Execute:

```powershell
python -m evaluation.run_evaluation evaluation/results/state.json evaluation/ground_truth/energisa_partial.json
```

A avaliação por resposta compara campos de referência explicitamente conhecidos, não trata ausência de rótulo como erro. A avaliação por passos verifica cobertura de citações e execução de tarefas; a fidelidade semântica e recuperação devem ser conferidas manualmente no trace. A trajetória verifica as transições registradas. A ausência de dados não é sucesso. Para publicar referências verificadas: `python -m evaluation.publish_dataset --name debenture-ai-gold-01`. Não há testes automatizados nem experimentos pré-executados.

No LangSmith, associe cada exemplo ao trace correspondente manualmente ou registre feedback na interface. Salve a avaliação, o trace ID, o modelo, o contexto, o tempo e os resultados antes/depois de uma correção real. Não use as referências do dataset nos prompts.
