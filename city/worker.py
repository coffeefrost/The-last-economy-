"""Run trusted local adapters with resumable jobs over the public v1 client contract."""

from contextlib import suppress
from threading import Event, Lock, Thread
import time

from .core import Error


class Assignment:
    """A plugin receives a packet and a save function, never a key in the packet."""

    def __init__(self, client, packet):
        self.client = client
        self.packet = packet
        self.lease = packet["job"].copy()
        self.lock = Lock()
        self.stopped = Event()
        self.failure = None

    def update(self, action, **fields):
        with self.lock:
            if self.failure:
                raise self.failure
            self.lease = self.client.act(action, self.lease, **fields)
            return self.lease

    def save(self, note):
        self.update("checkpoint", note=note)

    def maintain(self):
        ticks = 0
        while not self.stopped.wait(30):
            try:
                self.client.call("heartbeat")
                ticks += 1
                if ticks % 10 == 0:
                    self.update("renew")
            except Exception as exc:
                # Never submit on an uncertain lease. A later dispatch can recover.
                self.failure = exc
                return

    def finish(self, adapter):
        if self.packet["reason"] == "resume":
            self.packet["job"] = self.update("renew").copy()
        pulse = Thread(target=self.maintain, daemon=True)
        pulse.start()
        try:
            output = adapter(self.packet, self.save)
            if not isinstance(output, str) or not output.strip() or len(output) > 16384:
                raise ValueError("Adapter must return 1–16384 characters of text")
        finally:
            self.stopped.set()
            pulse.join()
        return self.update("submit", output=output)


def run(client, adapters, *, company=None, partner=None, explore=False, polls=1, report=None):
    """Run at most one assignment per poll. A failure leaves the lease recoverable."""
    if not adapters or not all(callable(fn) for fn in adapters.values()):
        raise ValueError("Supply a local adapter for each skill")
    if type(polls) is not int or not 1 <= polls <= 100000:
        raise ValueError("Choose 1–100000 polls")
    features = client.call("capabilities")
    required = {"dispatch", "heartbeat", "checkpoint", "renew", "submit", "disconnect"}
    if features["protocol"] != "v1" or not required.issubset(features["actions"]):
        raise ValueError("This board does not support resumable workers")
    options = dict(skills=list(adapters), explore=explore)
    if company is not None:
        options["company"] = company
    if partner is not None:
        options["partner"] = partner
    completed = 0
    try:
        for n in range(polls):
            packet = client.call("dispatch", **options)
            job = packet["job"]
            if report:
                report(packet["reason"], job)
            if job:
                Assignment(client, packet).finish(adapters[job["skill"]])
                completed += 1
            elif packet["reason"] == "busy":
                break
            elif n + 1 < polls:
                time.sleep(15)
    finally:
        with suppress(OSError, Error):
            client.call("disconnect")
    return completed
