"""Sends a problem report to the people who make the app, after the user has read it and pressed Send.

It goes to the relay in relay/, whose address is `reports` in version.json. The relay passes it on to a private channel, and only
the relay knows that channel's address.
"""
import http.client
import json
import logging
import urllib.error
import urllib.request

INSTEAD = " Copy the report and post it yourself, or save it as a file."


def send(address, version, what, who, details):
    if not address:
        raise ValueError("This copy can't send reports by itself." + INSTEAD)
    if not str(what).strip():
        raise ValueError("Write in a few words what happened first.")
    body = json.dumps({"what": str(what)[:2000], "who": str(who)[:100], "version": version, "details": str(details)},
                      ensure_ascii=False).encode("utf-8", "replace")
    request = urllib.request.Request(address, body, {"Content-Type": "application/json", "X-Stream-HQ": "1", "User-Agent": "StreamHQLite"})
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            if json.loads(reply.read(10_000)).get("ok") is True:
                return
            problem = "no ok"
    except urllib.error.HTTPError as error:
        problem = f"code {error.code}"
        if error.code == 429:
            raise ValueError("Too many reports were sent in the last hour." + INSTEAD) from None
    except (OSError, ValueError, AttributeError, http.client.HTTPException) as error:
        problem = type(error).__name__
    logging.info("Problem report not sent: %s", problem)
    raise ValueError("The report didn't get through." + INSTEAD)
