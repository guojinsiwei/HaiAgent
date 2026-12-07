"""Stage fresh Recuris GPT runs with the original task and scorer artifacts."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def put(path, value):
    temporary = path.with_suffix(path.suffix + '.next')
    temporary.write_text(value, encoding='utf-8')
    temporary.replace(path)


def metadata(path, value):
    put(path, json.dumps(value, indent=2) + '\n')


def replace(path, old, new):
    value = path.read_text()
    if value.count(old) != 1:
        raise ValueError(f'Unexpected source for {path.name}: {old}')
    put(path, value.replace(old, new))


def read(path):
    return json.loads(path.read_bytes())


def stage(source, root):
    endpoint = 'https://api.relaycore.cn/v1/responses'
    model = 'gpt-6.1-sol'
    assert root.is_dir() and not (root / 'ready.json').exists()
    assert not (source / 'launch-once.marker').exists() or read(source / 'control.json').get('command') == 'drain'
    seal = read(source / 'ready.json')
    for filename, digest in seal['files'].items():
        origin = source / filename
        with origin.open('rb') as file:
            if hashlib.file_digest(file, 'sha256').hexdigest() != digest:
                raise ValueError(f'Original seal mismatch: {filename}')
        target = root / filename
        if target.exists():
            if not os.path.samefile(target, origin):
                raise ValueError(f'Staging destination conflict: {filename}')
        else:
            os.link(origin, target)
    for name in ('venv', 'dependency-cache', 'incoming', 'image-cache'):
        if not (root / name).is_symlink():
            (root / name).symlink_to(source / name, target_is_directory=True)
    # Harbor caches and admission records are copied into the new run scope.
    for name in ('image-admissions', 'environment-locks'):
        target = root / name
        target.mkdir(exist_ok=True)
        for file in (source / name).glob('*.json'):
            put(target / file.name, file.read_text())
    if not (root / 'dependencies').is_symlink():
        (root / 'dependencies').symlink_to(source / 'dependencies', target_is_directory=True)

    job_prefix = 'tb2-rcgpt-'
    queue = read(source / 'claimed-pending.json')
    for row in queue['rows']:
        row['job'] = row['job'].replace('tb2-rcsupp-', job_prefix, 1)
    metadata(root / 'claimed-pending.json', queue)
    profile = read(source / 'budget-profile.json')
    profile.update(endpoint=endpoint, model=model, jobs=[row['job'] for row in queue['rows']],
                   provider_billed_output_reservation_tokens=16384,
                   rate_basis='Local estimates only. CNY/M: input/cache write 3, cached read 3, output 15. Provider invoice separate.',
                   rate_source='https://priceai.cc/api-transit/models/gpt-6-1-sol')
    metadata(root / 'budget-profile.json', profile)
    protocol = read(source / 'protocol.json')
    protocol.update(endpoint=endpoint, model=model, temperature=None, thinking=True, reasoning_effort='low',
                    provider_billed_output_reservation_tokens=16384,
                    comparison='Recuris GPT model variant, using the same frozen official task environments.',
                    arms=['Recuris historical 64b623381cde'], source_campaign=str(source),
                    shared_provider_guard_sha256=hashlib.sha256((root / 'relay-gpt-responses.mjs').read_bytes()).hexdigest())
    metadata(root / 'protocol.json', protocol)
    previous_job = 'tb2-rcsupp-'
    for name in ('experiment.py', 'disk-reservations.json', 'migration-handoff.json'):
        put(root / name, (source / name).read_text().replace(previous_job, job_prefix))

    replace(root / 'spending.py', "p['input_ceiling_tokens'] * 2 + billing_output * 8",
            "p['input_ceiling_tokens'] * 3 + billing_output * 15")
    replace(root / 'supplement_capacity.py', 'if not ROOT.name.startswith(BASE):', "if 'surf3' not in ROOT.name:")
    replace(root / 'campaign.py', 'port=55923', 'port=55925')
    replace(root / 'model_proxy.py', 'HEAD /v1/messages', 'HEAD /v1/responses')
    replace(root / 'host_agent.py', "        identity=await self.exec_as_agent(env,'id -u; id -g; pwd',timeout_sec=30)",
            """        for patch in sorted((ROOT/'gpt-overlay').iterdir()):
            await env.upload_file(patch, '/opt/kz/'+patch.name)
        identity=await self.exec_as_agent(env,'id -u; id -g; pwd',timeout_sec=30)""")
    replace(root / 'dispatch.py', "SECRET = Path.home() / '.config/hld-benchmark-credentials/relaycore-dpsk-236-20261205.key'",
            "SECRET = (ROOT.parent/'gemini-gpt-3x5-20261114/private/gpt' if 'surf3' in ROOT.name else\n"
            "          Path.home()/'.config/hld-benchmark-credentials/relaycore-gpt-recuris.key')")
    replace(root / 'dispatch.py', "assert json.loads((ROOT/'smoke/result.json').read_text())['matchedToolResult']",
            "assert json.loads((ROOT/'GPT-SMOKE.json').read_text())['passed']")

    overlay = root / 'gpt-overlay'
    overlay.mkdir(exist_ok=True)
    put(overlay / 'relay-gpt-responses.mjs', (root / 'relay-gpt-responses.mjs').read_text())
    files = ('container-run.mjs', 'relay-h2.mjs', 'spending-client.mjs', 'shared-budget.mjs', 'messages-protocol.mjs')
    for file in files:
        original = subprocess.check_output(['tar', '-xOzf', source / 'recuris.tar.gz', 'kz/' + file])
        put(overlay / file, original.decode())
    run = overlay / 'container-run.mjs'
    replace(run, "'--import','/opt/kz/provider-guard.mjs','--import','/opt/kz/route-audit.mjs'",
            "'--import','/opt/kz/relay-gpt-responses.mjs'")
    replace(run, 'https://api.relaycore.cn/v1/messages', endpoint)
    replace(run, "provider:'deepseek-official',model:'deepseek-flash',temperature:0,", f"provider:'relaycore-gpt',model:'{model}',")
    replace(run, "'route.patch.yml'", "'gpt-route.patch.yml'")
    replace(overlay / 'relay-h2.mjs', 'https://api.relaycore.cn/v1/messages', endpoint)
    replace(overlay / 'spending-client.mjs', '*200+usage.output_tokens*800+(usage.cache_read_input_tokens??0)*4+(usage.cache_creation_input_tokens??0)*200',
            '*300+usage.output_tokens*1500+(usage.cache_read_input_tokens??0)*300+(usage.cache_creation_input_tokens??0)*300')
    replace(overlay / 'shared-budget.mjs', "temperature:0,reasoningEffort:'off'", "reasoningEffort:'low'")
    put(overlay / 'gpt-route.patch.yml', '''- id: llm-deepseek
  disabled: true
- id: llm-deepseek-account
  disabled: true
- id: llm-pi-ai
  config:
    providers:
      relaycore-gpt:
        api: openai-responses
        apiKeyEnv: RELAYCORE_API_KEY
        baseURL: https://api.relaycore.cn/v1
        streamIdleTimeoutMs: 360000
        models:
          - id: gpt-6.1-sol
            contextWindow: 128000
            maxTokens: 16384
            inputModalities: [text]
            reasoningEfforts: {low: low}
- id: session-title-llm
  disabled: true
- id: agent-default-model
  config:
    provider: relaycore-gpt
    model: gpt-6.1-sol
- insert:
    - id: paired-budget
      name: /opt/kz/shared-budget.mjs
''')
    names = list(seal['files']) + [str(file.relative_to(root)) for file in sorted(overlay.iterdir())]
    pins = {}
    for name in names:
        with (root / name).open('rb') as file:
            pins[name] = hashlib.file_digest(file, 'sha256').hexdigest()
    metadata(root / 'ready.json', dict(passed=True, files=pins))
    subprocess.run([root / 'venv/bin/python', '-B', root / 'campaign.py'], cwd=root, check=True, timeout=180)
    metadata(root / 'validation.json', dict(passed=True, paid_calls=0, model=model, endpoint=endpoint))


if __name__ == '__main__':
    stage(*[Path(value).resolve() for value in sys.argv[1:]])
