"""Bounded, metered candidate correction with explicit immutable attempt records."""
from dataclasses import asdict


def generate(actor, state, images, parse, validate, save, folder, key='workflow'):
    current = dict(state)
    for attempt in range(3):
        try:
            reply = actor.complete('evolution', current, images)
        except Exception as exc:
            save(folder/'proposal-error.json', dict(attempt=attempt, usage_known=False,
                 detail='Provider request failed: '+type(exc).__name__))
            raise
        save(folder/f'proposal-reply-{attempt:02d}.json', asdict(reply))
        save(folder/'proposal-reply.json', asdict(reply))
        known = all(type(v) is int and v >= 0 for v in (reply.input_tokens, reply.output_tokens))
        if not known:
            save(folder/'proposal-error.json', dict(attempt=attempt, usage_known=False,
                 detail='Unknown proposal usage; no automatic retry'))
            raise ValueError('Unknown proposal usage; no automatic retry')
        try:
            if reply.finish != 'stop':
                raise ValueError('Incomplete response; return a concise complete candidate')
            value = parse(reply.text)
            if (set(value) != {key, 'hypothesis'} or not isinstance(value['hypothesis'], str)
                    or not value['hypothesis'].strip()):
                raise ValueError(f'Return exactly {{{key}: complete spec, hypothesis: nonempty string}}')
            validate(value[key])
        except (ValueError, TypeError, KeyError) as exc:
            error = dict(attempt=attempt, usage_known=True, detail=f'{type(exc).__name__}: {exc}')
            save(folder/f'proposal-error-{attempt:02d}.json', error)
            save(folder/'proposal-error.json', error)
            current = {**state, 'invalid_candidate':reply.text,
                       'validation_feedback':error['detail'],
                       'correction_instruction':'Correct only this structural violation. Preserve the proposed mechanism and all fixed interfaces. Return the complete JSON candidate; no prose.'}
            continue
        save(folder/'proposal.json', value)
        return value
    raise ValueError(error['detail'])
