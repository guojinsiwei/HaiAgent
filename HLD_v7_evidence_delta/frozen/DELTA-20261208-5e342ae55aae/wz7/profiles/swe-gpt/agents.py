from host_agent import PairAgent
class HLD(PairAgent):
 arm='hld-old'
 @staticmethod
 def name():return 'hld-v7-frozen-control'
class Recuris(PairAgent):
 arm='hld-new'
 @staticmethod
 def name():return 'hld-v7-repair2'
class OfflineHLD(HLD):
 @staticmethod
 def name():return 'hld-v5-keyless'
 async def run(self,instruction,environment,context):
  import asyncio,os
  from ensure_cache import ensure
  await asyncio.to_thread(ensure,os.environ['PAIRED_TASK'])
  result=await self.exec_as_agent(environment,'/opt/node/bin/node --check /opt/kz/container-run.mjs && /opt/kz-python/bin/python3 --version',cwd=self.cwd,timeout_sec=30)
  if result.return_code:raise RuntimeError('Runtime entry failed')
  import os
  if os.environ.get('ENTRY_ACCEPTANCE')=='1':
   from entry_probe import probe
   await probe(self,environment,instruction)
  context.metadata={'paid_calls':0,'offline_acceptance':True}
class OfflineRecuris(OfflineHLD):
 arm='hld-new'
 @staticmethod
 def name():return 'recuris-v5-keyless'

# Both scheduler lanes load exactly the frozen-policy candidate.
HLD.source_arm='hld-old'
class Recuris(HLD):
 source_arm='hld-new'
 @staticmethod
 def name(): return 'hld-v7-submission-review'
class OfflineRecuris(OfflineHLD):
 source_arm='hld-new'

# source_arm selects the packed solver; arm keeps the identical V7 host configuration in both runs.
class Compact(Recuris):
    @staticmethod
    def name(): return 'hld-v7-evidence-delta'
class OfflineCompact(OfflineRecuris):
    @staticmethod
    def name(): return 'hld-v7-evidence-delta-keyless'

class FrozenRecuris(PairAgent):
    arm='recuris'
    source_arm='recuris'
    @staticmethod
    def name():return 'recuris-frozen'

class OfflineFrozenRecuris(OfflineHLD):
    arm='recuris'
    source_arm='recuris'
    @staticmethod
    def name():return 'recuris-frozen-keyless'
