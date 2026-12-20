def evaluate_steps(state):
    stages=state.get('stages',{})
    total, supported=0, 0
    for result in stages.values():
        for field,value in result.get('data',{}).items():
            if value is not None and value!=[]:
                total+=1
                supported+=bool(result.get('evidence', {}).get(field))

    tasks=state.get('a2a',[])
    return {'filled_fields':total,'fields_with_citations':supported,'citation_coverage':supported/total if total else None,
            'searches':{k:v.get('searches') for k,v in stages.items()},'findings_count':len(state.get('findings',[])),
            'consensus_count':len(state.get('consensus',[])), 'a2a_tasks':len(tasks),
            'a2a_completed':sum(bool(t.get('statuses')) and t['statuses'][-1]['state']=='completed' for t in tasks),
            'manual_review_required':['Conferir se a citação sustenta cada valor; não basta presença.', 'Verificar recuperação das cláusulas corretas no trace.', 'Avaliar divergências detectadas e falsos positivos.']}