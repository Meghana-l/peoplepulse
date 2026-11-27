import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lib.graph import execute          # noqa: E402
from lib.respond import read_json, send_json   # noqa: E402


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            body = read_json(self)
        except (ValueError, json.JSONDecodeError):
            return send_json(self, {"errors": [{"message": "Send a JSON body with a 'query' field."}]}, status=400)
        role = self.headers.get("X-Role", "")
        out = execute(body.get("query"), body.get("variables"), role=role)
        send_json(self, out)

    def do_GET(self):
        send_json(self, {"message": "POST a GraphQL query here. Send the role in the X-Role header."})
