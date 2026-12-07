"""Lossless, request-local interning of repeated prompt text and structures.

Only model-visible copies are encoded. Stored trajectories, IDs, numerical
evidence, field names, and string contents remain unchanged and reconstructable.
This reports text bytes, never an estimate of provider-billed tokens.
"""
from collections import Counter
from copy import deepcopy
import json


REFERENCE_RULE = (
    '\nContext encoding: in each user JSON object tagged '
    '"_context_encoding":"text_refs_v1", an object containing only '
    '"$text_ref":"tN" means the exact original string in that SAME object\'s '
    '"_text_refs" table. Resolve it before reasoning. These are lossless text '
    'references, not missing evidence or new observations. Do not emit references '
    'in your response; use the original reply schema and exact source IDs.'
)

VALUE_REFERENCE_RULE = (
    '\nAlso, in each user JSON object tagged "_context_encoding":"context_refs_v2", '
    'an object containing only "$value_ref":"vN" means the exact dict or list '
    'in that SAME object\'s "_value_refs" table. A "$text_ref":"tN" object there '
    'means the exact string in its "_text_refs" table. Expand these lossless '
    'references before reasoning; all source IDs, hashes and completed step IDs '
    'remain literal. Definitions add no observations. Return the original reply '
    'schema and exact source IDs, never reference markers.'
)

_METADATA = ('_context_encoding', '_text_refs', '_value_refs')
_MARKERS = ({'$text_ref'}, {'$value_ref'})


def _json(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)


def _bytes(value):
    return len(_json(value).encode('utf-8'))


def _identity_field(key):
    # IDs and hashes are citation handles, not natural-language context.
    return isinstance(key,str) and (key in ('id','ids','sha256')
            or key.endswith(('_id','_ids','_sha256')))


def _source_field(key, value):
    # A route's steps[str] are semantic instructions, not source step IDs.
    return (_identity_field(key)
            or key in ('step','source_steps','accepted_source_steps','sources')
            or (key == 'steps' and isinstance(value,list)
                and all(type(item) is int for item in value)))


def _collision(payload):
    if any(key in payload for key in _METADATA):return True
    def contains(value):
        if isinstance(value,dict):
            return set(value) in _MARKERS or any(contains(item) for item in value.values())
        if isinstance(value,list):return any(contains(item) for item in value)
        return False
    return contains(payload)


def _pack_text_context(payload):
    """Retain v1's field-wise text candidate, including source descriptions.

    Only ID/hash string values are protected here. The structural candidate has
    a stronger whole-subtree guard so source containers and step IDs stay visible.
    """
    counts=Counter()
    def count(value,key=None):
        if isinstance(value,str):
            if not _identity_field(key) and _bytes(value)>=80:counts[value]+=1
        elif isinstance(value,list):
            for item in value:count(item,key)
        elif isinstance(value,dict):
            for field,item in value.items():count(item,field)
    count(payload)
    table={};references={}
    for value,occurrences in counts.items():
        if occurrences<2:continue
        identity='t'+str(len(table)+1);reference={'$text_ref':identity}
        saving=occurrences*(_bytes(value)-_bytes(reference))-_bytes({identity:value})
        if saving>=32:
            references[value]=reference;table[identity]=value
    if not table:return deepcopy(payload)
    def encode(value,key=None):
        if isinstance(value,str):return deepcopy(value if _identity_field(key) else references.get(value,value))
        if isinstance(value,list):return [encode(item,key) for item in value]
        if isinstance(value,dict):return {field:encode(item,field) for field,item in value.items()}
        return deepcopy(value)
    packed=encode(payload)
    packed['_context_encoding']='text_refs_v1';packed['_text_refs']=table
    if _bytes(payload)-_bytes(packed)<max(128,_bytes(payload)*0.05):return deepcopy(payload)
    return packed


def _pack_value_context(baseline):
    """Add single-level definitions without hiding any source-bearing subtree.

    Ordered JSON signatures distinguish bool/int/float and dictionary key order.
    Only identity-safe subtrees are serialized; large evidence-bearing parents
    are visited once and remain explicit. Definitions can contain v1 text refs,
    but the encoder never emits references to other structure definitions.
    """
    body={key:value for key,value in baseline.items() if key not in _METADATA}
    counts=Counter();samples={};signatures={}
    def count(value,key=None,root=False):
        if _source_field(key,value):return True
        if not isinstance(value,(dict,list)):return False
        protected=False
        if isinstance(value,dict):
            for field,item in value.items():
                protected=count(item,field) or protected
            # Non-string mapping keys are outside JSON's reversible key model.
            protected=any(not isinstance(field,str) for field in value) or protected
        else:
            for item in value:protected=count(item,key) or protected
        if not protected and not root and not (isinstance(value,dict) and set(value) in _MARKERS):
            signature=_json(value)
            if len(signature.encode('utf-8'))>=80:
                counts[signature]+=1;samples[signature]=value
                signatures[id(value)]=signature
        return protected
    count(body,root=True)
    references={};table={}
    for signature,occurrences in counts.items():
        if occurrences<2:continue
        value=samples[signature];identity='v'+str(len(table)+1)
        reference={'$value_ref':identity}
        saving=occurrences*(_bytes(value)-_bytes(reference))-_bytes({identity:value})
        if saving>=32:
            references[signature]=identity;table[identity]=value
    if not table:return deepcopy(baseline)
    used=Counter()
    def encode(value,key=None,root=False):
        if _source_field(key,value):return deepcopy(value)
        identity=None if root else references.get(signatures.get(id(value)))
        if identity is not None:
            used[identity]+=1
            return {'$value_ref':identity}
        if isinstance(value,list):return [encode(item,key) for item in value]
        if isinstance(value,dict):return {field:encode(item,field) for field,item in value.items()}
        return deepcopy(value)
    encode(body,root=True)
    # Outer replacements can shadow inner candidates. Drop unused or unprofitable
    # definitions; removing them cannot reduce the uses of remaining definitions.
    table={identity:value for identity,value in table.items()
           if used[identity]>=2 and used[identity]*(_bytes(value)-_bytes({'$value_ref':identity}))
              -_bytes({identity:value})>=32}
    references={signature:identity for signature,identity in references.items() if identity in table}
    if not table:return deepcopy(baseline)
    packed=encode(body,root=True)
    packed['_context_encoding']='context_refs_v2'
    if '_text_refs' in baseline:packed['_text_refs']=deepcopy(baseline['_text_refs'])
    packed['_value_refs']=deepcopy(table)
    if _bytes(baseline)-_bytes(packed)<max(128,_bytes(baseline)*0.05):return deepcopy(baseline)
    return packed


def pack_context(payload):
    """Choose a reversible v1/v2 copy, preserving literal source handles.

    Literal reference markers or reserved metadata disable encoding. Structures
    must save at least 128 bytes and 5% over the text-only candidate; the wire
    selector additionally counts all request-level decoding instructions.
    """
    if not isinstance(payload,dict) or _collision(payload):return deepcopy(payload)
    return _pack_value_context(_pack_text_context(payload))


def expand_context(payload):
    """Reconstruct an encoded object exactly, for offline validation/auditing."""
    if not isinstance(payload,dict) or payload.get('_context_encoding') not in ('text_refs_v1','context_refs_v2'):
        return deepcopy(payload)
    structured=payload['_context_encoding']=='context_refs_v2'
    table=payload.get('_text_refs',{} if structured else None)
    if not isinstance(table,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in table.items()):
        raise ValueError('text reference table must map IDs to strings')
    values=payload.get('_value_refs') if structured else {}
    if not isinstance(values,dict) or any(not isinstance(k,str) or not isinstance(v,(dict,list)) for k,v in values.items()):
        raise ValueError('value reference table must map IDs to dicts or lists')
    resolved={};resolving=set()
    def resolve(ref):
        if not isinstance(ref,str) or ref not in values:raise ValueError('unknown value reference')
        if ref in resolving:raise ValueError('cyclic value reference')
        if ref not in resolved:
            resolving.add(ref)
            value=decode(values[ref])
            if not isinstance(value,(dict,list)):
                raise ValueError('value reference must resolve to a dict or list')
            resolved[ref]=value
            resolving.remove(ref)
        return deepcopy(resolved[ref])
    def decode(value):
        if isinstance(value,dict):
            if set(value)=={'$text_ref'}:
                ref=value['$text_ref']
                if not isinstance(ref,str) or ref not in table:raise ValueError('unknown text reference')
                return table[ref]
            if structured and set(value)=={'$value_ref'}:return resolve(value['$value_ref'])
            return {key:decode(item) for key,item in value.items()}
        if isinstance(value,list):return [decode(item) for item in value]
        return deepcopy(value)
    for identity in values:resolve(identity)
    metadata=_METADATA if structured else ('_context_encoding','_text_refs')
    return decode({k:v for k,v in payload.items() if k not in metadata})


def prepare_messages(messages):
    """Return encoded wire copies and explicit non-token size statistics.

    Tables are scoped to a single user JSON message. Compare plain, text-only,
    and structured candidates including their complete system-rule overhead.
    System rules and assistant replies are never interned. A literal known tag
    in any original user object disables encoding for the whole request, so an
    added decoding instruction cannot reinterpret unrelated original content.
    """
    original=deepcopy(messages)
    before=sum(len(m['content'].encode('utf-8')) for m in original if isinstance(m.get('content'),str))
    text_wire=deepcopy(messages);value_wire=deepcopy(messages)
    text_used=False;value_used=False;structured=False
    for index,message in enumerate(original):
        if message.get('role')!='user' or not isinstance(message.get('content'),str):continue
        try:payload=json.loads(message['content'])
        except (ValueError,TypeError):continue
        if isinstance(payload,dict) and payload.get('_context_encoding') in ('text_refs_v1','context_refs_v2'):
            return original,{'changed':False,'encoding':'plain_json',
                'before_text_bytes':before,'after_text_bytes':before,'saved_text_bytes':0}
        if not isinstance(payload,dict) or _collision(payload):continue
        text=_pack_text_context(payload);packed=_pack_value_context(text)
        if text!=payload:
            text_wire[index]['content']=_json(text);text_used=True
        if packed!=payload:
            value_wire[index]['content']=_json(packed);value_used=True
            structured=structured or packed.get('_context_encoding')=='context_refs_v2'
    wire=original;after=before;encoding='plain_json'
    for candidate,used,kind in ((text_wire,text_used,'text_refs_v1'),
                                (value_wire,value_used,'context_refs_v2' if structured else 'text_refs_v1')):
        if not used:continue
        system=next((m for m in candidate if m.get('role')=='system' and isinstance(m.get('content'),str)),None)
        if system is None:continue
        system['content']+=REFERENCE_RULE+(VALUE_REFERENCE_RULE if kind=='context_refs_v2' else '')
        size=sum(len(m['content'].encode('utf-8')) for m in candidate if isinstance(m.get('content'),str))
        if size<after:wire,after,encoding=candidate,size,kind
    return wire,{'changed':after<before,'encoding':encoding,
                 'before_text_bytes':before,'after_text_bytes':after,'saved_text_bytes':before-after}
