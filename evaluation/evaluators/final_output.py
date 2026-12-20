from app.governance.evidence import comparable


def evaluate_final(result,reference):
    rows=[]
    for stage, fields in reference['fields'].items():
        actual=result.get('stages',{}).get(stage,{}).get('data',{})
        for field,expected in fields.items():
            value=actual.get(field)
            status='CORRECT' if field in actual and comparable(value)==comparable(expected) else 'MISSING' if value is None or value==[] else 'INCORRECT'
            rows.append({'stage':stage,'field':field,'expected':expected,'actual':value,'status':status})

    counts={status:sum(r['status']==status for r in rows) for status in ['CORRECT', 'MISSING', 'INCORRECT']}

    return {'total':len(rows), **counts, 'accuracy':counts['CORRECT']/len(rows) if rows else None, 'fields':rows,
            'reference_status':reference.get('review_status')}