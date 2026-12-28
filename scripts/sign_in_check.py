"""Prove on a running stack that sign-in lets in an invited person and nobody else.

Usage: python3 scripts/sign_in_check.py <sign-in port> <API port> <mail port> <invited address>
"""

import json
import re
import sys
import time
import urllib.error
import urllib.request

AUTH, API, MAIL = (f"http://localhost:{port}" for port in sys.argv[1:4])
INVITED = sys.argv[4]
# Never through a proxy: everything here is on this machine.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(url, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    try:
        with OPENER.open(urllib.request.Request(url, data, headers), timeout=10) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def newest_code():
    for _ in range(40):
        _, inbox = call(f"{MAIL}/api/v1/search?query=to:{INVITED}")
        if inbox["messages"]:
            _, message = call(f"{MAIL}/api/v1/message/{inbox['messages'][0]['ID']}")
            return re.search(r"^\s*(\d{6,10})\s*$", message["Text"], re.MULTILINE)[1]
        time.sleep(0.5)
    sys.exit("no sign-in email arrived")


def expect(what, answer, status):
    if answer[0] != status:
        sys.exit(f"{what}: expected {status}, got {answer}")
    print(f"  {what}: {status}")
    return answer[1]


expect("uninvited address asks for a link", call(f"{AUTH}/otp", {"email": "no@example.com"}), 403)
expect("no token", call(f"{API}/account"), 401)
expect("invited address asks for a link", call(f"{AUTH}/otp", {"email": INVITED}), 200)
code = {"type": "email", "email": INVITED, "token": newest_code()}
session = expect("code from the email", call(f"{AUTH}/verify", code), 200)
account = expect("own account", call(f"{API}/account", token=session["access_token"]), 200)
if account["email"] != INVITED:
    sys.exit(f"wrong account: {account}")
