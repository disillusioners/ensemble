import socket, sys, time, signal
port = int(sys.argv[1]); linger = int(sys.argv[2])
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('127.0.0.1', port)); s.listen(64)
body = b'{"status":"ok","role":"public-surface","enabled":true,"stale":false,"serving":true}'
stop = {'v': False}
def h(sig, f): stop['v'] = True
signal.signal(signal.SIGTERM, h)
import threading
def serve():
    while not stop['v']:
        try: c,_ = s.accept()
        except OSError: continue
        try:
            c.recv(4096)
            c.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: '+str(len(body)).encode()+b'\r\nConnection: close\r\n\r\n'+body)
        except OSError: pass
        try: c.close()
        except OSError: pass
threading.Thread(target=serve, daemon=True).start()
while not stop['v']:
    time.sleep(0.05)
time.sleep(linger/1000.0)
try: s.close()
except OSError: pass
