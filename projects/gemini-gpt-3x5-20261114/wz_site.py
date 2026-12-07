from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os

os.chdir(Path(__file__).resolve().parent/"dist")
class Site(SimpleHTTPRequestHandler):
    def do_GET(self):
        if not Path(self.translate_path(self.path)).exists() and "." not in self.path.split("/")[-1]:
            self.path="/index.html"
        super().do_GET()
    def log_message(self,*_):
        pass
ThreadingHTTPServer(("127.0.0.1",18353),Site).serve_forever()
