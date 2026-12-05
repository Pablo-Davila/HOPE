"""Listen on 127.0.0.1:8766 and bridge each client to the robot.

Foxglove in WSL connects here. A Windows Python process dials back into WSL
and dials the robot. WSL cannot open a TCP connection to the Windows host
when Windows Firewall drops it, and a stdio pipe to Windows Python stalls
long enough to fail the console heartbeat.
"""

import shutil
import socket
import subprocess
import sys
import threading
from pathlib import Path

PUMP = Path(__file__).with_name("windows_foxglove_pump.py")


def wsl_ip() -> str:
    output = subprocess.check_output(["hostname", "-I"], text=True)
    return output.split()[0]


def windows_python() -> str:
    found = sorted(Path("/mnt/c/Program Files").glob("Python*/python.exe"))
    if not found:
        raise SystemExit("Windows Python not found under /mnt/c/Program Files/Python*")
    return str(found[-1])


def bridge(client: socket.socket, robot_host: str, wsl_address: str, python_exe: str) -> None:
    client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    gate = socket.create_server(("0.0.0.0", 0))
    port = gate.getsockname()[1]
    pump_path = subprocess.check_output(["wslpath", "-w", str(PUMP)], text=True).strip()
    proc = subprocess.Popen(
        [python_exe, pump_path, wsl_address, str(port), robot_host, "8766"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    gate.settimeout(8)
    try:
        remote, _addr = gate.accept()
    except TimeoutError:
        print("PUMP_TIMEOUT", flush=True)
        proc.kill()
        gate.close()
        client.close()
        return
    gate.close()
    remote.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def pump(source: socket.socket, dest: socket.socket) -> None:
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

    workers = (
        threading.Thread(target=pump, args=(client, remote), daemon=True),
        threading.Thread(target=pump, args=(remote, client), daemon=True),
    )
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    proc.kill()
    remote.close()
    client.close()


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: wsl_foxglove_relay.py ROBOT_IP")
    if shutil.which("wslpath") is None:
        raise SystemExit("wslpath is required")
    robot_host = sys.argv[1]
    wsl_address = wsl_ip()
    python_exe = windows_python()
    server = socket.create_server(("127.0.0.1", 8766))
    print(f"RELAY 127.0.0.1:8766 via {wsl_address} -> {robot_host}:8766", flush=True)
    while True:
        client, _addr = server.accept()
        print("CLIENT", flush=True)
        threading.Thread(
            target=bridge,
            args=(client, robot_host, wsl_address, python_exe),
            daemon=True,
        ).start()


if __name__ == "__main__":
    main()
