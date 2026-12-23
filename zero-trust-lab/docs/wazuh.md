# Déploiement Wazuh

- Version 4.14.9, single-node Docker, Debian 13 sans bureau, 6 Go de RAM.
- Prérequis noyau : `vm.max_map_count=262144`.
- Certificats générés avec l'outil officiel ; **mots de passe par défaut modifiés** pour `admin` (indexer), `kibanaserver` (dashboard) et `wazuh-wui` (API) — valeurs non publiées.
- **Comptes de démonstration supprimés** (23/12/2026) : `kibanaro`, `logstash`, `readall` et `snapshotrestore` acceptaient encore leur mot de passe par défaut, identique à leur nom. Après suppression, les quatre connexions sont refusées (`401`), sans redémarrage des conteneurs.
- Agents : server-iam (001), server-nextcloud (002), server-db (003), kali-attacker (004).
- Fichier de déploiement : [docker-compose.yml](../docker-compose/wazuh/docker-compose.yml). Étapes et vérifications : [reproductibilité](reproductibilite.md).

## Flux réseau

Les agents ouvrent des connexions sortantes vers 10.10.6.10 (TCP 1514 événements, 1515 enrôlement). Aucune règle sur OPT5 : par défaut, tout est refusé depuis MONITORING.

## Alertes réelles pendant le rejeu d'attaque

Le rejeu du 23/12/2026 a confirmé ce que Wazuh détecte : une attaque **bloquée par OPNsense** ne génère aucune alerte côté serveur (les paquets n'atteignent aucun agent), tandis qu'une requête qui **atteint un service supervisé** est détectée. En rejouant T15, Apache a refusé la requête de Kali et Wazuh a levé l'alerte 30305 (niveau 5) avec l'adresse réelle `10.10.5.50`. Détail et captures : [T18](tests.md).

## Limites

Le flux de vulnérabilités ne peut pas se mettre à jour (pas d'accès sortant). L'intégration syslog OPNsense n'a volontairement pas été faite (optionnelle).
