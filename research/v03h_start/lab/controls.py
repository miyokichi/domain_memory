"""Hand-built hypothetical controls. Never feed these formulas to an LLM."""
from .rules import BASE,consensus,read
from decimal import Decimal
def exprs():
    # Specific versus general explanations with identical B/T/D behaviour.
    b=['has','B'];t=['has','T'];d=['has','D'];zero=['size','eq',0]
    return {'L7/control':[['any',zero,b]],
            'M4/minus':[['any',zero,b,['all',t,d]]],
            'M4/full':[['any',zero,b,['all',t,d]],['any',zero,b,['size','ge',2]]],
            'N9/minus':[['all',['any',zero,b],['not',d]]],
            'N9/full':[['all',['any',zero,b],['not',d]],['any',zero,['all',b,['size','eq',1]],['all',b,t,['size','eq',2]]]]}
def number(rule,c,v):
    if v!='include' or c['bridge']!=rule['bridge'] or c['scope']!=rule['scope'] or c['revision']!=rule['revision']:return None
    if c['fact']!='complete' or c['current'] is not True or c['kind']!='measured' or c['unique'] is not True or not c['ref']:return None
    if c['unit'] not in ('nm','µm'):return None
    n=Decimal(c['value'])
    if not n.is_finite() or n<0:return None
    m=n*(1000 if c['unit']=='µm' else 1)-Decimal(rule['minimum_nm'])
    return ['OK' if m>=0 else 'NG','0' if m==0 else format(m.normalize(),'f')]
def fixture():
    cards=read(BASE/'final/cards.json')
    cases=read(BASE/'final/cases.json')
    out={}
    for arm,expressions in exprs().items():
        stages={}
        for stage in ('fit','verified','extended'):
            # Controls intentionally both fit old records. The added answers
            # eliminate the first expression in both pairs; none remains for singletons.
            pool=expressions[1:] if stage=='extended' and not arm.startswith('L7') else expressions
            r={batch:{i:consensus(pool,v) for i,v in cards[batch].items()} for batch in ('legacy','fresh')}
            r['decisions']={c['id']:number(cases['rule'],c,r['legacy'][c['card']]) for c in cases['cases']}
            stages[stage]=r
        out[arm]=dict(expressions=expressions,stages=stages)
    return out
