"""Transmet une alerte Wazuh au workflow n8n.

Appelé par wazuh-integratord : custom-n8n <fichier_alerte> <jeton> <url> [...]
Seuls les champs utiles partent. Le jeton n'est jamais écrit dans les journaux.
"""
import json
import sys
import urllib.error
import urllib.request

DELAI_S = 10
LOG_MAX = 500


def reduire(alerte):
    """Garde uniquement ce dont le workflow a besoin."""
    regle = alerte["rule"]
    agent = alerte.get("agent", {})
    return {
        "id": alerte["id"],
        "timestamp": alerte["timestamp"],
        "rule": {
            "id": str(regle["id"]),
            "level": regle["level"],
            "description": regle.get("description", ""),
            "mitre": regle.get("mitre", {}).get("id", []),
        },
        "agent": {"id": agent.get("id", ""), "name": agent.get("name", "")},
        "srcip": alerte.get("data", {}).get("srcip", ""),
        "full_log": alerte.get("full_log", "")[:LOG_MAX],
    }


def envoyer(charge, jeton, url):
    requete = urllib.request.Request(
        url,
        data=json.dumps(charge).encode(),
        headers={"Content-Type": "application/json", "X-SOAR-Token": jeton},
        method="POST",
    )
    with urllib.request.urlopen(requete, timeout=DELAI_S) as reponse:
        return reponse.status


def main(args):
    if len(args) < 4:
        print("custom-n8n: arguments manquants", file=sys.stderr)
        return 2
    fichier, jeton, url = args[1:4]
    try:
        with open(fichier, encoding="utf-8") as f:
            charge = reduire(json.load(f))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"custom-n8n: alerte illisible ({type(e).__name__})", file=sys.stderr)
        return 3
    try:
        envoyer(charge, jeton, url)
    except urllib.error.HTTPError as e:
        print(f"custom-n8n: n8n a répondu {e.code}", file=sys.stderr)
        return 4
    except OSError as e:
        print(f"custom-n8n: n8n injoignable ({type(e).__name__})", file=sys.stderr)
        return 5
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
