import copy
import socket
import tempfile
import unittest
from pathlib import Path

import segcheck as sc

T = 1000.0


def matrice():
    return {
        "hotes": {
            "a": {"segment": "A", "ip": "10.0.0.1"},
            "b": {"segment": "B", "ip": "10.0.0.2"},
        },
        "services": {"a": [22], "b": [80, 443]},
        "autorises": [{"source": "a", "cible": "b", "ports": [443], "motif": "test"}],
    }


def sonde(hote, essais=(), ports=(), gels=()):
    return {
        "hote": hote, "debut": T - 30, "fin": T + 30,
        "essais": [
            {"cible": c, "port": p, "t0": T, "t1": T + 3, "etat": e} for c, p, e in essais
        ],
        "temoins": [{"t": T + i / 2, "ports": list(ports)} for i in range(-60, 61)],
        "gels": list(gels),
    }


def statut(sondes, source, cible, port, marge=5):
    lignes = sc.analyser(matrice(), sondes, marge)
    return next(
        l["statut"] for l in lignes
        if (l["source"], l["cible"], l["port"]) == (source, cible, port)
    )


class Classement(unittest.TestCase):
    def sondes(self, etat_80=sc.EXPIRE, etat_443=sc.OUVERT, ports=(80, 443), **cible):
        return [
            sonde("a", [("b", 80, etat_80), ("b", 443, etat_443)], [22]),
            sonde("b", [("a", 22, sc.EXPIRE)], ports, **cible),
        ]

    def test_flux_autorise(self):
        self.assertEqual(statut(self.sondes(), "a", "b", 443), sc.AUTORISE)

    def test_bloque_si_le_service_est_confirme(self):
        self.assertEqual(statut(self.sondes(), "a", "b", 80), sc.BLOQUE)

    def test_expiration_sans_sonde_cible(self):
        self.assertEqual(statut(self.sondes()[:1], "a", "b", 80), sc.NON_CONCLUANT)

    def test_expiration_service_arrete(self):
        self.assertEqual(statut(self.sondes(ports=[443]), "a", "b", 80), sc.NON_CONCLUANT)

    def test_expiration_pendant_un_gel_de_la_cible(self):
        gel = [{"debut": T - 1, "fin": T + 5}]
        self.assertEqual(statut(self.sondes(gels=gel), "a", "b", 80), sc.NON_CONCLUANT)

    def test_expiration_pendant_un_gel_de_la_source(self):
        sondes = self.sondes()
        sondes[0]["gels"] = [{"debut": T, "fin": T + 2}]
        self.assertEqual(statut(sondes, "a", "b", 80), sc.NON_CONCLUANT)

    def test_expiration_si_la_source_est_isolee(self):
        self.assertEqual(statut(self.sondes(etat_443=sc.EXPIRE), "a", "b", 80), sc.NON_CONCLUANT)

    def test_connexion_entrante_prouve_le_reseau_de_la_source(self):
        # b n'a aucun flux sortant autorisé, mais a vient de s'y connecter.
        self.assertEqual(statut(self.sondes(), "b", "a", 22), sc.BLOQUE)

    def test_flux_interdit_ouvert(self):
        self.assertEqual(statut(self.sondes(etat_80=sc.OUVERT), "a", "b", 80), sc.INATTENDU)

    def test_flux_interdit_refuse(self):
        self.assertEqual(statut(self.sondes(etat_80=sc.REFUSE), "a", "b", 80), sc.INATTENDU)

    def test_flux_attendu_en_echec(self):
        self.assertEqual(statut(self.sondes(etat_443=sc.EXPIRE), "a", "b", 443), sc.INATTENDU)

    def test_flux_attendu_vers_service_arrete(self):
        sondes = self.sondes(etat_443=sc.REFUSE, ports=[80])
        self.assertEqual(statut(sondes, "a", "b", 443), sc.NON_CONCLUANT)

    def test_erreur_locale(self):
        self.assertEqual(statut(self.sondes(etat_80="erreur: x"), "a", "b", 80), sc.NON_CONCLUANT)

    def test_flux_non_teste(self):
        self.assertEqual(statut([], "a", "b", 443), sc.NON_CONCLUANT)

    def test_decalage_horloge(self):
        sondes = self.sondes()
        sc.decaler(sondes[1], -300)
        self.assertEqual(statut(copy.deepcopy(sondes), "a", "b", 80), sc.NON_CONCLUANT)
        sc.decaler(sondes[1], 300)
        self.assertEqual(statut(sondes, "a", "b", 80), sc.BLOQUE)


class Synthese(unittest.TestCase):
    def test_une_anomalie_domine(self):
        verdicts = [(sc.BLOQUE, ""), (sc.INATTENDU, "x"), (sc.NON_CONCLUANT, "")]
        self.assertEqual(sc.classer_flux(verdicts), (sc.INATTENDU, "x"))

    def test_essais_partiels_signales(self):
        obtenu = sc.classer_flux([(sc.NON_CONCLUANT, "gel"), (sc.BLOQUE, "ok"), (sc.BLOQUE, "ok")])
        self.assertEqual(obtenu, (sc.BLOQUE, "ok (2 essais concluants sur 3)"))

    def test_codes_retour(self):
        for statuts, code in (
            ([sc.AUTORISE, sc.BLOQUE], 0),
            ([sc.BLOQUE, sc.NON_CONCLUANT], 2),
            ([sc.NON_CONCLUANT, sc.INATTENDU], 1),
        ):
            self.assertEqual(sc.code_retour([{"statut": s} for s in statuts]), code)


class Matrice(unittest.TestCase):
    def charger(self, contenu):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier, "m.json")
            chemin.write_text(sc.json.dumps(contenu), encoding="utf-8")
            return sc.charger_matrice(chemin)

    def test_matrice_du_lab(self):
        m = sc.charger_matrice(sc.MATRICE)
        self.assertFalse(any(ok for _, _, ok in sc.flux_attendus(m, "server-monitoring")))
        kali = {(c, p) for c, p, ok in sc.flux_attendus(m, "kali-attacker") if ok}
        self.assertEqual(kali, {
            ("server-iam", 80), ("server-iam", 443),
            ("server-monitoring", 1514), ("server-monitoring", 1515),
        })

    def test_matrices_invalides(self):
        for champ, valeur in (("cible", "inconnu"), ("cible", "a"), ("ports", [81]), ("ports", [80, 80])):
            m = matrice()
            m["autorises"][0][champ] = valeur
            with self.subTest(champ=champ, valeur=valeur), self.assertRaises(ValueError):
                self.charger(m)


class Reseau(unittest.TestCase):
    def test_ecoute_et_connexion_locales(self):
        with socket.create_server(("127.0.0.1", 0)) as serveur:
            port = serveur.getsockname()[1]
            self.assertIn(port, sc.ports_en_ecoute("127.0.0.1"))
            self.assertEqual(sc.tester_tcp("127.0.0.1", port), sc.OUVERT)
        self.assertNotIn(port, sc.ports_en_ecoute("127.0.0.1"))
        self.assertEqual(sc.tester_tcp("127.0.0.1", port), sc.REFUSE)


if __name__ == "__main__":
    unittest.main()
