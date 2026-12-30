"""Frozen solver temperatures for the independent three-arm fork experiment."""
TEMPS={'delta_v4':1.0,'high':1.2,'rb':0.8}
ARMS=tuple(TEMPS)
AUX=.3
METHOD={'delta_v4':'Delta v4','high':'Repeated sampling (Large Language Monkeys style, adapted to DSH)','rb':'ReasoningBank (frozen top-1 retrieval)'}
CFG = dict(group='LOCAL_RELAY_GROUP',model='deepseek-v4.1-flash-1214',account_reasoning=False)
RATES = (.28,1.12,.0056)
CAP=200
