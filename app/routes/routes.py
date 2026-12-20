from datetime import datetime, timezone
from uuid import UUID, uuid4
import hmac
import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile, Header, Depends
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from app.config import required, setting
from app.models.contracts import ReviewDecision
from app.services.file_service import save_uploaded_file, InvalidFileError, FileSizeError
from app.services.log_service import create_logger, finalize_logger
from app.services.ingestion_service import index_contract
from app.services.vector_store_service import contract_exists
from app.governance.review import sign, apply_edits

router = APIRouter()


def authorize(x_api_token: str = Header(default='')):
    if not hmac.compare_digest(x_api_token, required('APP_API_TOKEN')):
        raise HTTPException(401,'Token da aplicação inválido.')


def authorize_review(x_review_token: str = Header(default='')):
    if not hmac.compare_digest(x_review_token, required('REVIEW_API_TOKEN')):
        raise HTTPException(403,'Revisor não autorizado.')


def base_url():
    return setting('AGENT_SERVER_URL','http://127.0.0.1:2024').rstrip('/')


async def call_server(method,path,body=None):
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.request(method,base_url()+path,json=body)
    except httpx.RequestError:
        raise HTTPException(503,'Agent Server indisponível.') from None
    if response.is_error:
        raise HTTPException(response.status_code if response.status_code < 500 else 502,
                            'Agent Server rejeitou a operação. Consulte o Studio e os logs.')
    return response.json()


@router.get('/health')
def health():
    return {'status':'OK','component':'FastAPI'}


@router.post('/contracts/upload',status_code=201,dependencies=[Depends(authorize)])
async def upload(file: UploadFile = File(...)):
    contract_id = str(uuid4())
    logger = create_logger(contract_id)

    try:
        saved = await save_uploaded_file(file,contract_id,logger)
        count = await run_in_threadpool(index_contract,contract_id, saved['name_file'], saved['path'],saved['file_type'],logger)
        return {'contract_id':contract_id, 'status':'INDEXED', 'filename':saved['name_file'], 'chunks':count}
    except InvalidFileError as exc:
        raise HTTPException(400,str(exc)) from None
    except FileSizeError as exc:
        raise HTTPException(413,str(exc)) from None
    except Exception:
        logger.exception('Falha ao indexar contrato.')
        raise HTTPException(500,'Falha na indexação. Consulte o log do contrato.') from None
    finally:
        await file.close()
        finalize_logger(logger)


@router.post('/contracts/{contract_id}/runs',status_code=202,dependencies=[Depends(authorize)])
async def start(contract_id: UUID):
    if not await run_in_threadpool(contract_exists,str(contract_id)):
        raise HTTPException(404,'Contrato não indexado.')
    
    thread = await call_server('POST','/threads',{'metadata':{'contract_id':str(contract_id)}})
    thread_id = thread['thread_id']

    run = await call_server('POST',f'/threads/{thread_id}/runs',{
        'assistant_id':'debenture_ai','input':{'contract_id':str(contract_id)},
        'multitask_strategy':'reject','stream_mode':['updates'],'config':{'recursion_limit':60}})
    
    return {'thread_id':thread_id,'run_id':run['run_id'],'contract_id':str(contract_id)}


@router.get('/threads/{thread_id}/status',dependencies=[Depends(authorize)])
async def state(thread_id: UUID):
    return await call_server('GET',f'/threads/{thread_id}/state')


@router.get('/threads/{thread_id}/result',dependencies=[Depends(authorize)])
async def result(thread_id: UUID):
    snapshot = await state(thread_id)
    values = snapshot.get('values',{})
    return {'status':values.get('status','PENDING'),'result':values.get('result') or None}


@router.get('/threads/{thread_id}/runs/{run_id}/stream',dependencies=[Depends(authorize)])
async def stream(thread_id: UUID,run_id: UUID):
    # Repassa os eventos SSE do Agent Server sem inventar progresso.
    client = httpx.AsyncClient(timeout=httpx.Timeout(30,read=None))
    try:
        upstream = await client.send(client.build_request('GET',base_url()+f'/threads/{thread_id}/runs/{run_id}/stream'),stream=True)
        upstream.raise_for_status()
    except httpx.HTTPError:
        await client.aclose()
        raise HTTPException(502,'Não foi possível acompanhar a execução.') from None
    async def events():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()
    return StreamingResponse(events(),media_type='text/event-stream',headers={'Cache-Control':'no-cache'})


@router.post('/threads/{thread_id}/resume',status_code=202,dependencies=[Depends(authorize),Depends(authorize_review)])
async def resume(thread_id: UUID, decision: ReviewDecision):
    snapshot = await state(thread_id)
    values = snapshot.get('values',{})
    if values.get('status') != 'WAITING_REVIEW' or not snapshot.get('next') or 'human_review' not in snapshot.get('next',[]):
        raise HTTPException(409,'Thread não aguarda decisão humana.')
    
    if decision.decision == 'EDIT':
        if values.get('review_rounds',0) >= 1 or not decision.edits:
            raise HTTPException(422,'Uma edição não vazia é permitida por análise.')
        try:
            await run_in_threadpool(apply_edits,values['contract_id'],values['stages'],decision.edits)
        except (ValueError,KeyError) as exc:
            raise HTTPException(422,str(exc)) from None
    elif decision.edits:
        raise HTTPException(422,'Apenas EDIT aceita alterações.')
    
    payload = {'review_id':values['review_id'],'contract_id':values['contract_id'],
               'reviewer':setting('REVIEWER_NAME','analista-local'),'timestamp':datetime.now(timezone.utc).isoformat(),
               'decision':decision.model_dump(mode='json')}
    
    run = await call_server('POST',f'/threads/{thread_id}/runs',{'assistant_id':'debenture_ai',
          'command':{'resume':{'payload':payload,'signature':sign(payload)}},'multitask_strategy':'reject','stream_mode':['updates'],'config':{'recursion_limit':60}})

    return {'thread_id':str(thread_id),'run_id':run['run_id']}