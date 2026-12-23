"""Attach the G2 receipt verifier to private worker copies, never the frozen agents."""
from pathlib import Path
import transport10


def adapt(tmp):
    from stream81 import replace_once
    stream = tmp/'infra/pair-stream.mjs'
    guard = tmp/'infra/pair-responses.mjs'
    with stream.open('a') as f:
        f.write('\n'+Path(__file__).with_name('alias_g2.mjs').read_text())
    replace_once(stream, 'const alias=relayBinding(window);', 'const alias=g2Binding(window);')
    replace_once(stream, """if(!reject&&toolIssue)reject='invalid_gpt_tool_arguments';
        const binding=!reject&&conflictingIds ? alias.confirm(final,conflictingIds) : undefined;""",
                 """const binding=!reject&&conflictingIds ? alias.confirm(final,conflictingIds,toolIssue) : undefined;
        if(!reject&&toolIssue&&!binding?.fixIndex)reject='invalid_gpt_tool_arguments';""")
    replace_once(stream, "body:reject?null:frames.join(''),usage,final,identity:observed,conflictingIds,toolIssue,reject,",
                 """body:reject?null:(binding?canonicalEvents(final):frames.join('')),usage,final,
          identity:observed,conflictingIds,toolIssue,reject,
          bindingFailure:conflictingIds&&!binding?alias.rejection:undefined,""")
    replace_once(guard, 'relay_binding:result?.binding,',
                 'relay_binding:result?.binding,binding_failure:result?.bindingFailure,')


def install():
    import stream81
    transport10.install()
    previous = stream81.adapt
    def combined(tmp):
        previous(tmp)
        adapt(tmp)
    stream81.adapt = combined
