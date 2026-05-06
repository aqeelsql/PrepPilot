import os


class SpeechServiceError(RuntimeError):
    pass


def bypass_proxy_for_hosts(hosts):
    for name in ("NO_PROXY", "no_proxy"):
        existing = [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]
        merged = existing[:]
        for host in hosts:
            if host not in merged:
                merged.append(host)
        os.environ[name] = ",".join(merged)


def bypass_proxy_for_deepgram():
    bypass_proxy_for_hosts({"api.deepgram.com", ".deepgram.com"})


def bypass_proxy_for_groq():
    bypass_proxy_for_hosts({"api.groq.com", ".groq.com"})
