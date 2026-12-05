"""Pump TCP between a WSL socket and the robot Foxglove bridge.

Windows starts this and connects outbound to WSL. Do not proxy the bytes
through this process's stdin or stdout. That pipe stalls for seconds.
"""

import socket
import sys
import threading

wsl_host, wsl_port, robot_host, robot_port = sys.argv[1:5]
left = socket.create_connection((wsl_host, int(wsl_port)), 5)
right = socket.create_connection((robot_host, int(robot_port)), 8)
for sock in (left, right):
    sock.settimeout(None)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


def pump(source, dest):
    try:
        while True:
            data = source.recv(1 << 20)
            if not data:
                break
            dest.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dest.shutdown(socket.SHUT_WR)
        except OSError:
            pass


threads = (
    threading.Thread(target=pump, args=(left, right), daemon=True),
    threading.Thread(target=pump, args=(right, left), daemon=True),
)
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
