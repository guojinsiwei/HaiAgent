"""Bound a synchronous official evaluator without swallowing its timeout."""
import signal,threading
class _Expired(BaseException):pass
def evaluate(env,seconds=300):
 if threading.current_thread() is not threading.main_thread():raise RuntimeError('Evaluator deadline requires main thread')
 old=signal.getsignal(signal.SIGALRM)
 def alarm(*_):raise _Expired()
 signal.signal(signal.SIGALRM,alarm);previous=signal.setitimer(signal.ITIMER_REAL,seconds)
 try:return env.evaluate()
 except _Expired:raise TimeoutError('Official evaluator exceeded '+str(seconds)+' seconds; solved state retained') from None
 finally:signal.setitimer(signal.ITIMER_REAL,*previous);signal.signal(signal.SIGALRM,old)
