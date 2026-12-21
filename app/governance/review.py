import hashlib
import hmac
import json
from app.config import required
from app.models.contracts import ReviewDecision, DATA_SCHEMAS, missing_fields
from app.services.vector_store_service import fetch_chunks
from app.governance.evidence import normalize, has_value


def sign(payload):
    canonical = json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return hmac.new(required('REVIEW_SIGNING_KEY').encode(),canonical,hashlib.sha256).hexdigest()


def verify(envelope, review_id, contract_id):
    payload = envelope['payload']
    if not hmac.compare_digest(sign(payload),envelope['signature']):
        raise ValueError('Assinatura da revisão inválida.')
    if payload['review_id'] != review_id or payload['contract_id'] != contract_id:
        raise ValueError('Revisão não corresponde ao contrato e checkpoint.')
    return ReviewDecision.model_validate(payload['decision']), payload


def apply_edits(contract_id, stages, edits):
    updated = {stage:{**result,'data':dict(result['data']),'evidence':dict(result['evidence'])} for stage,result in stages.items()}
    for edit in edits:
        result = updated[edit.stage]
        if edit.field not in DATA_SCHEMAS[edit.stage].model_fields:
            raise ValueError('Campo não permitido.')
        data = DATA_SCHEMAS[edit.stage].model_validate({**result['data'],edit.field:edit.value}).model_dump(mode='json')
        chunks = {c['chunk_id']:c for c in fetch_chunks(contract_id,[e.chunk_id for e in edit.evidence])}
        evidence = []
        for e in edit.evidence:
            chunk = chunks.get(e.chunk_id)
            if e.field != edit.field or not chunk or len(normalize(e.quote)) < 12 or normalize(e.quote) not in normalize(chunk['text']):
                raise ValueError('Citação da edição não encontrada no contrato.')
            evidence.append({**e.model_dump(),'page_number':chunk.get('page_number')})
        if has_value(data[edit.field]) and not evidence:
            raise ValueError('A edição de campo preenchido exige evidência.')
        result['data'] = data
        result['evidence'].pop(edit.field,None)
        if evidence and has_value(data[edit.field]):
            result['evidence'][edit.field] = evidence
        result['unsupported_fields'] = [f for f in result.get('unsupported_fields',[]) if f != edit.field]
        result['field_conflicts'] = [c for c in result.get('field_conflicts',[]) if c['field'] != edit.field]
        result['missing_fields'] = missing_fields(edit.stage,data)
    return updated
