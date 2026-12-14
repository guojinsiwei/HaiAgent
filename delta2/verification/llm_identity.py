"""Install model identity and provider error logging in a staged Messages runtime."""
import hashlib
import json
import tarfile


RESPONSE_RECORD = "      record({event:'response',lease,status:response.status,kind,code:safeCode(streamError??value),complete:validation.complete,validation_reason:validation.reason});"
RESPONSE_WITH_ERROR = r"""      const providerError = streamError ?? value;
      const message = providerError?.error?.message;
      let errorDetails = {};
      if ((response.status >= 400 || streamError) && typeof message === 'string') {
        const headers = new Headers(requestInit.headers);
        let safeMessage = message;
        for (const secret of [headers.get('authorization')?.replace(/^Bearer\s+/i, ''), headers.get('x-api-key')]) {
          if (secret) safeMessage = safeMessage.replaceAll(secret, '[redacted]');
        }
        safeMessage = safeMessage.replace(/\bBearer\s+[A-Za-z0-9._~+\/=\-]+/gi, 'Bearer [redacted]')
          .replace(/\bsk-[A-Za-z0-9_-]{8,}/g, '[redacted]')
          .replace(/[\x00-\x1f\x7f]/g, ' ').trim();
        errorDetails = {error_message: safeMessage.slice(0, 1024)};
        if (safeMessage.length > 1024) errorDetails.error_message_truncated = true;
      }
      record({event:'response',lease,status:response.status,kind,code:safeCode(providerError),
        complete:validation.complete,validation_reason:validation.reason,...errorDetails});"""


def install(root, arms=('hld-new', 'delta2')):
    protocol_path = root / 'protocol.json'
    protocol = json.loads(protocol_path.read_bytes())
    guards = set()
    for arm in arms:
        path = root / 'budget-overlay' / arm / 'provider-guard.mjs'
        if path.is_file():
            source = path.read_text()
        else:
            with tarfile.open(root / (arm + '.tar.gz')) as archive:
                source = archive.extractfile('kz/provider-guard.mjs').read().decode()
        if "event:'llm_identity'" not in source:
            request = "record({event:'request',lease,attempt,"
            response = "      const streamError=events.find(e=>e?.type==='error');"
            if source.count(request) != 1 or source.count(response) != 1:
                raise ValueError('Unexpected provider guard in ' + arm)
            source = source.replace(request, request + "requested_model:JSON.parse(requestInit.body).model,")
            source = source.replace(response, """      const identity = events.find(e=>e.type==='message_start')?.message ?? value;
      const label = v => typeof v==='string' && v.trim() ? v.trim().slice(0,256) : null;
      record({event:'llm_identity',lease,status:response.status,
        returned_model:label(identity?.model),
        model_version:label(identity?.model_version) ?? label(identity?.modelVersion) ??
          label(response.headers.get('x-model-version')),
        system_fingerprint:label(identity?.system_fingerprint) ??
          label(response.headers.get('x-system-fingerprint'))});
""" + response)
        if 'model_version_status:' not in source:
            previous = """        model_version:label(identity?.model_version) ?? label(identity?.modelVersion) ??
          label(response.headers.get('x-model-version')),"""
            anchor = "      record({event:'llm_identity',lease,status:response.status,"
            if source.count(previous) != 1 or source.count(anchor) != 1:
                raise ValueError('Unexpected model identity event in ' + arm)
            source = source.replace(anchor, """      const modelVersion = label(identity?.model_version) ?? label(identity?.modelVersion) ??
        label(response.headers.get('x-model-version'));
      const modelSnapshot = label(identity?.model_snapshot) ?? label(identity?.modelSnapshot) ??
        label(response.headers.get('x-model-snapshot'));
""" + anchor)
            source = source.replace(previous, """        model_version:modelVersion, model_snapshot:modelSnapshot,
        model_version_status:(modelVersion || modelSnapshot) ? 'disclosed' : 'not_disclosed',""")
        if 'error_message: safeMessage' not in source:
            if source.count(RESPONSE_RECORD) != 1:
                raise ValueError('Unexpected response event in ' + arm)
            source = source.replace(RESPONSE_RECORD, RESPONSE_WITH_ERROR)
        encoded = source.encode('utf-8')
        if not path.is_file() or path.read_bytes() != encoded:
            path.write_bytes(encoded)
        guards.add(hashlib.sha256(encoded).hexdigest())
    if len(guards) != 1:
        raise ValueError('Paired arms have different provider guards')
    protocol['shared_provider_guard_sha256'] = guards.pop()
    protocol['llm_identity_tracking'] = dict(requested_model=protocol['model'], endpoint=protocol['endpoint'],
                                             journal='agent/live/provider-events.jsonl', join_key='lease')
    protocol_path.write_text(json.dumps(protocol, indent=2)+'\n')
