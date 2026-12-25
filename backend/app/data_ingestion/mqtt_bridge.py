"""Optional single-topic, subscribe-only MQTT 3.1.1 gateway. See docs/MQTT.md."""
import argparse
from contextlib import closing
import csv
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import ssl
from tempfile import NamedTemporaryFile

from . import mqtt_log
from .monitor import Register, parse_snapshot, read_file, validate_outlets

LOG = logging.getLogger("snapshot")


def register(raw):
    reg = Register.model_validate_json(raw.decode("utf-8-sig"))
    points = {p.tag:p for p in reg.points}
    if len(points) != len(reg.points):
        raise ValueError("Duplicate tag")
    validate_outlets(reg.outlets, points)
    return reg, points


def initialize(folder, raw, topic, host, port):
    register(raw)
    if not topic.strip() or any(c in topic for c in ("+", "#", "\0")):
        raise ValueError("One exact topic required")
    folder.mkdir()
    mqtt_log.init(folder, hashlib.sha256(raw).hexdigest())
    (folder/"register.json").write_bytes(raw)
    (folder/"mqtt.json").write_text(json.dumps(dict(topic=topic,host=host,port=port,
        digest=hashlib.sha256(raw).hexdigest())), "utf8")


class Bridge:
    def __init__(self, folder):
        self.folder = folder
        self.config = json.loads((folder/"mqtt.json").read_text("utf8"))
        self.latest = folder/"latest.csv"
        self.last = folder/"last.csv"
        self.reg, self.points = register(self.check_register())
        self.offline()
        if not (folder/mqtt_log.NAME).exists():
            mqtt_log.init(folder,self.config["digest"])
        self.previous = mqtt_log.last(folder) or (read_file(self.last) if self.last.exists() else None)
        self.stamp = self.decode(self.previous, datetime.max.replace(tzinfo=timezone.utc)) if self.previous else None

    def check_register(self):
        raw = read_file(self.folder/"register.json")
        if hashlib.sha256(raw).hexdigest() != self.config["digest"]:
            raise RuntimeError("Register changed. Initialize a new directory.")
        return raw

    def offline(self):
        if self.latest.exists():
            self.latest.replace(self.last)

    def decode(self, content, now):
        if len(content)>1048576:
            raise ValueError("size")
        rows = parse_snapshot(content, self.points, now)
        stamps = {r[0] for r in rows.values()}
        if len(stamps)!=1:
            raise ValueError("mixed timestamps")
        return datetime.fromisoformat(stamps.pop())

    def accept(self, topic, retained, content, now):
        self.check_register()
        if retained or topic != self.config["topic"]:
            return "ignored"
        try:
            stamp = self.decode(content, now)
        except (ValueError, csv.Error, OverflowError):
            self.offline()
            return "malformed"
        if self.stamp is not None and stamp <= self.stamp:
            if stamp < self.stamp:
                return "rollback"
            if content == self.previous:
                return "duplicate"
            self.offline()
            return "conflict"
        if (now-stamp).total_seconds() > max(p.max_age_s for p in self.points.values()):
            self.offline()
            return "expired"
        mqtt_log.append(self.folder,self.config["digest"],stamp,content)
        with NamedTemporaryFile(dir=self.folder,delete=False) as f:
            tmp = Path(f.name)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        try:
            tmp.replace(self.latest)
        finally:
            tmp.unlink(missing_ok=True)
        self.stamp, self.previous = stamp, content
        return "accepted"


def subscriber(bridge, context):
    import paho.mqtt.client as mqtt
    cfg = bridge.config
    if context is not None and (not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED):
        raise ValueError("TLS certificate verification required")
    if context is None and (not bridge.reg.synthetic or cfg["host"] != "127.0.0.1"):
        raise ValueError("Plaintext is limited to loopback synthetic tests")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, clean_session=True,
                         protocol=mqtt.MQTTv311)
    if context is not None:
        client.tls_set_context(context)
        if os.getenv("WATER_MQTT_USER"):
            client.username_pw_set(os.environ["WATER_MQTT_USER"], os.environ["WATER_MQTT_PASSWORD"])

    def connected(c, userdata, flags, reason, properties):
        if reason.is_failure:
            raise RuntimeError("Broker rejected connection")
        if c.subscribe(cfg["topic"], qos=1)[0] != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError("Subscribe failed")

    def subscribed(c, userdata, mid, reasons, properties):
        if len(reasons)!=1 or reasons[0].is_failure:
            raise RuntimeError("Subscription denied")
        LOG.info("Subscribed")

    def message(c, userdata, msg):
        result = bridge.accept(msg.topic,msg.retain,msg.payload,datetime.now(timezone.utc))
        if result not in ("accepted","duplicate"):
            LOG.warning("Snapshot %s",result)

    def disconnected(*args):
        bridge.offline()
        LOG.warning("Disconnected")

    client.on_connect, client.on_subscribe = connected, subscribed
    client.on_message, client.on_disconnect = message, disconnected
    client.reconnect_delay_set(1,30)
    client.connect_async(cfg["host"],cfg["port"],keepalive=15)
    return client


def main():
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("register",type=Path)
    init.add_argument("host")
    init.add_argument("topic")
    init.add_argument("--port",type=int,default=8883)
    run = sub.add_parser("run")
    run.add_argument("--ca")
    run.add_argument("--cert")
    run.add_argument("--key")
    args = parser.parse_args()
    if args.command=="init":
        initialize(args.folder,read_file(args.register),args.topic,args.host,args.port)
        return
    context = ssl.create_default_context(cafile=args.ca)
    if args.cert or args.key:
        context.load_cert_chain(args.cert,args.key)
    with closing(sqlite3.connect(args.folder/"owner.db",timeout=0)) as db:
        db.execute("BEGIN EXCLUSIVE")
        bridge = Bridge(args.folder)
        client = subscriber(bridge,context)
        try:
            client.loop_forever(retry_first_connection=True)
        finally:
            bridge.offline()
            client.disconnect()


if __name__=="__main__":
    main()
