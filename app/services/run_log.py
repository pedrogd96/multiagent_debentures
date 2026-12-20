import logging
from uuid import UUID
from app.config import ROOT


def log_event(contract_id: str, event: str, **details):
    safe_id = str(UUID(contract_id))
    folder = ROOT / 'logs'
    folder.mkdir(exist_ok=True)
    logger = logging.getLogger('debenture.' + safe_id)
    logger.setLevel(logging.INFO)
    handler = logging.FileHandler(folder / f'analysis_{safe_id}.log', encoding='utf8')
    handler.setFormatter(logging.Formatter('%(asctime)s | %(levelname)s | %(message)s'))
    
    try:
        record = logger.makeRecord(logger.name, logging.INFO, __file__, 0, '%s | %s', (event, details), None)
        handler.handle(record)
    finally:
        handler.close()