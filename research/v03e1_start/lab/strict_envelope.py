"""Only the message content is accepted here. Always run the original schema + evidence checks next."""
import json
import re
from decimal import Decimal

FENCE = re.compile(r'```(?:json)?[ \t]*\r?\n(?P<body>.*?)\r?\n```', re.DOTALL)

def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:
            raise ValueError('duplicate_key')
        d[k]=v
    return d

def reject_token(s):
    raise ValueError('non_json_number')

def unwrap(raw):
    if not isinstance(raw,str) or not raw.strip(' \t\r\n'):
        raise ValueError('empty_content')
    msg=raw.strip(' \t\r\n')
    match=FENCE.fullmatch(msg)
    text=match.group('body') if match else msg
    obj=json.loads(text,object_pairs_hook=unique,parse_constant=reject_token,parse_float=Decimal)
    if not isinstance(obj,dict):
        raise ValueError('root_not_object')
    return text,'single_fence' if match else 'plain'
