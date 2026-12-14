"""Constrain the existing CONNECT proxy to verified regional ingress addresses."""
from pathlib import Path


def install(root: Path):
    # Populate only with provider-confirmed region-bound, non-anycast addresses.
    # The default RelayCore hostname currently resolves to LA1 from surf3.
    patches = {
        'model_proxy.py': [
            ('def connect(host,port,timeout=6):', '''REGIONAL_INGRESS = frozenset()

def require_regional_ingress():
    if not REGIONAL_INGRESS:
        raise OSError('regional_ingress_unverified')

def connect(host,port,timeout=6):
    require_regional_ingress()'''),
            ('            stream=socket.socket(af,kind,proto);', '''            if address[0] not in REGIONAL_INGRESS:
                continue
            stream=socket.socket(af,kind,proto);'''),
        ],
        'dispatch.py': [
            ("    if mode != 'offline':", """    if mode != 'offline':
        from model_proxy import require_regional_ingress
        require_regional_ingress()"""),
        ],
        'campaign.py': [
            ("if __name__=='__main__':", """if __name__=='__main__':
    if any(x in sys.argv for x in ('--launch','--supervise','--resume','--resume-supervise')):
        from model_proxy import require_regional_ingress
        require_regional_ingress()"""),
        ],
    }
    for name, changes in patches.items():
        path = root / name
        source = path.read_text()
        for old, new in changes:
            if new in source:
                continue
            if source.count(old) != 1:
                raise ValueError(f'Unexpected regional routing entry in {name}')
            source = source.replace(old, new)
        compile(source, str(path), 'exec')
        temporary = path.with_suffix('.region-next')
        temporary.write_text(source)
        temporary.chmod(path.stat().st_mode)
        temporary.replace(path)
