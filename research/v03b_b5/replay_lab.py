"""Offline B5 example. The caller owns current B4 evidence, never the packet."""
from pathlib import Path
from itertools import product
import copy
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent


def digest(obj):
    data = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def check(s):
    """Verify the limited synthetic format. Real integrations rerun the B4 validator."""
    ctx = s['context']
    d, defs = ctx['domain'], ctx['definitions']
    if ctx['mode'] != 'synthetic' or d['definition_sha256'] != digest(defs) or defs['version'] != d['definition_version']:
        raise ValueError('definition')
    axes, states = d['axes'], d['states']
    if not (1 <= len(axes) <= 3 and 1 <= len(states) <= 8 and len(set(map(tuple, states))) == len(states)):
        raise ValueError('domain')
    vocab = {v['temporary_id']:v['vocabulary'] for v in defs['definitions']}
    if len(set(axes)) != len(axes) or any(len(row) != len(axes) or any(v not in vocab[k] for k,v in zip(axes,row)) for row in states):
        raise ValueError('axes')
    obs = {o['id']:o for o in s['observations']}
    labels = s['confirmations']
    if len(obs) != len(s['observations']) or len({c['id'] for c in labels}) != len(labels):
        raise ValueError('duplicate')
    by_state = {}
    by_obs = {}
    for c in labels:
        o = obs[c['obs']]
        if not (digest(o) == c['observation_sha256'] and digest(d) == o['domain_sha256'] == c['domain_sha256']):
            raise ValueError('link')
        if not all(c[k] for k in ('evidence','quote','reviewer')):
            raise ValueError('record')
        row = []
        for k in axes:
            f = o['features'][k]
            a,b,t = f['span']
            if not (f['status']=='known' and type(a) is int and type(b) is int and 0<=a<b<=len(o['text']) and o['text'][a:b] == t == f['value']):
                raise ValueError('quote')
            row.append(t)
        i = states.index(row)
        bit = {'allowed':'1','forbidden':'0'}[c['eligibility']]
        by_obs.setdefault(o['id'],set()).add(bit)
        by_state.setdefault(i,set()).add(bit)
    tables = [''.join(t) for t in product('01',repeat=len(states))
              if all(v=={t[i]} for i,v in by_state.items())]
    action = ('evidence_conflict' if any(len(x)>1 for x in by_obs.values()) else
              'missing_dimension_or_conflict' if not tables else
              'candidate_only' if len(tables)==1 else 'inspect_disagreement')
    if action != s['action'] or sorted(s['tables']) != tables:
        raise ValueError('B4 replay mismatch')


def packet(source):
    check(source)
    ctx = source['context']
    one = source['action']=='candidate_only'
    table = source['tables'][0] if one else None
    rows = [] if not one else [
        dict(state=state,eligible=(bit=='1')) for state,bit in zip(ctx['domain']['states'],table)]
    body = dict(schema='B5-lab-1',purpose='shadow_eligibility_only',mode=ctx['mode'],
                context_sha256=digest(ctx),snapshot_sha256=digest(source),
                candidate_id=digest([ctx,table]) if one else None,
                action=source['action'],remaining=len(source['tables']),mapping=rows,
                permissions=dict(publish=False,select=False,decide=False))
    return dict(body=body,sha256=digest(body))


def verify(p, source, current, runtime_context, operation='shadow', flags=()):
    # The archived source allows a historical audit. "current" is supplied separately.
    if operation != 'shadow':
        return 'forbidden_operation'
    try:
        if digest(packet(source)) != digest(p):
            return 'invalid_packet'
        if current is None:
            return 'current_unavailable'
        check(current)
        if digest(runtime_context) != digest(source['context']) or digest(current['context']) != digest(runtime_context):
            return 'context_mismatch'
        if current['action'] in ('missing_dimension_or_conflict','evidence_conflict'):
            return 'withdrawn' if source['action']=='candidate_only' else 'blocked'
        if digest(current) != p['body']['snapshot_sha256']:
            return 'stale'
        if source['action'] != 'candidate_only':
            return 'investigate'
        if set(flags) - {'selection_policy_missing'}:
            return 'blocked'
        return 'shadow_only'
    except (TypeError,ValueError,KeyError,IndexError):
        return 'invalid_packet'


def run(case):
    src = read(ROOT / 'inputs' / case['archive'])
    p = packet(src)
    current = read(ROOT/'inputs'/case['current']) if case['current'] else None
    runtime = copy.deepcopy(src['context'])
    for change in case.get('mutations',[]):
        root = {'runtime':runtime,'packet':p,'archive':src,'current':current}[change['target']]
        for key in change['path'][:-1]:
            root = root[key]
        root[change['path'][-1]]=change['value']
    if case.get('rehash'):
        p['sha256']=digest(p['body'])
    result=verify(p,src,current,runtime,case.get('operation','shadow'),case.get('flags',[]))
    return dict(case=case['case'],result=result,can_shadow_eligibility=(result=='shadow_only'),
                can_publish=False,can_decide=False,can_select=False)


def main(folder):
    folder.mkdir(exist_ok=False)
    packages = []
    lines=['# B5 合成試験の再生記録','','各時点の履歴。現在の利用可否は最新の証拠で再検証する。','',
           '| 時点 | 候補数 | B4状態 | 確認ID |','|---|---:|---|---|']
    for i in range(4):
        s=read(ROOT/'inputs'/f's{i}.json')
        p=packet(s)
        packages.append(p)
        lines.append(f"| S{i} | {len(s['tables'])} | {s['action']} | {', '.join(c['id'] for c in s['confirmations'])} |")
    lines.extend(['','## S2の候補とS3での撤回','', '旧候補ID `'+packages[2]['body']['candidate_id']+'`','',
                  '| 断面位置 | 統計量 | 規定上の使用資格 |','|---|---|---|'])
    for row in packages[2]['body']['mapping']:
        lines.append('| '+' | '.join(row['state'])+' | '+('可' if row['eligible'] else '不可')+' |')
    lines.extend(['','S3の反例 '+s['confirmations'][-1]['id']+' で同条件の別観測に逆の可否が確認されたため、旧候補の新規評価を停止。','',
                  '合成条件に限定。選択・合否判定・公開の権限なし。'])
    (folder/'history.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    for name,obj in [('archive',packages),('predictions',[run(c) for c in read(ROOT/'inputs/cases.json')])]:
        (folder/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('python replay_lab.py NEW_OUTPUT_DIRECTORY')
    main(Path(sys.argv[1]))
