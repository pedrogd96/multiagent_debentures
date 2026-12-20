"""Publica referências já verificadas no LangSmith; execute manualmente."""
import argparse
import json
from pathlib import Path
from app.config import required
from langsmith import Client


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--name',default='debenture-ai-manual-gold');args=parser.parse_args()
    client=Client(api_key=required('LANGSMITH_API_KEY'))
    examples=[]
    for case in json.loads(Path('evaluation/datasets/contracts.json').read_text(encoding='utf8')):
        ref=json.loads(Path(case['reference']).read_text(encoding='utf8'))
        if ref.get('review_status')!='VERIFIED':
            print(f"Ignorado: {case['case_id']} ainda não verificado.");continue
        examples.append({'inputs':{'case_id':case['case_id'],'file':case['file']},'outputs':{'fields':ref['fields']}})
    if not examples:
        raise SystemExit('Verifique manualmente as referências e marque VERIFIED antes de publicar.')
    dataset=client.create_dataset(args.name,description='Referências verificadas de escrituras de debêntures')
    client.create_examples(dataset_id=dataset.id,examples=examples)
    print(f'Dataset criado: {dataset.id}. Exemplos: {len(examples)}')

if __name__=='__main__':
    main()
