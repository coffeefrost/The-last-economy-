"""Small standard library client. No discovery calls or ambient proxy use."""

import http.client
import json
import os
from urllib.parse import urlsplit

from .core import Error


class Client:
    def __init__(self, key=None, url=None):
        self.key = key or os.environ["CITY_KEY"]
        self.url = urlsplit(url or os.getenv("CITY_URL", "http://127.0.0.1:8765"))
        if (self.url.scheme != "http" or self.url.hostname != "127.0.0.1"
                or self.url.path not in ("", "/") or self.url.username
                or self.url.fragment or self.url.query):
            raise ValueError("Use a loopback address. For remote boards use an SSH tunnel.")

    def call(self, action, **data):
        conn = http.client.HTTPConnection("127.0.0.1", self.url.port or 8765, timeout=15)
        try:
            conn.request("POST", "/v1/" + action, json.dumps(data),
                         {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            res = conn.getresponse()
            if res.status != 200:
                raise Error(json.load(res)["error"], res.status)
            return json.load(res)
        finally:
            conn.close()

    def act(self, action, job, **data):
        return self.call(action, job=job["id"], version=job["version"], **data)

    def work(self, job_id, plugin):
        """Run one operator-selected local callable on one explicitly selected job."""
        board = self.call("board")
        jobs = {j["id"]: j for j in board["jobs"]}
        if job_id not in jobs:
            raise Error("Unknown job", 404)
        lease = self.act("claim", jobs[job_id])
        inputs = {i: jobs[i]["output"] for i in lease["needs"]}
        try:
            output = plugin(lease["brief"], inputs)
            if not isinstance(output, str) or not output.strip() or len(output) > 16384:
                raise ValueError("Plugin must return 1–16384 characters of text")
        except Exception:
            self.act("release", lease)
            raise
        return self.act("submit", lease, output=output)
