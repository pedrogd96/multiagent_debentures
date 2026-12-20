import argparse
import json
from pathlib import Path
from evaluation.evaluators.final_output import evaluate_final
from evaluation.evaluators.steps import evaluate_steps
from evaluation.evaluators.trajectory import evaluate_trajectory


def main():
    parser=argparse.ArgumentParser(description='Avalia manualmente um estado real exportado do Agent Server.')
    parser.add_argument('state_file');parser.add_argument('reference_file');parser.add_argument('--output',default='evaluation/results/evaluation.json')
    args=parser.parse_args()
    raw=json.loads(Path(args.state_file).read_text(encoding='utf8'))
    state=raw.get('values',raw)
    reference=json.loads(Path(args.reference_file).read_text(encoding='utf8'))
    result=state.get('result') or state
    scores={'response':evaluate_final(result,reference),'steps':evaluate_steps(state),'trajectory':evaluate_trajectory(state)}
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(scores,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(scores,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
