"""Fresh website lease, official login and scorer; no task answers enter Solver."""
import json
import os
from pathlib import Path
import uuid

from rpc_client import rpc


def private_site_urls(lease_urls):
    """Keep official storefront API helpers inside the same private admin site."""
    urls={site:'http://unused.invalid/'+site for site in
          ['shopping','shopping_admin','reddit','gitlab','map','wikipedia']}
    urls.update(lease_urls)
    if 'shopping_admin' in lease_urls and 'shopping' not in lease_urls:
        urls['shopping']=lease_urls['shopping_admin'].rstrip('/').removesuffix('/admin')
    return urls


def create_environment(root,task,arm,*,client):
    broker=json.loads((root/'broker.json').read_text())
    raw=task['environment_task']['official_task']
    lease=rpc(broker,'/lease',{'sites':raw['sites']})
    directory=root/'leases'/str(os.getpid())/uuid.uuid4().hex
    directory.mkdir(parents=True)
    (directory/'lease.json').write_text(json.dumps(lease,indent=2))
    try:
        # Each episode is a separate process; official modules are imported only
        # after its private site URLs have been installed in that process.
        urls=private_site_urls(lease['urls'])
        os.environ.update({k.upper():v for k,v in urls.items()})
        os.environ['HOMEPAGE']='http://unused.invalid/home'
        from browser_env.auto_login import renew_comb
        auth=directory/'auth';auth.mkdir()
        if raw.get('storage_state'):
            renew_comb(sorted(raw['sites']),auth_folder=str(auth))
        text=json.dumps(raw)
        for site,url in urls.items():text=text.replace('__'+site.upper()+'__',url)
        config=json.loads(text)
        if config.get('storage_state'):
            config['storage_state']=str(auth/('.'.join(sorted(raw['sites']))+'_state.json'))
        path=directory/'task.json';path.write_text(json.dumps(config,indent=2))
        # Keep the original official scoring prompt/decision function. Only its
        # model transport is replaced by the same metered GLM used by all arms.
        import evaluation_harness.helper_functions as helpers
        def judge(*args,**kwargs):
            messages=kwargs.get('messages')
            if messages is None:
                messages=next((x for x in args if isinstance(x,list)),None)
            if messages is None:raise ValueError('official judge messages missing')
            return client.complete('grader',messages)
        helpers.generate_from_openai_chat_completion=judge
        from additive.webarena_lite import WebArenaLiteEnvironment
        env=WebArenaLiteEnvironment(path)
        close=env.close
        def release():
            try:close()
            finally:rpc(broker,'/release',{'lease':lease['lease']})
        env.close=release
        return env
    except BaseException:
        rpc(broker,'/release',{'lease':lease['lease']})
        raise
