
import sys
import os

# Add the project root to the path
sys.path.append(os.getcwd())

import urllib.request
import json

try:
    req = urllib.request.Request("https://downstox.com/api/ipo/gmp", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode())

    # Print the first row to see what fields are available
    if data.get("rows") and len(data["rows"]) > 0:
        print(json.dumps(data["rows"][0], indent=2))
    else:
        print("No rows found")
except Exception as e:
    print(f"Error: {e}")
