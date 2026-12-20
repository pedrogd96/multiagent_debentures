-- Execute no SQL Editor do Supabase. A aplicação usa conexão PostgreSQL privada.
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
CREATE SCHEMA IF NOT EXISTS debenture_private;
REVOKE ALL ON SCHEMA debenture_private FROM PUBLIC, anon, authenticated;
CREATE TABLE IF NOT EXISTS debenture_private.contracts (
  contract_id uuid PRIMARY KEY,
  filename text NOT NULL,
  sha256 text NOT NULL,
  embedding_model text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS debenture_private.contract_chunks (
  chunk_id text PRIMARY KEY,
  contract_id uuid NOT NULL REFERENCES debenture_private.contracts(contract_id) ON DELETE CASCADE,
  page_number integer,
  chunk_index integer NOT NULL,
  content text NOT NULL,
  embedding extensions.vector(1024) NOT NULL,
  UNIQUE(contract_id, chunk_index)
);
CREATE INDEX IF NOT EXISTS contract_chunks_contract_idx ON debenture_private.contract_chunks(contract_id);
ALTER TABLE debenture_private.contracts ENABLE ROW LEVEL SECURITY;
ALTER TABLE debenture_private.contract_chunks ENABLE ROW LEVEL SECURITY;
-- Sem política pública: somente o backend confiável com a conexão privilegiada.
-- Busca exata com filtro por contrato, adequada ao tamanho acadêmico do corpus.
