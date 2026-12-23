"""Frozen solver temperatures for the independent three-arm fork experiment."""
TEMPS={'delta_v4':1.2,'high':1.6,'rb':1.2}
ARMS=tuple(TEMPS)
AUX=.3
METHOD={'delta_v4':'Delta v4','high':'Repeated sampling (Large Language Monkeys style, adapted to DSH)','rb':'ReasoningBank (frozen top-1 retrieval)'}
