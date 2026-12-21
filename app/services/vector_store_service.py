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
def search(contract_id: str, query: str, top_k: int = 5,
           exclude_chunk_ids: list[str] | None = None, *, hybrid: bool = True) -> list[dict]:
    if not query.strip() or len(query) > 1500:
        raise ValueError('Consulta semântica inválida.')
    # As aspas e o operador OR são úteis na busca lexical, mas não no embedding.
    semantic_query = query.replace('"', '').replace(' OR ', ' ')
    vector = vector_literal(create_embedding_model().embed_query(semantic_query))
    with connection() as conn:
        # Combina posição vetorial e lexical; quando não há correspondência
        # textual, a classificação continua sendo puramente semântica.
        rows = conn.execute("""
            WITH candidates AS (
                SELECT c.chunk_id, c.page_number, c.content AS text,
                       c.embedding OPERATOR(extensions.<=>) %s::extensions.vector AS distance,
                       CASE WHEN %s THEN ts_rank(
                           to_tsvector('portuguese', c.content),
                           websearch_to_tsquery('portuguese', %s)
                       ) ELSE 0 END AS lexical_score
                FROM debenture_private.contract_chunks c
                JOIN debenture_private.contracts d USING(contract_id)
                WHERE c.contract_id=%s AND d.embedding_model=%s
                  AND NOT (c.chunk_id = ANY(%s::text[]))
            ), ranked AS (
                SELECT *, row_number() OVER (ORDER BY distance, chunk_id) AS vector_rank,
                          row_number() OVER (ORDER BY lexical_score DESC, distance, chunk_id) AS lexical_rank
                FROM candidates
            )
            SELECT chunk_id, page_number, text, 1 - distance AS similarity, lexical_score,
                   (1.0 / (60 + vector_rank)
                     + CASE WHEN lexical_score > 0 THEN 1.0 / (60 + lexical_rank)
                            ELSE 0 END)::double precision AS retrieval_score
            FROM ranked
            ORDER BY retrieval_score DESC, vector_rank
            LIMIT %s
            """, (vector, hybrid, query, UUID(contract_id), EMBEDDING_MODEL,
                  list(exclude_chunk_ids or []), min(max(top_k, 1), 8))).fetchall()
    return rows


def merge_chunks(previous_chunks: list[dict], new_chunks: list[dict]) -> list[dict]:
    """Preserva o contexto anterior e adiciona apenas chunks inéditos."""
    merged = {chunk['chunk_id']: chunk for chunk in previous_chunks}
    for chunk in new_chunks:
        merged.setdefault(chunk['chunk_id'], chunk)
    return list(merged.values())


def search_many(contract_id: str, queries: list[str], existing: list[dict] | None = None,
                top_k: int = 3) -> list[dict]:
    """Executa consultas específicas, excluindo resultados já recuperados."""
    chunks = list(existing or [])
    for query in queries:
        found = search(contract_id, query, top_k,
                       exclude_chunk_ids=[c['chunk_id'] for c in chunks])
        chunks = merge_chunks(chunks, found)
    return chunks


def fetch_chunks(contract_id: str, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    with connection() as conn:
        return conn.execute('SELECT chunk_id,page_number,content AS text FROM debenture_private.contract_chunks WHERE contract_id=%s AND chunk_id=ANY(%s)', (UUID(contract_id), ids)).fetchall()
