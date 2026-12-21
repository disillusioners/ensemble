import ctypes, json, signal, socket, sys
port, log = int(sys.argv[1]), sys.argv[2]
signal.signal(signal.SIGTERM, signal.SIG_IGN)
body = json.dumps({"status": "ok", "role": "public-surface", "enabled": True, "stale": False, "serving": True}).encode()
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('127.0.0.1', port)); s.listen(64)
fh = open(log, 'a', buffering=1)
fh.write('LISTEN %d\n' % port)
if len(sys.argv) > 3 and sys.argv[3] == 'nondumpable':
    ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)
    fh.write('NONDUMPABLE\n')
while True:
    try:
        c, _ = s.accept()
    except OSError:
        continue
    try:
        data = c.recv(4096)
        if b'GET /views/livez' in data:
            c.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ' + str(len(body)).encode() + b'\r\nConnection: close\r\n\r\n' + body)
        else:
            c.sendall(b'HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
    except OSError:
        pass
    try:
        c.close()
    except OSError:
        pass
