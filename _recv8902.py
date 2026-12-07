
import os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
OUT = r"E:\Python\Agent_1\work\clawhunt\sc2335\_pulled"
os.makedirs(OUT, exist_ok=True)
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        name = os.path.basename(self.path.strip("/")) or "up.bin"
        n = int(self.headers.get("Content-Length") or 0)
        fp = os.path.join(OUT, name); got = 0
        with open(fp, "wb") as f:
            while got < n:
                b = self.rfile.read(min(65536, n - got))
                if not b: break
                f.write(b); got += len(b)
        sys.stderr.write("RECV %s %d/%d\n" % (name, got, n)); sys.stderr.flush()
        self.send_response(200); self.send_header("Content-Length","2"); self.end_headers()
        self.wfile.write(b"ok")
    def log_message(self, *a): pass
ThreadingHTTPServer(("0.0.0.0", 8902), H).serve_forever()
