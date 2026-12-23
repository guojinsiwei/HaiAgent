from stage import H,O,sha,read
d=H/'five'
assert not (d/'launched').exists() and not (d/'checked.json').exists() and not list((d/'runs').iterdir())
assert sha(d/'delta2_evo/deployment/gate.py')=='280b0a8d401140ba9650ca48da0045f41fcfb2ac986a91c2fae8e0ee72ae7769'
assert read(d/'campaign.json')==read(O/'campaign.json')
d.rename(H/'preflight-only')
