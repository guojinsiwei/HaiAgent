"""RelayCore client on surf3. Each outbound request has a unique local receipt."""
import base64
import io
import http.client
import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = {"gpt": "gpt-6.1-sol", "gemini": "gemini-3-flash"}
ENDPOINT = "https://api-us.relaycore.cn"
_routes = ("provider-wz.sock", "provider-proxy.sock", None)
_last_route = 0


class RelayConnection(http.client.HTTPSConnection):
    def connect(self):
        global _last_route
        if self.host != "api-us.relaycore.cn" or self.port != 443:
            raise ValueError("Unexpected RelayCore destination")
        # Try the same verified provider directly and via the private forward.
        # connect() finishes before http.client sends any headers or request body.
        deadline = time.monotonic() + 110
        route = _last_route
        while True:
            raw = None
            try:
                if _routes[route]:
                    raw = socket.socket(socket.AF_UNIX)
                    raw.settimeout(5)
                    raw.connect(str(ROOT / "relay-network" / _routes[route]))
                else:
                    raw = socket.create_connection((self.host, self.port), timeout=5)
                raw.settimeout(5)
                self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
                self.sock.settimeout(self.timeout)
                _last_route = route
                return
            except (ssl.SSLEOFError, ConnectionError, socket.timeout, TimeoutError, FileNotFoundError, socket.gaierror):
                if raw is not None:
                    raw.close()
                if time.monotonic() >= deadline:
                    raise
                route = (route + 1) % len(_routes)
                time.sleep(1)
            except BaseException:
                if raw is not None:
                    raw.close()
                raise


class RelayHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(RelayConnection, req)


def request(family, path, data=None):
    key = (ROOT / "private" / family).read_text().strip()
    req = urllib.request.Request(ENDPOINT + path, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json",
        "User-Agent": "benchmark-client/1.0",
    }, data=json.dumps(data).encode() if data is not None else None)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), RelayHTTPS()).open(req, timeout=180) as response:
        if "text/event-stream" not in response.headers.get("Content-Type",""):
            return json.load(response)
        gemini_parts=[]
        final={}
        for line in response:
            if line.startswith(b"data:"):
                frame=line[5:].strip()
                if frame and frame!=b"[DONE]":
                    event=json.loads(frame)
                    if "candidates" in event:
                        candidate=event["candidates"][0]
                        gemini_parts.extend(candidate.get("content",{}).get("parts",[]))
                        final.update(event)
                        if candidate.get("finishReason")=="STOP":
                            content = dict(candidate.get("content", {}), parts=gemini_parts)
                            final["candidates"] = [dict(candidate, content=content)]
                            return final
                    if event.get("type")=="response.completed":
                        return event["response"]
                    if event.get("type") in ("error","response.failed","response.incomplete"):
                        raise RuntimeError("Provider stream ended with "+event["type"])
        raise RuntimeError("Provider stream ended before completion")


def complete(family, role, payload, out):
    model = MODELS[family]
    out.mkdir(parents=True, exist_ok=True)
    ident = uuid.uuid4().hex
    receipt = out / (ident + ".json")
    row = dict(role=role, model=model, started=time.time(), state="sent")
    receipt.write_text(json.dumps(row))
    try:
        if family == "gpt":
            messages = []
            for msg in payload["messages"]:
                items = msg["content"]
                if isinstance(items, list):
                    blocks = []
                    for part in items:
                        if part["type"] == "image_url":
                            blocks.append(dict(type="input_image", image_url=part["image_url"]["url"]))
                        elif part["type"] == "text" and part["text"]:
                            blocks.append(dict(type="output_text" if msg["role"] == "assistant" else "input_text", text=part["text"]))
                        elif part["type"] == "text":
                            continue
                        else:
                            raise ValueError("Unsupported message content")
                    items = blocks
                    if all(p["type"] in ("input_text","output_text") for p in blocks):
                        items = "\n".join(p["text"] for p in blocks)
                messages.append(dict(role=msg["role"], content=items))
            data = request(family, "/v1/responses", dict(model=model, input=messages, store=False,stream=False))
            text = "".join(p["text"] for item in data.get("output", [])
                           for p in item.get("content", []) if p["type"] == "output_text")
            if data.get("status") != "completed":
                raise RuntimeError("Incomplete provider response")
        else:
            contents = []
            system_parts = []
            for msg in payload["messages"]:
                content = msg["content"]
                if isinstance(content,str):
                    content = [{"type":"text","text":content}]
                parts = []
                for item in content:
                    if item["type"] == "text":
                        if item["text"]:
                            parts.append({"text":item["text"]})
                    elif item["type"] == "image_url":
                        prefix, encoded = item["image_url"]["url"].split(",",1)
                        if not prefix.startswith("data:image/") or not prefix.endswith(";base64"):
                            raise ValueError("Expected inline screenshot")
                        parts.append({"inlineData":{"mimeType":prefix[5:-7],"data":encoded}})
                    else:
                        raise ValueError("Unsupported message content")
                if msg["role"] == "system":
                    system_parts.extend(parts)
                elif parts:
                    contents.append({"role":"model" if msg["role"]=="assistant" else "user","parts":parts})
            body = {"contents":contents}
            if system_parts:
                body["systemInstruction"] = {"parts":system_parts}
            data = request(family, "/v1beta/models/"+model+":generateContent",body)
            if data["candidates"][0].get("finishReason") != "STOP":
                raise RuntimeError("Incomplete Gemini completion")
            text = "".join(p.get("text","") for p in data["candidates"][0]["content"]["parts"] if not p.get("thought"))
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("Empty model output")
        row.update(state="responded", returned_model=data.get("model",data.get("modelVersion")), usage=data.get("usage",data.get("usageMetadata")), response_id=data.get("id",data.get("responseId")))
        return text
    except urllib.error.HTTPError as err:
        body = err.read(3000).decode(errors="replace")
        import re
        body = re.sub(r"(sk-|Bearer )[A-Za-z0-9_-]+", "[redacted]", body)
        row.update(state="http_error", status=err.code, detail=body[:500])
        raise RuntimeError(f"Provider HTTP {err.code}: {body[:300]}") from None
    except Exception as err:
        row.update(state="unresolved", error=type(err).__name__)
        raise
    finally:
        tmp = receipt.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(row, ended=time.time())))
        tmp.replace(receipt)


if __name__ == "__main__":
    from PIL import Image
    family = sys.argv[1]
    img = io.BytesIO()
    Image.new("RGB", (96, 96), "red").save(img, "PNG")
    uri = "data:image/png;base64," + base64.b64encode(img.getvalue()).decode()
    message = {"role": "user", "content": [
        {"type": "text", "text": "What color fills the image? Reply with one English word."},
        {"type": "image_url", "image_url": {"url": uri}},
    ]}
    print(complete(family, "image_preflight", {"messages": [message]}, ROOT/"preflight"/family))
