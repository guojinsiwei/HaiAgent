"""Frozen solver temperatures for the independent three-arm fork experiment."""
TEMPS={'delta_v4':1.2,'high':1.3,'rb':1.2}
ARMS=tuple(TEMPS)
AUX=.3
METHOD={'delta_v4':'Delta v4','high':'Repeated sampling (Large Language Monkeys style, adapted to DSH)','rb':'ReasoningBank (frozen top-1 retrieval)'}
CFG = dict(group='DeepSeek official',model='deepseek-flash',account_reasoning=False)
RATES = (1.,4.,.02)  # CNY per million tokens, off-peak: input, output, cached
CAP=200
FINGERPRINT='73542ed2c8053d571c85d712aa4ac397'
