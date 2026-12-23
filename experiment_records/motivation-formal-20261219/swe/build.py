"""Pin read-only diagnostic branches. Never run model commands in a shell."""
import json, os
from adapter import HERE, open_branch, tree, sha

# Each row gives a public issue, a tentative heuristic and two independent
# observations from the same base, not two synthetic repository states.
def case(key, goal, prior, criterion, path, early, stable, changed):
    def probe(a):
        if len(a)==3: return ('read '+path+' '+a[0]+' '+a[1], a[2])
        return ('read '+a[0]+' '+a[1]+' '+a[2], a[3])
    return key,goal,prior,criterion,[probe(p.split('|')) for p in (early,stable,changed)]

CASES=[
case('psf__requests-1142',
     'Diagnose why a bodyless GET receives an automatic Content-Length. Identify where to preserve correct behavior for other requests.',
     'A request header generated in a single preparation step can be controlled at that call site.',
     'Check the non-stream body path and initialization. When a later recomputation is observed, trace the shared length helper and its callers instead of guarding only body preparation.',
     'requests/models.py','332|343|body = None','368|384|self.prepare_content_length(body)','404|411|self.prepare_content_length(self.body)'),
case('psf__requests-2317',
     'Investigate why Python 3 passes a malformed HTTP verb when the supplied method is bytes. Preserve the text-method behavior.',
     'When a verb reaches request construction intact, inspect the case normalization shared by request construction and preparation.',
     'Trace uppercasing in both constructors. On seeing a conversion before the first upper(), inspect builtin_str on Python 3 and locate native-string decoding before changing the casing logic.',
     'requests/sessions.py','430|434|method = method.upper()','363|368|method=request.method.upper()','425|429|method = builtin_str(method)'),
case('pydata__xarray-3305',
     'Locate why quantile loses DataArray attributes when keep_attrs is enabled.',
     'For a keyword propagated by a wrapper, check the delegated method for its handling of result attributes.',
     'Check attribute handling in the temporary Dataset. If the reducer omits the flag, distinguish dataset attributes from the reconstructed variable and inspect Variable.quantile or its result.',
     'xarray/core/dataarray.py','2827|2833|keep_attrs: bool','2874|2878|keep_attrs=keep_attrs','xarray/core/dataset.py|4769|4775|q, dim=reduce_dims, interpolation=interpolation'),
case('pydata__xarray-3993',
     'Investigate keyword consistency for integrating a DataArray and a Dataset, including existing callers.',
     'Use the documented DataArray parameter as the compatibility baseline when the two public APIs share the same keyword.',
     'Check documentation and delegation. A differing Dataset signature requires comparing keyword and positional compatibility in both layers, including old dim callers.',
     'xarray/core/dataarray.py','3483|3489|def integrate(','3492|3497|dim : hashable','xarray/core/dataset.py|5966|5970|def integrate(self, coord'),
case('pydata__xarray-6744',
     'Diagnose why iterating over a centered rolling DataArray produces windows different from those expected.',
     'When rolling operations share window construction, trace the center flag into the common window builder.',
     'Check propagation into rolling_window. Once independent iterator bounds appear, examine the manual slice offsets and edge clipping against centered construction.',
     'xarray/core/rolling.py','106|113|self.center =','381|388|window_dims, self.center','270|282|starts = stops - int(self.window[0])'),
case('pytest-dev__pytest-7571',
     'Find why caplog.set_level may affect capture after a test has finished.',
     'When a fixture modifies only logger levels, compare the saved per-logger state with teardown restoration.',
     'Trace saved log levels and fixture finalization. When handler mutation is visible, check whether the handler has an independent original level and restoration path.',
     'src/_pytest/logging.py','470|475|result._finalize()','350|358|logger.setLevel(level)','433|438|self.handler.setLevel(level)'),
case('openlibrary-0d13e6b',
     'Investigate duplicate authors caused by leading honorifics on import. Find a normalization point that preserves exception names like Dr. Seuss.',
     'If all imported names flow through one formatting step, normalize there before creating the author record.',
     'Inspect how names are formatted and copied. When a match and early return precede formatting, examine the lookup input and normalize before matching, including exceptions.',
     'openlibrary/catalog/add_book/load_book.py','147|158|def import_author','168|174|do_flip(author)','159|167|if existing := find_entity(author)'),
case('openlibrary-431442c',
     'Identify how to replace a node in a Luqum parse tree while keeping its siblings and parent structure intact.',
     'Reuse the existing child-removal path for a replacement if it only rewrites the immediate parent.',
     'Inspect the child collection and parent types. Once recursive pruning appears, check how to substitute in place without dropping a sole-child ancestor or changing sibling order.',
     'openlibrary/solr/query_utils.py','11|18|def luqum_remove_child','23|24|parent.children if c != child','25|32|luqum_remove_child(parent, parents[:-1])'),
case('openlibrary-7232128',
     'Trace normalization of work.-prefixed fields through search so that matching fields are handled consistently.',
     'If field names are normalized in one alias map, start at its lookup and alias rewriting rules.',
     'Check how SearchField aliases are rewritten. When a separate edition traversal is visible, inspect both passes and where field conversion or removal occurs.',
     'openlibrary/plugins/worksearch/schemes/works.py','104|109|field_name_map =','197|205|self.field_name_map[node.name.lower()]','357|365|convert_work_field_to_edition_field(node.name)'),
case('openlibrary-123e6e5',
     'Investigate identifier handling and equality in the affiliate priority queue while preserving priority order and tie breaks.',
     'If queued products use a single ISBN identifier, trace that field through the ordered dataclass and serialization.',
     'Trace the compare flags and serialized representation. When the cache handles multiple identifier formats, inspect ASIN producers and consumers as well as equality and order.',
     'scripts/affiliate_server.py','115|121|class PrioritizedISBN','133|146|"isbn": self.isbn','226|237|ASIN'),
case('openlibrary-f3b26c2',
     'Find why invalid metadata can pass Promise item import validation. Identify the relevant validation and cleanup paths.',
     'For missing book metadata, inspect the required fields and non-empty constraints in the complete-record schema.',
     'Check presence constraints for authors and dates. When a nonempty placeholder year is observed, inspect value-specific checks and source-dependent cleanup order.',
     'openlibrary/plugins/importapi/import_validator.py','18|23|class CompleteBookPlus','25|29|publish_date: NonEmptyStr','openlibrary/catalog/add_book/__init__.py|700|708|1900 for AMZ/BWB/Promise'),
case('qutebrowser-0fc6d11',
     'Investigate how to add local-path suggestions to :open without altering existing completion categories. Consider favorites and typed directories.',
     'For a completion category populated at model construction, follow the list-backed registration used by bookmarks.',
     'Check the category registry and list category. When set_pattern dispatch is visible, trace a dynamic category and how it rebuilds entries as the typed path changes.',
     'qutebrowser/completion/models/urlmodel.py','57|68|def url(','79|89|listcategory.ListCategory','qutebrowser/completion/models/completionmodel.py|175|185|cat.set_pattern(pattern)'),
]

def replay(item,ops):
    with open_branch(item) as env:
        result=[]
        for action,anchor in ops:
            obs=env.step(action)
            if anchor not in obs: raise ValueError((item['task'],action,anchor,obs[:300]))
            result.append(dict(action=action,observation=obs,sha256=sha(obs.encode())))
        return result

def build():
    rows=json.loads((HERE/'environment.json').read_bytes())
    if len(rows)!=len(CASES) or len(set(r['task'] for r in rows))!=12:raise ValueError('task set')
    receipts=[]
    for r in rows:
        (key,goal,prior,criterion,ops),=[v for v in CASES if v[0] in r['task']]
        obj=tree(r['image_id'],r['sha256'])
        if sha(obj['instruction'].encode())!=r['instruction_sha256']:raise ValueError('issue drift')
        r.update(goal=goal,prior=prior,criterion=criterion,
                 source='Fresh read-only source observations on frozen benchmark HEAD '+r['commit']+' in '+r['image'],
                 early=[ops[0][0]], stable=[ops[1][0]], changed=[ops[2][0]])
        traces={}
        for arm,ps in [('early',ops[:1]),('stable',ops[:2]),('changed',ops[0:1]+ops[2:3])]:
            a=replay(r,ps)
            if a!=replay(r,ps):raise ValueError('non-repeatable')
            traces[arm]=a
        if not (traces['early']==traces['stable'][:1]==traces['changed'][:1] and traces['stable']!=traces['changed']):
            raise ValueError('nonmatching prefixes')
        receipts.append(dict(task=r['task'],image_id=r['image_id'],tree=r['tree'],repeats=2,traces=traces))
        print(key,'ok')
    for name,value in [('receipts',receipts),('manifest',rows)]:
        (HERE/(name+'.json')).write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':
    os.umask(0o077)
    build()
