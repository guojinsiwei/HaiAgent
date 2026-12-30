"""Supplementary temperatures, by solver role only."""
TEMPS={'high':1.2,'rb':0.8}
ARMS=tuple(TEMPS)
AUX=.3
METHOD={'high':'Native DSH repeated sampling at 1.2','rb':'ReasoningBank frozen top-1 at 0.8'}
CFG=dict(group='DeepSeek official',model='deepseek-flash',account_reasoning=False)
RATES=(1.,4.,.02)
CAP=200
