#!/usr/bin/env python3
"""Validation de la segmentation à partir d'une matrice de flux attendus.

Le script s'exécute sur chaque VM, car un segment se teste de l'intérieur :

    segcheck.py sonder --hote server-db --duree 120 -o server-db.json
    segcheck.py rapport server-iam.json server-db.json ...

« sonder » fait deux choses en parallèle pendant toute la durée demandée :
  - il vérifie que les services locaux sont en écoute (témoin), sans s'y
    connecter, et il note les moments où la VM s'est figée ;
  - il tente les connexions TCP vers les autres hôtes.

« rapport » croise les fichiers. Un délai dépassé n'est jamais une preuve de
blocage à lui seul : il faut que la cible ait confirmé, au même moment, que son
service était en écoute, et que le réseau de la source fonctionnait.

Les fichiers sont comparés par l'heure : --decalage corrige l'horloge d'une VM.
"""

import argparse
import json
import socket
import struct
import sys
import threading
import time
from pathlib import Path

AUTORISE = "AUTORISÉ"
BLOQUE = "BLOQUÉ"
INATTENDU = "INATTENDU"
NON_CONCLUANT = "NON CONCLUANT"

OUVERT, REFUSE, EXPIRE, ERREUR = "ouvert", "refuse", "expire", "erreur"

MATRICE = Path(__file__).with_name("matrice.json")
DELAI = 3.0
PERIODE_TEMOIN = 0.5
SEUIL_GEL = 1.5
PASSES = 3


def charger_matrice(chemin):
    matrice = json.loads(Path(chemin).read_text(encoding="utf-8"))
    hotes = matrice["hotes"]
    vus = set()
    for flux in matrice["autorises"]:
        source, cible = flux["source"], flux["cible"]
        if source not in hotes or cible not in hotes or source == cible:
            raise ValueError(f"flux invalide : {source} -> {cible}")
        for port in flux["ports"]:
            if port not in matrice["services"][cible]:
                raise ValueError(f"port {port} absent des services de {cible}")
            if (source, cible, port) in vus:
                raise ValueError(f"flux en double : {source} -> {cible}:{port}")
            vus.add((source, cible, port))
    return matrice


def flux_attendus(matrice, source):
    """Tous les flux partant de source : (cible, port, autorisé ?)."""
    permis = {
        (f["cible"], port)
        for f in matrice["autorises"]
        if f["source"] == source
        for port in f["ports"]
    }
    return [
        (cible, port, (cible, port) in permis)
        for cible, ports in matrice["services"].items()
        if cible != source
        for port in ports
    ]


def tester_tcp(ip, port, delai=DELAI):
    try:
        with socket.create_connection((ip, port), timeout=delai):
            return OUVERT
    except ConnectionRefusedError:
        return REFUSE
    except TimeoutError:
        return EXPIRE
    except OSError as erreur:
        return f"{ERREUR}: {erreur.strerror or erreur}"


def possede_ip(ip):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((ip, 0))
        except OSError:
            return False
    return True


def ports_en_ecoute(ip, tables=("/proc/net/tcp", "/proc/net/tcp6")):
    """Ports TCP en écoute sur cette adresse IPv4, lus dans le noyau."""
    locale = f"{struct.unpack('=I', socket.inet_aton(ip))[0]:08X}"
    adresses = {locale, "0" * 8, "0" * 32}
    ports = set()
    for table in tables:
        try:
            lignes = Path(table).read_text(encoding="ascii").splitlines()[1:]
        except FileNotFoundError:  # IPv6 désactivé
            continue
        for ligne in lignes:
            champs = ligne.split()
            adresse, port = champs[1].split(":")
            if champs[3] == "0A" and adresse in adresses:
                ports.add(int(port, 16))
    return ports


def sonder(matrice, hote, duree):
    ip_locale = matrice["hotes"][hote]["ip"]
    services = matrice["services"][hote]
    temoins, gels, essais = [], [], []
    fin = threading.Event()

    def surveiller():
        precedent = time.time()
        while not fin.is_set():
            maintenant = time.time()
            if abs(maintenant - precedent) > SEUIL_GEL:
                gels.append({"debut": min(precedent, maintenant), "fin": max(precedent, maintenant)})
            precedent = maintenant
            actifs = ports_en_ecoute(ip_locale)
            temoins.append({"t": maintenant, "ports": sorted(actifs & set(services))})
            fin.wait(PERIODE_TEMOIN)

    fil = threading.Thread(target=surveiller, daemon=True)
    debut = time.time()
    fil.start()
    # Passes réparties sur la durée : une seule pourrait coïncider avec un gel.
    for numero in range(PASSES):
        time.sleep(max(0, debut + duree * (numero + 0.5) / PASSES - time.time()))
        essais.extend(une_passe(matrice, hote))
    time.sleep(max(0, debut + duree - time.time()))
    fin.set()
    fil.join()
    return {
        "hote": hote, "debut": debut, "fin": time.time(),
        "essais": essais, "temoins": temoins, "gels": gels,
    }


def une_passe(matrice, hote):
    resultats = []
    verrou = threading.Lock()

    def essai(cible, port):
        t0 = time.time()
        etat = tester_tcp(matrice["hotes"][cible]["ip"], port)
        with verrou:
            resultats.append(
                {"cible": cible, "port": port, "t0": t0, "t1": time.time(), "etat": etat}
            )

    fils = [
        threading.Thread(target=essai, args=(cible, port))
        for cible, port, _ in flux_attendus(matrice, hote)
    ]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join()
    return resultats


def service_confirme(sonde_cible, port, t0, t1, marge):
    """Le service était-il en écoute avant, pendant et après l'essai ?"""
    points = [p for p in sonde_cible["temoins"] if t0 - marge <= p["t"] <= t1 + marge]
    encadre = any(p["t"] <= t0 for p in points) and any(p["t"] >= t1 for p in points)
    return encadre and all(port in p["ports"] for p in points)


def gel_pendant(sonde, t0, t1, marge):
    return any(g["debut"] <= t1 + marge and g["fin"] >= t0 - marge for g in sonde["gels"])


def source_connectee(source, sondes, t0, t1, marge):
    """La source a-t-elle échangé avec une autre machine au même moment ?

    Une connexion entrante compte aussi : MONITORING n'a aucun flux sortant.
    """
    def proche(e):
        return e["t0"] <= t1 + marge and e["t1"] >= t0 - marge

    sortant = any(
        proche(e) and e["etat"] in (OUVERT, REFUSE) for e in sondes[source]["essais"]
    )
    entrant = any(
        proche(e) and e["cible"] == source and e["etat"] == OUVERT
        for sonde in sondes.values() for e in sonde["essais"]
    )
    return sortant or entrant


def classer_essai(essai, autorise, source, sondes, marge):
    sonde_cible = sondes.get(essai["cible"])
    etat, t0, t1 = essai["etat"], essai["t0"], essai["t1"]
    if etat == OUVERT:
        if autorise:
            return AUTORISE, "connexion établie"
        return INATTENDU, "connexion établie sur un flux interdit"
    if etat == REFUSE and not autorise:
        return INATTENDU, "refus explicite : la cible ou le pare-feu a répondu"
    if gel_pendant(sondes[source], t0, t1, marge):
        return NON_CONCLUANT, "la source s'est figée pendant l'essai"
    if sonde_cible is None:
        return NON_CONCLUANT, "aucune sonde sur la cible"
    if gel_pendant(sonde_cible, t0, t1, marge):
        return NON_CONCLUANT, "la cible s'est figée pendant l'essai"
    if not service_confirme(sonde_cible, essai["port"], t0, t1, marge):
        return NON_CONCLUANT, "service non confirmé sur la cible"
    if etat.startswith(ERREUR):
        return NON_CONCLUANT, etat
    if autorise:
        return INATTENDU, f"flux attendu en échec ({etat}) alors que le service est en écoute"
    if not source_connectee(source, sondes, t0, t1, marge):
        return NON_CONCLUANT, "réseau de la source non confirmé"
    return BLOQUE, "aucune réponse, service en écoute confirmé sur la cible"


def classer_flux(verdicts):
    """Résume les essais d'un flux. Une seule anomalie suffit à le signaler."""
    for verdict in verdicts:
        if verdict[0] == INATTENDU:
            return verdict
    concluants = [v for v in verdicts if v[0] != NON_CONCLUANT]
    if not concluants:
        return verdicts[0]
    statut, raison = concluants[0]
    if len(concluants) < len(verdicts):
        raison += f" ({len(concluants)} essais concluants sur {len(verdicts)})"
    return statut, raison


def analyser(matrice, sondes, marge):
    par_hote = {}
    for sonde in sondes:
        if sonde["hote"] in par_hote:
            raise ValueError(f"deux sondes pour {sonde['hote']}")
        par_hote[sonde["hote"]] = sonde
    lignes = []
    for source in matrice["hotes"]:
        sonde = par_hote.get(source)
        for cible, port, autorise in flux_attendus(matrice, source):
            essais = [
                e for e in (sonde["essais"] if sonde else [])
                if e["cible"] == cible and e["port"] == port
            ]
            if essais:
                statut, raison = classer_flux([
                    classer_essai(e, autorise, source, par_hote, marge)
                    for e in essais
                ])
            else:
                statut, raison = NON_CONCLUANT, "flux non testé"
            lignes.append({
                "source": source, "cible": cible, "port": port,
                "attendu": "autorisé" if autorise else "interdit",
                "statut": statut, "raison": raison,
            })
    return lignes


def decaler(sonde, secondes):
    """Ajoute un décalage à toutes les heures d'une sonde."""
    for cle in ("debut", "fin"):
        sonde[cle] += secondes
    for liste, cles in (("essais", ("t0", "t1")), ("temoins", ("t",)), ("gels", ("debut", "fin"))):
        for element in sonde[liste]:
            for cle in cles:
                element[cle] += secondes


def lire_decalage(texte):
    hote, _, secondes = texte.partition("=")
    return hote, float(secondes)


def rapport_markdown(matrice, lignes):
    sortie = ["| Source | Cible | Port | Attendu | Résultat | Détail |", "|---|---|---|---|---|---|"]
    for l in lignes:
        segments = [matrice["hotes"][l[c]]["segment"] for c in ("source", "cible")]
        sortie.append(
            f"| {segments[0]} | {segments[1]} | {l['port']} | {l['attendu']} "
            f"| {l['statut']} | {l['raison']} |"
        )
    totaux = [
        f"{statut} : {sum(l['statut'] == statut for l in lignes)}"
        for statut in (AUTORISE, BLOQUE, INATTENDU, NON_CONCLUANT)
    ]
    return "\n".join(sortie + ["", " · ".join(totaux)])


def code_retour(lignes):
    statuts = {l["statut"] for l in lignes}
    if INATTENDU in statuts:
        return 1
    return 2 if NON_CONCLUANT in statuts else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--matrice", default=MATRICE)
    actions = parser.add_subparsers(dest="action", required=True)
    p = actions.add_parser("sonder", help="tester les flux depuis cette VM")
    p.add_argument("--hote", required=True)
    p.add_argument("--duree", type=float, default=120, help="en secondes (défaut : 120)")
    p.add_argument("-o", "--sortie", required=True)
    r = actions.add_parser("rapport", help="croiser les fichiers des VMs")
    r.add_argument("sondes", nargs="+")
    r.add_argument("--marge", type=float, default=5, help="tolérance d'horloge, en secondes (défaut : 5)")
    r.add_argument("--decalage", type=lire_decalage, action="append", default=[],
                   metavar="HOTE=SECONDES", help="secondes à ajouter à l'horloge d'une VM")
    args = parser.parse_args(argv)
    matrice = charger_matrice(args.matrice)

    if args.action == "sonder":
        if args.hote not in matrice["hotes"]:
            parser.error(f"hôte inconnu : {args.hote}")
        if args.duree < 30:
            parser.error("--duree doit être d'au moins 30 secondes")
        if not possede_ip(matrice["hotes"][args.hote]["ip"]):
            parser.error(f"cette machine n'a pas l'adresse de {args.hote}")
        sonde = sonder(matrice, args.hote, args.duree)
        Path(args.sortie).write_text(json.dumps(sonde, indent=1), encoding="utf-8")
        print(f"{len(sonde['essais'])} essais enregistrés dans {args.sortie}")
        return 0

    sondes = [json.loads(Path(f).read_text(encoding="utf-8")) for f in args.sondes]
    decalages = dict(args.decalage)
    inconnus = set(decalages) - {s["hote"] for s in sondes}
    if inconnus:
        parser.error(f"--decalage sans sonde : {', '.join(sorted(inconnus))}")
    for sonde in sondes:
        decaler(sonde, decalages.get(sonde["hote"], 0.0))
    lignes = analyser(matrice, sondes, args.marge)
    print(rapport_markdown(matrice, lignes))
    return code_retour(lignes)


if __name__ == "__main__":
    sys.exit(main())
