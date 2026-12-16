import json, urllib.request, os, secrets
B = "http://127.0.0.1:8080"
def call(method, path, body=None, token_file="admin.token"):
    req = urllib.request.Request(B + path, json.dumps(body).encode() if body is not None else None, method=method,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + open(token_file).read()})
    try:
        return json.load(urllib.request.urlopen(req))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path} -> {e.code} {e.read().decode()[:300]}")
p = call("POST", "/api/v1/admin/providers", {"code": "kimi", "name": "Kimi（月之暗面）", "apiBackend": "chat_completions",
    "authScheme": "bearer", "upstreamBaseUrl": "https://api.moonshot.cn/v1", "apiKey": open("kimi.key").read().strip(), "enabled": True})
print("provider", p["id"], p["hasApiKey"])
m = call("POST", "/api/v1/admin/models", {"providerId": p["id"], "modelId": "kimi-k3.1-pro", "displayName": "Kimi K3.1 Pro",
    "contextWindow": 1048576, "maxTokens": 32768, "reasoning": True, "inputTypes": ["text"], "enabled": True, "sortOrder": 0})
print("model", m["id"])
pk = call("POST", "/api/v1/admin/expert-packages/scan")
print("packages", [(x["id"], x["code"], x["leadAgent"], len(x["members"]), len(x["scripts"])) for x in pk])
os.umask(0o077)
pw = secrets.token_urlsafe(18); open("qa.pw", "w").write(pw)
u = call("POST", "/api/v1/admin/users", {"username": "qa_e2e", "password": pw, "displayName": "qa_端到端测试", "roles": ["REVIEWER"]})
print("user", u["id"])
pr = call("POST", "/api/v1/admin/projects", {"code": "qa_e2e", "name": "qa_e2e_赫瑞精密陶瓷部件项目", "constructionUnit": "杭州赫瑞",
    "location": "杭州", "projectType": "工业项目", "status": "ACTIVE", "ownerUserId": u["id"]})
print("project", pr["id"])
print(call("PUT", f"/api/v1/admin/projects/{pr['id']}/members", {"members": [{"userId": u["id"], "accessRole": "OWNER"}]}).get("members"))
json.dump({"provider": p["id"], "model": m["id"], "package": pk[0]["id"], "user": u["id"], "project": pr["id"]}, open("ids.json", "w"))
