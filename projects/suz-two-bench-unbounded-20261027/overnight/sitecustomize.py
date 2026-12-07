"""Only new explicitly opted-in campaign interpreters load this adapter."""
import os
if os.environ.get('SUZ_PRIVATE_IPAM')=='1':
    try:
        import hashlib,json,pathlib
        root=pathlib.Path(__file__).resolve().parent
        validation=json.loads((root/'validated.json').read_text())
        if not validation.get('passed'):raise RuntimeError('Adapter validation missing')
        for name,expected in validation['source_sha256'].items():
            if hashlib.sha256((root/name).read_bytes()).hexdigest()!=expected:raise RuntimeError('Adapter source changed')
        from private_ipam import install
        install()
    except Exception as error:
        raise SystemExit('Private network adapter initialization failed: '+type(error).__name__)
