"""Claude Code in a terminal works in the open Clip Fixer window. Claude Code starts this file and talks to it (MCP); it passes every call on to the running app.
Connect it once, with the folder Clip Fixer is in:   claude mcp add --scope user clip-fixer -- "<folder>\\runtime\\python.exe" "<folder>\\app\\connect.py\""""
import http.client, json, os, secrets, sys

import config, live

ME = secrets.token_urlsafe(12)   # this terminal session: which clip it has open


def tell(m):
    """One call to the app. Its port changes with every start, so it is read each time."""
    port, key = (open(os.path.join(config.DATA, f)).read() for f in ("port", "key"))
    c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=300)
    c.request("POST", f"/mcp/{key}.{ME}", json.dumps(m), {"Content-Type": "application/json"})
    r = c.getresponse()
    data = r.read()
    if r.status != 200:
        raise OSError(r.status)
    return json.loads(data)


def answer(m):
    say = lambda result: {"jsonrpc": "2.0", "id": m["id"], "result": result}
    method, p = m.get("method"), m.get("params") or {}
    if method == "initialize":   # these two also work while the app is closed, so a session can start first
        return say({"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "clip-fixer", "version": "1"}, "instructions": live.HELLO})
    if method == "tools/list":
        return say({"tools": live.TERMINAL})
    if method == "ping":
        return say({})
    if method != "tools/call":
        return {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "Unknown method"}}
    try:
        return tell(m)
    except TimeoutError:
        why = "Clip Fixer took too long to answer. Look at the clip before you do it again."
    except (OSError, ValueError, http.client.HTTPException):
        why = "Clip Fixer is not open, or it is an older version. Ask the user to close it and open it again from the Desktop or Start menu, then go on. Do not start it yourself."
    return say({"content": [{"type": "text", "text": why}], "isError": True})


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        if line.strip():
            m = json.loads(line)
            if "id" in m and "method" in m:
                print(json.dumps(answer(m)), flush=True)
