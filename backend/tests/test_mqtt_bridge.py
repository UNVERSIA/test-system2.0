import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import socket
import ssl
import shutil
import subprocess
import struct
import time

import pytest
from app.data_ingestion.mqtt_bridge import Bridge, initialize, subscriber
from test_monitor import create

TOPIC = "demo/outlet"
REG = (Path(__file__).resolve().parents[2]/"data/demo/gateway-outlet.json").read_bytes()


def frame(stamp, ppm=2000):
    return ("tag,timestamp,value,unit,quality\n"+"".join(
        f"{tag},{stamp.isoformat()},{value},{unit},GOOD\n"
        for tag,value,unit in [("GAS-01",ppm,"ppm"),("QG-01",1000,"m3/h"),
                               ("TG-01",20,"°C"),("PG-01",101325,"Pa")])).encode()


def test_binding_replay_and_bad_frames(tmp_path):
    folder = tmp_path/"bridge"
    with pytest.raises(ValueError):
        initialize(folder,REG,"demo/#","127.0.0.1",8883)
    initialize(folder,REG,TOPIC,"127.0.0.1",8883)
    with pytest.raises(FileExistsError):
        initialize(folder,REG,TOPIC,"127.0.0.1",8883)
    b = Bridge(folder)
    now = datetime.now(timezone.utc)
    data = frame(now)
    def put(content):
        return b.accept(TOPIC, False, content, now)
    assert put(frame(now-timedelta(days=1)))=="expired"
    assert b.accept(TOPIC,True,data,now)=="ignored"
    assert b.accept("other",False,data,now)=="ignored"
    assert put(frame(now+timedelta(seconds=1)))=="malformed"
    assert put(data.replace(b"QG-01",b"unknown"))=="malformed"
    assert put(data.replace(now.isoformat().encode(),(now-timedelta(seconds=1)).isoformat().encode(),1))=="malformed"
    assert put(data)=="accepted"
    assert put(data)=="duplicate"
    assert put(frame(now-timedelta(seconds=1)))=="rollback"
    assert b.latest.read_bytes()==data
    assert put(frame(now,2200))=="conflict"
    assert not b.latest.exists()
    b = Bridge(folder)
    assert put(data)=="duplicate" and not b.latest.exists()
    (folder/"register.json").write_bytes(REG+b" ")
    with pytest.raises(RuntimeError):
        put(data)


def packet(sock):
    def read(n):
        buf = bytearray()
        while len(buf)<n:
            chunk = sock.recv(n-len(buf))
            assert chunk
            buf.extend(chunk)
        return bytes(buf)
    kind = read(1)[0]
    length = 0
    for i in range(4):
        part = read(1)[0]
        length += (part&127) << (7*i)
        if part<128:
            return kind, read(length)
    raise AssertionError("Invalid length")


def publish(data, retained=False):
    payload = struct.pack("!H",len(TOPIC))+TOPIC.encode()+b"\x00\x02"+data
    size = len(payload)
    assert 128<=size<16384
    return bytes([0x33 if retained else 0x32,128+size%128,size//128])+payload


@pytest.mark.parametrize("tls",[False,True])
def test_loopback_disconnect_resubscribe_and_outlet(tmp_path,tls):
    pytest.importorskip("paho.mqtt.client")
    with socket.socket() as server:
        server.bind(("127.0.0.1",0))
        server.listen()
        server.settimeout(12)
        folder=tmp_path/"feed"
        initialize(folder,REG,TOPIC,"127.0.0.1",server.getsockname()[1])
        bridge=Bridge(folder)
        gw=create(folder)
        context = None
        if tls:
            if not shutil.which("openssl"):
                pytest.skip("OpenSSL CLI required to create ephemeral loopback certificate")
            key,cert = tmp_path/"key.pem", tmp_path/"cert.pem"
            config = tmp_path/"openssl.cnf"
            config.write_text("[req]\ndistinguished_name=dn\n[dn]\n","ascii")
            subprocess.run(["openssl","req","-config",str(config),"-x509","-newkey","rsa:2048","-nodes",
                            "-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=localhost",
                            "-addext","subjectAltName=IP:127.0.0.1"],check=True)
            context = ssl.create_default_context(cafile=str(cert))
            server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server_context.load_cert_chain(cert,key)
        client=subscriber(bridge,context)
        client.loop_start()
        try:
            for cycle in range(2):
                sock,_=server.accept()
                if tls:
                    sock.settimeout(6)
                    sock = server_context.wrap_socket(sock,server_side=True)
                with sock:
                    sock.settimeout(6)
                    assert packet(sock)[0]==0x10
                    sock.sendall(b"\x20\x02\x00\x00")
                    kind,body=packet(sock)
                    assert kind==0x82 and body[2:]==struct.pack("!H",len(TOPIC))+TOPIC.encode()+b"\x01"
                    sock.sendall(b"\x90\x03"+body[:2]+b"\x01")
                    data=frame(datetime.now(timezone.utc),2000+cycle*1000)
                    sock.sendall(publish(data,True))
                    assert packet(sock)==(0x40,b"\x00\x02")
                    assert not bridge.latest.exists()
                    sock.sendall(publish(data))
                    assert packet(sock)==(0x40,b"\x00\x02")
                    gw.poll()
                    rate=gw.view("GAS-01")["outlet"]["current"]["kg_ch4_h"]
                    assert rate==pytest.approx(1.33381*(1+cycle*.5),rel=1e-4)
                for _ in range(100):
                    if not bridge.latest.exists():
                        break
                    time.sleep(.02)
                gw.poll()
                assert gw.view("GAS-01")["status"]=="offline"
        finally:
            client.disconnect()
            client.loop_stop()


def test_plaintext_guard(tmp_path):
    pytest.importorskip("paho.mqtt.client")
    raw = json.loads(REG)
    raw["synthetic"]=False
    folder = tmp_path/"site"
    initialize(folder,json.dumps(raw).encode(),TOPIC,"127.0.0.1",8883)
    with pytest.raises(ValueError):
        subscriber(Bridge(folder),None)


def test_burst_and_restart(tmp_path):
    folder = tmp_path/"bridge"
    initialize(folder,REG,TOPIC,"127.0.0.1",8883)
    bridge = Bridge(folder)
    now = datetime.now(timezone.utc)
    for i in (3,2,1):
        data = frame(now-timedelta(seconds=i))
        if i==2:
            data = data.replace(b"GOOD", b"BAD", 1)
        assert bridge.accept(TOPIC,False,data,now)=="accepted"
    bridge.offline()
    gw = create(folder)
    gw.poll(now)
    assert gw.view(now=now)["status"]=="offline"
    assert bridge.accept(TOPIC,False,frame(now),now)=="accepted"
    gw = create(folder)
    gw.poll(now)
    gw.poll(now)
    result = gw.view("GAS-01",now)
    assert result["mqtt"]==dict(sequence=4,skipped=0,remaining=0)
    assert len(result["history"])==4
    assert len(result["events"])==2
    assert result["events"][0]["state"]=="good"
    assert all(row["first_seen"]==now.isoformat() for row in result["history"])


def test_eviction_and_atomic_cursor(tmp_path,monkeypatch):
    from app.data_ingestion import mqtt_log, monitor
    folder = tmp_path/"bridge"
    initialize(folder,REG,TOPIC,"127.0.0.1",8883)
    bridge = Bridge(folder)
    monkeypatch.setattr(mqtt_log,"LIMIT",3)
    monkeypatch.setattr(mqtt_log,"PAGE",2)
    now = datetime.now(timezone.utc)
    for i in (4,3,2,1,0):
        assert bridge.accept(TOPIC,False,frame(now-timedelta(seconds=i)),now)=="accepted"
    gw = create(folder)
    def reject(*args):
        raise ValueError
    with monkeypatch.context() as m:
        m.setattr(monitor,"record_transitions",reject)
        gw.poll(now)
        assert gw.view(now=now)["status"]=="conflict"
    gw.poll(now)
    result = gw.view(now=now)
    assert result["status"]=="catchup"
    assert result["mqtt"]==dict(sequence=4,skipped=2,remaining=1)
    gw.poll(now)
    result = gw.view("GAS-01",now)
    assert result["mqtt"]==dict(sequence=5,skipped=2,remaining=0)
    assert len(result["history"])==3


def test_shadow_waits_for_buffered_target_without_backdating(tmp_path,monkeypatch):
    from app.data_ingestion import mqtt_log, shadow
    folder = tmp_path/"bridge"
    reg = json.loads(REG)
    reg["outlets"][0]["shadow_cadence_s"] = 60
    initialize(folder,json.dumps(reg).encode(),TOPIC,"127.0.0.1",8883)
    bridge = Bridge(folder)
    gw = create(folder)
    start = datetime(2026,12,1,tzinfo=timezone.utc)
    def at(seconds):
        return start+timedelta(seconds=seconds)
    def send(seconds):
        assert bridge.accept(TOPIC,False,frame(at(seconds)),at(seconds))=="accepted"
    for t in (0,60,120,180):
        send(t)
        gw.poll(at(t+1))
    shadow.issue(gw,lambda:at(182))
    gw.shadow_ready.clear()
    monkeypatch.setattr(mqtt_log,"PAGE",1)
    send(200)
    send(240)
    gw.poll(at(361))
    assert gw.view(now=at(361))["status"]=="catchup"
    assert not gw.shadow_ready.is_set()
    gw.poll(at(362))
    report = gw.view("GAS-01",at(362))["outlet"]["shadow"]
    assert len(report["trials"])==1
    assert report["trials"][0]["status"]=="invalid"
    assert report["trials"][0]["result"]["checked"]==at(362).isoformat()
