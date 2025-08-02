import json
from datetime import datetime

TOKEN_FILE = "token_tracker.json"

def reset_tokens():
    with open(TOKEN_FILE, "w") as f:
        json.dump({"tokens_used": 0}, f)

if datetime.now().hour == 0:  # midnight
    reset_tokens()
