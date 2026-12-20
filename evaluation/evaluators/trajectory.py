def evaluate_trajectory(state):
    events=state.get('trajectory',[])
    names=[e['node'] for e in events]

    def precedes(a,b):
        return a in names and b in names and names.index(a)<names.index(b)

    checks={'extraction_before_validation':precedes('extração','validação'),
            'validation_before_audit':precedes('validação','auditoria'),
            'audit_before_checkpoint':precedes('auditoria','checkpoint_humano'),
            'review_before_approval':state.get('status')!='APPROVED' or precedes('decisão_humana','finalização'),
            'no_failed_approval':state.get('status')!='APPROVED' or not state.get('errors'),
            'bounded_reprocessing':state.get('rounds',0)<=1}

    return {'checks':checks,'passed':sum(checks.values()),'total':len(checks),'events':events}