"""Fixture-only runner. Does not grant or verify real B5 permissions."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def digest(obj):
    s = json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    return hashlib.sha256(s.encode('utf8')).hexdigest()


def infer(card, q, delta):
    domain = card['domain']
    if card['fixture_only'] is not True:
        raise ValueError('synthetic fixtures only')
    row = dict(id=q['id'],source=q['reference'],note=None,state=None)
    def stop(reason, status='unknown'):
        return dict(row,result=status,reason=reason)
    if q['scope'] != domain['scope']:
        return stop('scope','out_of_scope')
    if delta is None:
        return stop('no_context')
    if digest(q) != delta['parent_sha256']:
        return stop('wrong_parent')
    ev = delta['evidence']
    ref = ev['note']
    if ref['target'] != q['reference'] or ref['document'] != q['reference']['document'] or ref['sheet'] != q['reference']['sheet']:
        return stop('link_mismatch')
    if ref['revision'] != q['reference']['revision']:
        return stop('revision_mismatch')
    if ev['review'] != 'synthetic_verified' or ev['definition_sha256'] != domain['definition_sha256']:
        return stop('unverified')
    state = []
    for key in domain['axes']:
        x = ev['features'][key]
        if x['status'] != 'known':
            return stop('novel' if x['status']=='novel' else 'missing_attribute')
        a,b,word = x['span']
        if not (type(a) is int and type(b) is int and 0<=a<b<=len(ev['text']) and
                ev['text'][a:b]==word==x['value']):
            return stop('bad_quote')
        state.append(word)
    if state not in domain['states']:
        return stop('unreviewed_state')
    bit = card['table'][domain['states'].index(state)]
    return dict(row,result={'1':'allowed','0':'forbidden'}[bit],reason=None,state=state,note=ref)


def run():
    cards = json.loads((HERE/'cards.json').read_text(encoding='utf8'))
    cases = json.loads((HERE.parent/'inputs/paired.json').read_text(encoding='utf8'))
    rows = []
    for branch,card in cards.items():
        for case in cases:
            for view in ('Q0','Q1'):
                pred = infer(card,case['q0'],None if view=='Q0' else case['q1_delta'])
                rows.append(dict(branch=branch,view=view,**pred))
    return rows


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('python lab/simulate.py NEW_OUTPUT.json')
    with Path(sys.argv[1]).open('x',encoding='utf8') as f:
        json.dump(run(),f,ensure_ascii=False,indent=2)
