# SPDX-License-Identifier: GPL-3.0-or-later
"""PYTHONPATH=. python benchmarks/switches.py after build.sh. No provider or display needed."""
import os
import socket
import tempfile
from types import SimpleNamespace


def run():
    import gi
    gi.require_version('Gtk','4.0')
    from playback import Player,Pipeline

    # Replace libmpv's fd consumer with the benchmark. Exercise the actual
    # curl/FFmpeg teardown and check EOF at the server on every handoff.
    player=SimpleNamespace(pipe=None,ref='fixture',released={},handle=None)
    player.disconnect=lambda:Player.disconnect(player)
    player.generation=0
    from pathlib import Path
    def resources():
        rss=Path('/proc/self/status').read_text().split('VmRSS:')[1].split()[0]
        return int(rss),len(os.listdir('/proc/self/fd'))
    samples=[]
    with socket.socket() as server:
        server.bind(('127.0.0.1',0))
        server.listen()
        server.settimeout(4)
        previous=None
        try:
            for i in range(1001):
                old=player.pipe
                children=list(old.processes) if old else []
                Player.stop(player)
                assert all(child.poll() is not None for child in children)
                if old:
                    os.close(old.fd)
                    assert not old.processes
                player.pipe=Pipeline(f'http://127.0.0.1:{server.getsockname()[1]}/{i}.ts')
                if previous:
                    previous.setblocking(False)
                    try:assert previous.recv(1)==b''
                    except ConnectionResetError:pass  # curl was killed with headers pending
                    previous.close()
                previous,_=server.accept()
                previous.settimeout(4)
                request=b''
                while b'\r\n\r\n' not in request:
                    block=previous.recv(4096)
                    assert block
                    request+=block
                assert request.startswith(f'GET /{i}.ts '.encode())
                if i and i%100==0:samples.append(resources())
                previous.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: video/mp2t\r\n\r\n')
        finally:
            if player.pipe:
                os.close(player.pipe.fd)
                Player.stop(player)
            if previous:previous.close()
    print('RSS KiB and open descriptors every 100 switches',samples)
    assert samples[-1][1]<=samples[0][1]+2
    print('PASS: 1000 local channel handoffs, previous connection closed before each new request')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        os.environ.update(XDG_DATA_HOME=folder,NO_PROXY='127.0.0.1',no_proxy='127.0.0.1')
        run()
