from pathlib import Path
from langsmith import traceable
from app.config import setting
from app.services.chunk_service import create_chunks
from app.services.embedding_service import generate_embeddings
from app.services.txt_extraction_service import extract_txt_text
from app.services.vector_store_service import save_embeddings


@traceable(name='index_contract', process_inputs=lambda inputs: {k:v for k,v in inputs.items() if k != 'logger'})
def index_contract(contract_id: str, filename: str, file_path: str, file_type: str, logger):
    if file_type == 'TXT':
        pages = extract_txt_text(file_path, logger)
    elif setting('OCR_ENGINE', 'tesseract') == 'rapidocr':
        from app.services.pdf_extraction_service_rapidocr import extract_pdf_text
        pages = extract_pdf_text(file_path, logger)
    else:
        import pytesseract
        from app.services.pdf_extraction_service_tesseract import extract_pdf_text
        if setting('TESSERACT_CMD'):
            pytesseract.pytesseract.tesseract_cmd = setting('TESSERACT_CMD')
        pages = extract_pdf_text(file_path, logger)

    chunks = create_chunks(pages, contract_id, logger)
    count = save_embeddings(contract_id, filename, Path(file_path), generate_embeddings(chunks, logger))
    logger.info('Contrato indexado: %s chunks.', count)

    return count