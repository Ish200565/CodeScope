import os

import httpx

r = httpx.get(
    "https://api.groq.com/openai/v1/models",
    headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
    timeout=20,
)
r.raise_for_status()
for model_id in sorted(m["id"] for m in r.json()["data"]):
    print(model_id)