"""Demonstra persistência explícita com PostgresSaver, sem Agent Server."""
import argparse
import json
from uuid import UUID
from datetime import datetime, timezone
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from app.config import required, setting
from app.graphs.supervisor_graph import builder
from app.models.contracts import ReviewDecision
from app.governance.review import sign


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['start','status','resume'])
    parser.add_argument('thread_id', type=UUID)
    parser.add_argument('--contract-id', type=UUID)
    parser.add_argument('--decision-file')
    args = parser.parse_args()
    config = {'configurable':{'thread_id':str(args.thread_id)}, 'recursion_limit':60}

    with PostgresSaver.from_conn_string(required('CHECKPOINT_DB_URL')) as saver:
        saver.setup()
        graph = builder.compile(checkpointer=saver)
        snapshot = graph.get_state(config)

        if args.action == 'start':
            if snapshot.values or not args.contract_id:
                parser.error('Use uma thread nova e informe --contract-id.')
            data = graph.invoke({'contract_id':str(args.contract_id)}, config)
        elif args.action == 'resume':
            if not snapshot.next or 'human_review' not in snapshot.next or not args.decision_file:
                parser.error('A thread precisa aguardar revisão e --decision-file deve ser informado.')

            import getpass,hmac
            if not hmac.compare_digest(getpass.getpass('Token do revisor: '),required('REVIEW_API_TOKEN')):
                parser.error('Revisor não autorizado.')
            with open(args.decision_file,encoding='utf8') as file:
                decision = ReviewDecision.model_validate(json.load(file))

            payload = {'review_id':snapshot.values['review_id'], 'contract_id':snapshot.values['contract_id'],
                       'reviewer':setting('REVIEWER_NAME', 'analista-local'), 'timestamp':datetime.now(timezone.utc).isoformat(),
                       'decision':decision.model_dump(mode='json')}
            data = graph.invoke(Command(resume={'payload':payload, 'signature':sign(payload)}),config)
        else:
            data = {'values':snapshot.values, 'next':snapshot.next}
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))

if __name__ == '__main__':
    main()