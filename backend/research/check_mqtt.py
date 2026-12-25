"""Launch the packaged MQTT client against an isolated TLS loopback fixture."""
from datetime import datetime, timezone
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"backend"))
sys.path.insert(0,str(ROOT/"backend/tests"))
from test_mqtt_bridge import TOPIC, frame, packet, publish


def main(installed, temp):
    python = installed/"runtime/Scripts/python.exe"
    environment = {k:v for k,v in os.environ.items() if not k.startswith(("WATER_", "PYTHON", "COZE_"))}
    kwargs = dict(cwd=installed/"backend",env=environment,
                  creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    key, cert, config = (temp/name for name in ("key.pem","cert.pem","tls.cnf"))
    config.write_text("[req]\ndistinguished_name=dn\n[dn]\n","ascii")
    subprocess.run(["openssl","req","-config",str(config),"-x509","-newkey","rsa:2048","-nodes",
                    "-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=localhost",
                    "-addext","subjectAltName=IP:127.0.0.1"],check=True,stderr=subprocess.PIPE)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert,key)
    folder=temp/"feed"
    command=[str(python),"-B","-m","app.data_ingestion.mqtt_bridge",str(folder)]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0))
        listener.listen()
        listener.settimeout(60)
        subprocess.run(command+["init",str(installed/"demo-outlet.json"),"127.0.0.1",TOPIC,
                       "--port",str(listener.getsockname()[1])],check=True,**kwargs)
        proc=subprocess.Popen(command+["run","--ca",str(cert)],**kwargs)
        try:
            for cycle in range(2):
                conn,_=listener.accept()
                conn.settimeout(8)
                with tls.wrap_socket(conn,server_side=True) as sock:
                    assert packet(sock)[0]==16
                    sock.sendall(bytes.fromhex("20 02 00 00"))
                    kind,body=packet(sock)
                    assert kind==130 and body[4:-1]==TOPIC.encode()
                    sock.sendall(bytes.fromhex("90 03")+body[:2]+b"\x01")
                    data=frame(datetime.now(timezone.utc),2000+cycle)
                    sock.sendall(publish(data))
                    assert packet(sock)==(64,b"\x00\x02")
                    assert (folder/"latest.csv").read_bytes()==data
                for _ in range(100):
                    if not (folder/"latest.csv").exists():
                        break
                    time.sleep(.02)
                assert not (folder/"latest.csv").exists()
                assert (folder/"last.csv").read_bytes()==data
            print("Installed TLS subscriber passed two sessions and disconnected cleanly")
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"work",prefix="mqtt-check-") as folder:
        main(Path(sys.argv[1]).resolve(strict=True),Path(folder))
