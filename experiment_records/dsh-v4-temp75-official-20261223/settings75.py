"""The temperature sweep is local to this campaign."""
TEMPS = {'t03': 0.3, 't07': 0.7, 't10': 1.0, 't12': 1.2}
ARMS = tuple(TEMPS)
CFG = dict(group='DeepSeek official',model='deepseek-flash',account_reasoning=False)
RATES = (1.,4.,.02)  # CNY per million tokens, off-peak: input, output, cached
REPEATS = 6
CAP = 75
