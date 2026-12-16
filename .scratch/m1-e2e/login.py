import json, sys, urllib.request, os
# Reads admin credentials from server .env without printing them; stores the session token privately.
env = {}
for line in open(sys.argv[1], encoding="utf-8"):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1); env[k] = v
body = json.dumps({"username": env["SPIRIT_ADMIN_USERNAME"], "password": env["SPIRIT_ADMIN_PASSWORD"]}).encode()
req = urllib.request.Request("http://127.0.0.1:8080/api/v1/auth/login", body, {"Content-Type": "application/json"})
res = json.load(urllib.request.urlopen(req))
os.umask(0o077)
open("admin.token", "w").write(res["token"])
print("login ok, keys:", sorted(res.keys()))
