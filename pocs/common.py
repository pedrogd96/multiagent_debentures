import json
import time
from pathlib import Path
from app.agents.llm_service import structured
from app.models.contracts import InterestCorrectionResponse
from app.governance.evidence import comparable

ROOT = Path(__file__).resolve().parent
EXPECTED = {'possui_correcao_monetaria':False,'indexador':'Taxas DI','percentual_indexador':100.0,
            'spread_anual_percentual':0.95,'base_dias_uteis':252,'capitalizacao':'Composta','periodicidade_juros':'Semestral'}
PROMPT = ('Extraia somente juros e correção monetária da Primeira Série. Não calcule valores. '
          'Use null para desconhecidos; cite literalmente cada campo em evidence. Não confunda DI com correção monetária.')


def clauses():
    raw = json.loads((ROOT/'fixtures/energisa_clauses.json').read_text(encoding='utf8'))
    return [{'chunk_id':item['clausula'], 'page_number':item['pagina'], 'text':item['texto'].strip()} for item in raw]


def lookup(query):
    # Corpus fixo e busca lexical para isolar arquitetura, sem OCR, banco ou embeddings.
    import re
    terms = set(re.findall(r'\w+',query.casefold()))
    return sorted(clauses(), key=lambda c:len(terms & set(re.findall(r'\w+',c['text'].casefold()))), reverse=True)[:4]


def extract(chunks, feedback=''):
    from app.governance.evidence import supported
    response, usage = structured(InterestCorrectionResponse,PROMPT, {'chunks':chunks,'feedback':feedback})
    return supported('interest_correction',response,chunks),usage


def score(data):
    return {'correct':sum(comparable(data.get(k))==comparable(v) for k,v in EXPECTED.items()),
            'missing':sum(data.get(k) is None for k in EXPECTED),'total':len(EXPECTED)}


def report(name,result,start,usage=None,**extra):
    payload={'experiment':name,'execution_time_seconds':round(time.monotonic()-start,3),'result':result, 'usage':usage,**extra}
    
    if isinstance(result,dict) and 'data' in result:
        payload['evaluation']=score(result['data'])

    folder=ROOT/'results'; folder.mkdir(exist_ok=True)
    path=folder/f'{name}.json';
    path.write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=str),encoding='utf8')
    print(json.dumps(payload,ensure_ascii=False,indent=2,default=str))


def total_usage(records):
    keys=('input_tokens','output_tokens','total_tokens')
    return {key:sum(record.get(key,0) for record in records) if all(key in record for record in records) else None for key in keys}
