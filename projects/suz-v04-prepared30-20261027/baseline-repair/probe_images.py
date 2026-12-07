import json
import docker
client=docker.from_env(timeout=120)
for tag in ['suz-web-runtime-fixed:20261026','opencua-android116-repair1:20261026']:
    output=client.containers.run(tag,entrypoint='python',command=['-c',
        'import sys,importlib.util,json; print(json.dumps(dict(version=sys.version,modules={n:importlib.util.find_spec(n) is not None for n in ["numpy","sklearn","fastembed","openai","tiktoken","backoff","loguru"]})))'],
        remove=True,runtime='runc',environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'},
        labels={'owner':'lizh639','experiment':'gui-methods-opencua-preflight'})
    print(tag,output.decode().strip())
