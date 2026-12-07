"""Deployment-only environment repairs; native scoring semantics stay unchanged."""
import json
from pathlib import Path


def active_tab_info(env, config):
    """Observe the existing active page without opening a second copy to grade it."""
    from desktop_env.evaluators.getters.chrome import get_active_url_from_accessTree, sync_playwright
    url = get_active_url_from_accessTree(env, config)
    if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
        raise RuntimeError('Missing actual active URL')
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f'http://{env.vm_ip}:{env.chromium_port}')
        matches = [page for context in browser.contexts for page in context.pages
                   if page.url.rstrip('/') == url.rstrip('/')]
        if not matches:
            raise RuntimeError('No existing page matches the active accessibility URL')
        page = matches[0]
        return dict(title=page.title(), url=page.url, content=page.content())


def prepare(factory, task, out):
    desktop = factory(task, out)
    if task['id'] == 'a96b564e-dbe9-42c3-9ccf-b4498073438a':
        evaluator = task['evaluator']
        assert evaluator['func'] == 'is_expected_active_tab'
        assert evaluator['expected']['rules']['type'] == 'url'
        desktop.env.result_getter = active_tab_info
        (Path(out)/'getter-repair.json').write_text(json.dumps(dict(
            scope='active_tab_info', metric_unchanged=True,
            source='Existing page matched to actual accessibility URL; no navigation'), indent=2))
    return desktop
