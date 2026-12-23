"""Normalize native events buffered until the end of a single planner commit."""
import itertools,types
import diagnostics10 as original

def ordered(events):
    for number,events_in_commit in itertools.groupby(events,lambda e:e.get('commitSeq')):
        if number is None:
            yield from events_in_commit
            continue
        block=list(events_in_commit)
        for i,event in enumerate(block):
            if event['event'] not in ('evo_committed','fork9_selected'):continue
            # Emit the semantic choice after its buffered native selection. Never
            # move a tool observation across a choice, or move between commits.
            same=next((j for j in range(i+1,len(block))
                if block[j]['event'] in ('semantic_route_switched','semantic_route_selected')
                and block[j].get('revision')==event.get('revision') and block[j].get('to')==event['to']),None)
            if same is not None:
                if any(e['event']=='outcome' for e in block[i:same]):raise ValueError('ambiguous commit')
                block.insert(same,block.pop(i))
            break
        yield from block

def events(audit):
    yield from ordered(original._events(audit))

# Run the frozen counter on a different read-only event iterator.
summarize=types.FunctionType(original.summarize.__code__,dict(vars(original),_events=events))
