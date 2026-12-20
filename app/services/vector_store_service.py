import hashlib
from uuid import UUID
import psycopg
from psycopg.rows import dict_row
from langsmith import traceable
from app.config import required
from app.services.embedding_service import create_embedding_model, EMBEDDING_MODEL


def connection():
    return psycopg.connect(required('SUPABASE_DB_URL'), connect_timeout=15, row_factory=dict_row)


def vector_literal(vector):
    if len(vector) != 1024:
        raise ValueError('O banco requer embeddings de 1024 dimensões.')
    return '[' + ','.join(str(float(value)) for value in vector) + ']'


def save_embeddings(contract_id, filename, path, chunks):
    with connection() as conn:
        conn.execute('INSERT INTO debenture_private.contracts(contract_id,filename,sha256,embedding_model) VALUES (%s,%s,%s,%s)',
                     (UUID(contract_id), filename, hashlib.sha256(path.read_bytes()).hexdigest(), EMBEDDING_MODEL))

        with conn.cursor() as cursor:
            cursor.executemany('''INSERT INTO debenture_private.contract_chunks
                (chunk_id,contract_id,page_number,chunk_index,content,embedding)
                VALUES (%s,%s,%s,%s,%s,%s::extensions.vector)''',
                [(c['chunk_id'], UUID(contract_id), c['page_number'], c['chunk_index'], c['text'], vector_literal(c['embedding'])) for c in chunks])

    return len(chunks)


def contract_exists(contract_id):
    with connection() as conn:
        return conn.execute('SELECT 1 FROM debenture_private.contracts WHERE contract_id=%s AND embedding_model=%s', (UUID(contract_id), EMBEDDING_MODEL)).fetchone() is not None


@traceable(name='search_contract_clauses', run_type='retriever')
def search(contract_id: str, query: str, top_k: int = 5, exclude_chunk_ids: list[str] | None = None) -> list[dict]:
    if not query.strip() or len(query) > 1500:
        raise ValueError('Consulta semântica inválida.')

    vector = vector_literal(create_embedding_model().embed_query(query))
    with connection() as conn:
        rows = conn.execute('''SELECT c.chunk_id,c.page_number,c.content AS text,
            1 - (c.embedding OPERATOR(extensions.<=>) %s::extensions.vector) AS similarity
            FROM debenture_private.contract_chunks c JOIN debenture_private.contracts d USING(contract_id)
            WHERE c.contract_id=%s AND d.embedding_model=%s AND NOT (c.chunk_id = ANY(%s::text[]))
            ORDER BY c.embedding OPERATOR(extensions.<=>) %s::extensions.vector LIMIT %s''',
            (vector, UUID(contract_id), EMBEDDING_MODEL, list(exclude_chunk_ids or []), vector, min(max(top_k,1),8))).fetchall()

    return rows


def fetch_chunks(contract_id: str, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    with connection() as conn:
        return conn.execute('SELECT chunk_id,page_number,content AS text FROM debenture_private.contract_chunks WHERE contract_id=%s AND chunk_id=ANY(%s)', (UUID(contract_id), ids)).fetchall()

def merge_chunks(previous_chunks: list[dict], new_chunks: list[dict]) -> list[dict]:
    chunks = {chunk["chunk_id"]: chunk for chunk in previous_chunks}

    for chunk in new_chunks:
        chunks[chunk["chunk_id"]] = chunk

    return list(chunks.values())

def search_many(contract_id: str, queries: list[str], existing: list[dict] | None = None, top_k: int = 3) -> list[dict]:
    chunks = list(existing or [])

    for query in queries:
        found = search(
            contract_id,
            query,
            top_k,
            exclude_chunk_ids=[
                chunk["chunk_id"]
                for chunk in chunks
            ]
        )

        chunks = merge_chunks(chunks, found)

    return chunks