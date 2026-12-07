"""Opt-in /28 networks for this campaign, without changing Docker defaults."""
import fcntl,ipaddress,json,pathlib,time
ROOT=pathlib.Path(__file__).resolve().parent
POOL=ipaddress.ip_network('10.253.0.0/16')

def choose_subnet(occupied):
    used=[ipaddress.ip_network(value,strict=False) for value in occupied if value]
    for candidate in POOL.subnets(new_prefix=28):
        if not any(net.version==4 and net.overlaps(candidate) for net in used):return candidate
    raise RuntimeError('This campaign private subnet pool is exhausted')

def install():
    from docker.models.networks import NetworkCollection
    from docker.types import IPAMConfig,IPAMPool
    if getattr(NetworkCollection,'_suz_private_ipam',False):return
    original=NetworkCollection.create
    def create(self,name,*args,**kwargs):
        labels=kwargs.get('labels') or {}
        if labels.get('owner')!='lizh639' or kwargs.get('ipam') is not None:
            return original(self,name,*args,**kwargs)
        # Serialized creation plus daemon-side overlap rejection; uncertain
        # outcomes are reconciled by the caller's existing unique-name logic.
        with (ROOT/'allocation.lock').open('a') as handle:
            fcntl.flock(handle,fcntl.LOCK_EX)
            occupied=[]
            for network in self.client.api.networks():
                occupied.extend(row.get('Subnet') for row in network.get('IPAM',{}).get('Config',[]) or [])
            subnet=choose_subnet(occupied)
            kwargs['ipam']=IPAMConfig(pool_configs=[IPAMPool(subnet=str(subnet),gateway=str(subnet.network_address+1))])
            kwargs['labels']={**labels,'suz_ipam_overlay':'r7'}
            network=original(self,name,*args,**kwargs)
            with (ROOT/'allocation-events.jsonl').open('a') as log:
                log.write(json.dumps(dict(time=time.time(),name=name,network_id=network.id,subnet=str(subnet),owner='lizh639'))+'\n')
            return network
    NetworkCollection.create=create;NetworkCollection._suz_private_ipam=True
