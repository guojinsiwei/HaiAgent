"""Refresh fixed-endpoint ingress evidence from the campaign host without credentials."""
import datetime
import json
import ssl
from urllib.parse import urlsplit
from urllib.request import urlopen


def attest(root):
    import model_proxy
    protocol = json.loads((root/'protocol.json').read_bytes())
    prior = protocol['approved_ingress']
    endpoint = urlsplit(protocol['endpoint'])
    ip = prior['pinned_ipv4']
    if (endpoint.scheme != 'https' or endpoint.hostname != prior['hostname'] or endpoint.path != '/v1/responses' or
            model_proxy.REGIONAL_INGRESS != {ip} or model_proxy.RECURIS_INGRESS_HOST is not None):
        raise RuntimeError('Changed model ingress or alternate route enabled')
    urls = [f'https://ipinfo.io/{ip}/json', f'https://ipwho.is/{ip}']
    origins = []
    for url in urls:
        try:
            with urlopen(url, timeout=10) as response:
                geo = json.load(response)
            country = geo.get('country_code') or geo.get('country')
            if geo.get('ip') == ip and isinstance(country, str) and len(country) == 2:
                origins.append({'source':url, 'country':country, 'city':geo.get('city')})
        except (OSError, ValueError):
            continue
    if not origins or any(item['country'] != 'GB' for item in origins):
        raise RuntimeError('Cannot reconfirm the pinned London ingress from this host')
    with model_proxy.connect(endpoint.hostname, 443) as connection:
        with ssl.create_default_context().wrap_socket(connection, server_hostname=endpoint.hostname) as tls:
            tls.settimeout(10)
            peer = tls.getpeername()[0]
            tls.sendall(f'HEAD {endpoint.path} HTTP/1.1\r\nHost: {endpoint.hostname}\r\nConnection: close\r\n\r\n'.encode())
            status = int(tls.recv(4096).split(b'\r\n',1)[0].split()[1])
            if peer != ip or status >= 500 or status in (408, 429):
                raise RuntimeError('Pinned model ingress unavailable')
            receipt = dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), endpoint=protocol['endpoint'],
                           host=endpoint.hostname, peer=peer, tls=tls.version(), http_head=status,
                           fallback=False, origins=origins)
    (root/'ingress-verified.json').write_text(json.dumps(receipt, indent=2)+'\n')
    return receipt
