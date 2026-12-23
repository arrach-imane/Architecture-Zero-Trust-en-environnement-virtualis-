# Tests de validation

Chaque test suit le même format : **action → résultat attendu → résultat observé → interprétation**. Les sorties ci-dessous sont celles relevées dans le lab.

## 1. Segmentation et isolation

### T1 — Le port 8080 de Keycloak n'est plus joignable

Depuis Client-Debian (MGMT). Le port d'administration directe a été retiré du compose : Traefik est l'unique point d'entrée.

```console
debian-user@client-debian:~$ nc -zv -w3 10.10.2.10 8080
whoami.zerotrust.lab [10.10.2.10] 8080 (http-alt) : Connection timed out
```

![T1](screenshots/03-keycloak-port-8080-timeout.png)

**Interprétation** : `timed out` (et non `refused`) indique que le paquet est abandonné par le pare-feu, sans réponse.

### T2 — Nextcloud refuse l'accès par adresse IP (depuis IAM)

Depuis Server-IAM, requête vers Nextcloud par son IP puis avec le nom de domaine :

```console
$ curl -s -o /dev/null -w "%{http_code}\n" --max-time 15 http://10.10.3.30/
400
$ curl -s -o /dev/null -w "%{http_code}\n" --max-time 15 -H "Host: nextcloud.zerotrust.lab" http://10.10.3.30/
302
```

![T2 : 400](screenshots/04-nextcloud-ip-bypass-http-400.png)
![T2 : 302](screenshots/05-nextcloud-via-traefik-302.png)

**Interprétation** : l'accès par IP est rejeté (`400`, domaine non fiable). **Ce test ne prouve rien à lui seul** : il est valable depuis IAM, qui est le chemin légitime. Le test T10 montre que ce n'était pas suffisant depuis le segment ATTACKER.

### T3 — Flux Traefik → Nextcloud

```console
$ nc -zv -w4 10.10.3.30 80
(UNKNOWN) [10.10.3.30] 80 (http) open
$ nc -zv -w4 10.10.3.30 443
(UNKNOWN) [10.10.3.30] 443 (https) : Connection refused
```

**Interprétation** : seul HTTP/80 est exposé par Nextcloud vers IAM ; le TLS est terminé par Traefik.

### T4 — Isolation du segment MONITORING (test négatif)

Depuis Server-Monitoring, connexions sortantes vers IAM et APPS (SSH, TCP) : **toutes expirent**. Le flux Wazuh est strictement unidirectionnel (agents → manager).

**Incident révélé par ce test** : une règle `any→any` TCP non documentée et non journalisée sur OPT5 permettait à MONITORING d'atteindre IAM/APPS en SSH. Désactivée, testée (tous les tests sortants expirent), puis supprimée.

**Leçon** : un audit visuel des règles ne remplace pas un test négatif exécuté.

## 2. Authentification

| Test | Action | Attendu | Observé |
|---|---|---|---|
| T5 Sans session | `curl -I https://whoami.zerotrust.lab` | Redirection vers Authelia | `302` vers `auth.zerotrust.lab` ; `401` visibles dans les logs Traefik côté forward-auth |
| T6 MFA | Connexion Authelia | Mot de passe puis TOTP exigés | Code à usage unique demandé après le mot de passe |
| T7 Chaîne SSO | Accès à Nextcloud après Authelia | Redirection Keycloak puis tableau de bord | Tableau de bord Nextcloud affiché (utilisateur `Test User`) |
| T8 URI de redirection | Redirect URI non enregistrée | Rejet Keycloak | `Invalid parameter: redirect_uri` |

![T7 : SSO](screenshots/01-nextcloud-dashboard-sso.png)
![T8 : URI exactes](screenshots/02-keycloak-redirect-uris.png)

## 3. Supervision

| Test | Attendu | Observé |
|---|---|---|
| T9 Agents Wazuh | 4 agents enregistrés | 001 server-iam, 002 server-nextcloud, 003 server-db, 004 kali-attacker |

![T9 : dashboard Wazuh, 4 agents](screenshots/Screenshot%202026-11-21%20152911.png)

*(server-iam et kali-attacker actifs au moment de la capture ; server-nextcloud et server-db déconnectés car leurs VM étaient éteintes — cela ne remet pas en cause l'enregistrement des 4 agents.)*

## 4. Rejeu de la Phase A depuis Kali (Step 12)

### T10 — Faille trouvée au rejeu, puis corrigée : contournement d'Authelia depuis ATTACKER

**Premier scan (avant correction)** depuis Kali (10.10.5.50) :

```console
$ nmap -sV -Pn --top-ports 1000 --max-retries 1 -oN a1-scan.txt 10.10.2.10 10.10.3.30 10.10.4.20
10.10.2.10  : 80/tcp open, 443/tcp open (Traefik)
10.10.3.30  : 80/tcp open  http  Apache httpd 2.4.68 (Debian) ; 443/tcp closed
10.10.4.20  : 80/tcp closed, 443/tcp closed
```

- Nextcloud (APPS) était joignable directement sur le port 80, **sans passer par Traefik ni Authelia**.
- La DB répondait `closed` (et non `filtered`) : les paquets traversaient le pare-feu.

Impact mesuré depuis Kali :

```console
$ curl -4 -m8 -s -H "Host: nextcloud.zerotrust.lab" http://10.10.3.30/status.php
{"installed":true,"maintenance":false,"needsDbUpgrade":false,"version":"35.0.1.1","versionstring":"35.0.1", ...}
$ curl -4 -m8 -s -o /dev/null -w "%{http_code}\n" -H "Host: nextcloud.zerotrust.lab" http://10.10.3.30/index.php/login
200
```

- Fuite de la version exacte de Nextcloud, sans authentification.
- Page de connexion servie directement : la couche Authelia (MFA) était contournée depuis ce segment. Keycloak restait une seconde barrière.
- Gravité : **moyenne**.

**Cause racine** : deux règles d'OPT4, `Attacker -> Internet http` et `https`, avaient pour destination `*`. Prévues pour l'accès Internet, elles couvraient aussi tous les segments internes.

**Correction** (OPNsense, OPT4) :

1. Alias `RFC1918` (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`).
2. Nouvelle règle, placée en premier : `OPT4 network` → `10.10.2.10`, ports 80/443 (Traefik uniquement).
3. Les deux règles « Internet » passent en destination inversée (`!RFC1918`) : Internet oui, réseaux privés non.

**Après correction** :

```console
$ curl -4 -m8 -s -o /dev/null -w "%{http_code}\n" -H "Host: nextcloud.zerotrust.lab" http://10.10.3.30/status.php
000
$ nmap -sV -Pn --max-retries 1 -oN a1-scan-apres.txt 10.10.2.10 10.10.3.30 10.10.4.20
10.10.2.10 : 80/tcp open, 443/tcp open
10.10.3.30 : 1000 ports filtered
10.10.4.20 : 1000 ports filtered
```

Non-régression : accès Internet de Kali conservé (`HTTP/2 200` sur un site public) ; Client-Debian atteint toujours Nextcloud par Authelia puis Keycloak.

**Leçon** : un test fait depuis le chemin légitime (T2, depuis IAM) ne prouve pas l'absence de chemin illicite. Seul le rejeu depuis le segment ATTACKER l'a révélé.

### T11 — Services internes depuis ATTACKER (après correction)

```console
$ nc -zv -w3 10.10.3.30 22   -> Connection timed out
$ nc -zv -w3 10.10.4.20 3306 -> Connection timed out
$ nc -zv -w3 10.10.1.50 22   -> Connection timed out
$ nc -zv -w3 10.10.6.10 22   -> Connection timed out
```

**Interprétation** : SSH vers APPS, base de données, poste d'administration et supervision sont tous inaccessibles depuis ATTACKER.

### T12 — Seul chemin autorisé vers Traefik, sans contenu applicatif

```console
$ curl -4 -kI https://10.10.2.10
HTTP/2 404
content-type: text/plain; charset=utf-8
```

**Interprétation** : accédé par IP, Traefik ne trouve aucune route (`404`) et ne sert aucun contenu applicatif. Les services ne sont joignables que par leur nom de domaine, derrière Authelia.

### T13 — Force brute SSH rejouée (Hydra) : échec immédiat

En Phase A (réseau plat, Step 4), la même attaque avait réussi en moins de 2 minutes contre le compte de test `nextcloud-user`. Rejouée depuis Kali contre la Phase B, après la correction du T10 :

```console
$ hydra -l nextcloud-user -P imane_fast.txt -t 4 -f ssh://10.10.3.30
Hydra v9.6 (c) 2023 by van Hauser/THC & David Maciejak
[DATA] max 4 tasks per 1 server, overall 4 tasks, 22 login tries (l:1/p:22), ~6 tries per task
[DATA] attacking ssh://10.10.3.30:22/
[ERROR] could not connect to ssh://10.10.3.30:22 - Timeout connecting to 10.10.3.30
```

**Interprétation** : Hydra échoue dès l'étape de connexion, avant même de tester le premier mot de passe de la liste. Le port SSH étant inaccessible depuis ATTACKER (T11), l'attaque ne peut pas même démarrer — contrairement à la Phase A, où le mot de passe faible était trouvé en 2 minutes.

## 5. Validation finale : audit complet des règles OPNsense (Step 13)

### T14 — Moindre privilège sur toutes les interfaces

Le rejeu de la Phase A (T10) a révélé une règle trop large sur une seule interface (OPT4). Plutôt que de considérer le problème résolu, un audit a été mené sur **toutes** les interfaces du pare-feu, pour vérifier qu'aucune autre règle n'avait le même défaut (destination `*` trop permissive).

**Résultat de l'audit** :

| Interface | État avant audit | Action |
|---|---|---|
| LAN (MGMT) | 2 règles `MGMT -> Any SSH/HTTPS (admin)`, destination `*` : Client-Debian pouvait atteindre **n'importe quelle machine** en SSH/HTTPS, y compris en contournant Authelia | Corrigé |
| OPT1 (IAM) | Règles « Web/Web S », destination `*` : portée Internet non restreinte | Corrigé |
| OPT2 (APPS) | Règles « Internet HTTP/HTTPS », destination `*` : même défaut | Corrigé |
| OPT3 (DB) | Aucune règle sortante superflue | Conforme, rien changé |
| OPT4 (ATTACKER) | Déjà corrigé au T10 | — |
| OPT5 (MONITORING) | Aucune règle définie | Conforme, rien changé |
| WAN | Aucune règle définie | Conforme (lab non exposé) |

**Le plus significatif : MGMT.** Le segment présenté comme le point de confiance le plus élevé du lab avait en réalité le moins de restrictions : une règle `destination *` laissait Client-Debian ouvrir une session SSH directe vers Nextcloud, la base de données ou Monitoring, **sans jamais passer par Traefik ni Authelia**. Un vrai modèle bastion authentifie et journalise chaque session individuellement ; une règle réseau large héritée du Step 6 n'en est pas un.

**Correction appliquée, même méthode partout** : un alias des cibles légitimes (`HOTES_ADMINISTRES` pour MGMT : les 4 serveurs administrés) ou des exceptions de flux internes nécessaires (IAM → APPS sur le port 80 pour le reverse proxy ; APPS → IAM sur le port 443 pour la validation OIDC côté serveur), placées **avant** une règle Internet inversée sur l'alias `RFC1918` (accès web externe autorisé, réseaux privés refusés).

**Tests de non-régression, après chaque correction** :

```console
# MGMT : administration préservée, périmètre restreint
ssh nextcloud-user@10.10.3.30          -> connexion réussie (dans l'alias)
nc -zv -w3 10.10.5.50 22               -> timeout (Kali, hors alias)
curl -4 -m8 -sI https://nextcloud.zerotrust.lab  -> 302 vers Authelia (Traefik, dans l'alias)
curl -4 -m8 -sI https://www.wikipedia.org        -> HTTP/2 200 (Internet préservé)

# OPT1/OPT2 : SSO complet rejoué de bout en bout après correction
# Authelia -> Keycloak (test.user) -> tableau de bord Nextcloud : succès
nc -zv -w3 10.10.3.30 80                -> open (proxy Traefik -> Nextcloud préservé)
curl -4 -m8 -sI http://example.com       -> 200 OK (Internet depuis IAM et APPS préservé)
nc -zv -w3 10.10.4.20 80 (depuis IAM)    -> timeout (DB hors périmètre IAM)
nc -zv -w3 10.10.1.50 80 (depuis APPS)   -> timeout (MGMT hors périmètre APPS)
```

**Deux fausses alertes rencontrées pendant l'audit, documentées pour la méthode** : un premier test MGMT a semblé échouer (timeout vers Nextcloud) — cause réelle : Server-DB et Server-IAM étaient simplement éteints, pas une erreur de règle. Un test Internet depuis APPS a aussi semblé échouer sur un nom de domaine précis (`neverssl.com`, code 28) alors qu'une IP publique directe (`1.1.1.1`) répondait sans problème — un deuxième essai a confirmé que c'était transitoire (DNS), pas une régression. **Leçon** : vérifier l'état des VMs et reproduire un test ambigu avant de conclure à une faille.

### T15 — Défense en profondeur Apache (`Require ip`) : vérifiée en recréant la faille du T10

L'amélioration notée en T10 — restreindre Apache sur Server-Nextcloud aux seules requêtes venant de Traefik — a été appliquée :

```apache
# /etc/apache2/sites-available/nextcloud.conf
<Directory /var/www/nextcloud>
    Require ip 10.10.2.10
    AllowOverride All
    Options FollowSymLinks MultiViews
</Directory>
```

En fonctionnement normal, cette règle est redondante avec le pare-feu : seul `10.10.2.10` (Server-IAM) peut déjà atteindre Apache sur le port 80, puisque c'est le seul hôte du segment IAM/DMZ. Son vrai rôle est de **rattraper exactement le type d'erreur trouvé au T10** : une règle pare-feu mal configurée qui laisserait passer un autre segment.

**Pour le vérifier, la faille du T10 a été recréée volontairement et brièvement** : une règle temporaire sur OPT4 (`ATTACKER network -> 10.10.3.30:80`, supprimée immédiatement après le test) a réouvert exactement le chemin réseau exploité en Phase A/T10.

```console
# Depuis Kali, avec le trou pare-feu temporairement rouvert :
$ curl -4 -m8 -s -o /dev/null -w "%{http_code}\n" -H "Host: nextcloud.zerotrust.lab" http://10.10.3.30/status.php
404
```

Le journal Apache confirme que le refus vient bien de la restriction applicative, pas d'une coïncidence réseau :

```console
$ sudo tail /var/log/apache2/error.log
[authz_core:error] [client 10.10.5.50:40256] AH01630: client denied by server configuration: /var/www/nextcloud/status.php
```

`AH01630: client denied by server configuration` est le message exact qu'Apache génère pour un refus `Require ip`. Le `404` (plutôt qu'un `403` explicite) vient d'une page d'erreur personnalisée qui masque même l'existence de la ressource — une fuite d'information en moins que la réponse standard.

**Après suppression de la règle temporaire**, retour immédiat au comportement normal :

```console
$ curl -4 -m8 -s -o /dev/null -w "%{http_code}\n" -H "Host: nextcloud.zerotrust.lab" http://10.10.3.30/status.php
000
```

**Interprétation** : contrairement au T10, où la même requête renvoyait du contenu applicatif (`200`, version Nextcloud en clair), une règle pare-feu identique mal configurée serait maintenant rattrapée par Apache lui-même. La défense en profondeur ne repose plus sur une hypothèse : elle a été testée dans les conditions exactes de la faille originale.

### T16 — Healthchecks de la pile IAM

**Action** : ajout d'un healthcheck à Keycloak et à Traefik sur Server-IAM, puis recréation de ces deux conteneurs avec les mêmes images (23/12/2026).

**Résultat attendu** : les services passent `healthy`, sans nouveau port publié ni régression d'accès.

**Résultat observé** : Traefik est `healthy` après 12 s, Keycloak après 97 s, sans redémarrage.

```console
$ docker compose ps
NAME                  SERVICE    STATUS                        PORTS
keycloak-authelia-1   authelia   Up 9 minutes (healthy)        9091/tcp
keycloak-keycloak-1   keycloak   Up About a minute (healthy)   8080/tcp, 8443/tcp, 9000/tcp
keycloak-traefik-1    traefik    Up About a minute (healthy)   0.0.0.0:80->80/tcp, [::]:80->80/tcp, 0.0.0.0:443->443/tcp, [::]:443->443/tcp
keycloak-whoami-1     whoami     Up 9 minutes                  80/tcp
```

| Requête depuis Client-Debian | Avant | Après |
|---|---|---|
| `auth.zerotrust.lab` | 200 | 200 |
| `keycloak.zerotrust.lab` | 302 (page d'administration) | 302 (page d'administration) |
| `whoami` et `nextcloud` | 302 vers Authelia | 302 vers Authelia |
| Configuration OIDC du realm `zerotrust` | 200 | 200 |
| `keycloak.zerotrust.lab/health/ready` | non relevé | 404 : point de santé non exposé |

**Détection d'une panne** : testée hors du lab, avec les mêmes contrôles et des conteneurs équivalents. Keycloak, Traefik et Authelia, figés un par un ou ensemble, sont passés `unhealthy`, puis `healthy` après reprise. Aucune panne n'a été provoquée sur Server-IAM.

**Interprétation** : un service qui tourne sans répondre est désormais visible dans `docker compose ps`. Ce test ne couvre pas la connexion complète (mot de passe, TOTP, SSO), et Server-Nextcloud était éteint.

### T17 — Segmentation complète, vérifiée par script

**Action** : [segcheck.py](../scripts/segmentation/README.md) exécuté en même temps sur les six VMs, trois essais par flux (23/12/2026, de 00:56:05 à 00:58:05 UTC).

**Résultat attendu** : les 70 flux TCP se comportent comme dans la [matrice](../scripts/segmentation/matrice.json).

**Résultat observé** :

```text
AUTORISÉ : 19 · BLOQUÉ : 51 · INATTENDU : 0 · NON CONCLUANT : 0
```

| Source | Ports AUTORISÉS | Ports BLOQUÉS |
|---|---|---|
| MGMT | IAM 22, 443 ; APPS 22 ; DB 22 ; MONITORING 22, 443 | IAM 80 ; APPS 80 ; DB 3306 ; MONITORING 1514, 1515, 9200, 55000 |
| IAM | APPS 80 ; MONITORING 1514, 1515 | MGMT 22 ; APPS 22 ; DB 22, 3306 ; MONITORING 22, 443, 9200, 55000 |
| APPS | IAM 443 ; DB 3306 ; MONITORING 1514, 1515 | MGMT 22 ; IAM 22, 80 ; DB 22 ; MONITORING 22, 443, 9200, 55000 |
| DB | MONITORING 1514, 1515 | MGMT 22 ; IAM 22, 80, 443 ; APPS 22, 80 ; MONITORING 22, 443, 9200, 55000 |
| ATTACKER | IAM 80, 443 ; MONITORING 1514, 1515 | MGMT 22 ; IAM 22 ; APPS 22, 80 ; DB 22, 3306 ; MONITORING 22, 443, 9200, 55000 |
| MONITORING | aucun | MGMT 22 ; IAM 22, 80, 443 ; APPS 22, 80 ; DB 22, 3306 |

Pour chaque flux bloqué, la cible a confirmé que son service était en écoute au moment de l'essai. Aucun gel de VM n'a été détecté pendant le test. Les écarts d'horloge, de 0,9 à 1,6 s, ont été mesurés avant le test et corrigés dans le rapport.

**Découverte pendant la préparation** : un dossier partagé VirtualBox, commun à toutes les VMs, était monté sur Kali avec droit d'écriture, et le presse-papiers était partagé avec le poste hôte. Ces canaux ne passent pas par OPNsense, donc aucun test réseau ne pouvait les voir. Le partage a été supprimé et le presse-papiers désactivé sur les VMs du lab avant le test.

**Interprétation** : la matrice de moindre privilège est respectée sur les flux testés, à cet instant. Le test ne couvre ni l'UDP, ni l'ICMP, ni les ports absents de la matrice, et aucun flux vers Kali n'a été testé. Il n'attribue pas non plus chaque blocage à OPNsense, dont les journaux n'ont pas été consultés.

### T18 — Alertes Wazuh réelles pendant le rejeu (23/12/2026)

Les attaques de la Phase B ont été rejouées **avec Wazuh en fonctionnement**, pour vérifier ce que la supervision détecte réellement. Les heures sont en UTC. Les alertes ci-dessous sont celles effectivement levées, pas des alertes attendues.

**Phase 1 — attaques bloquées par le pare-feu (18:24:39 → 18:26:06), aucun changement de règle.**

| Test rejoué depuis Kali (10.10.5.50) | Résultat réseau | Alerte Wazuh côté cible |
|---|---|---|
| T10 — scan nmap de IAM, APPS, DB | APPS et DB : 1000 ports `filtered` ; IAM : 80/443 (Traefik) | Aucune |
| T10 — `curl` direct vers Nextcloud | `000` (bloqué) | Aucune |
| T11 — sondes `nc` SSH et base de données | Tous `timeout` | Aucune |
| T13 — force brute SSH (`hydra`) | Échec à la connexion, avant tout mot de passe | Aucune |

**Constat honnête** : une attaque bloquée par OPNsense ne laisse **aucune trace côté serveur**, car les paquets sont rejetés avant d'atteindre une machine supervisée. Les journaux d'OPNsense ne sont pas envoyés à Wazuh (choix documenté, voir [limites](limits.md)). Les seules lignes marquées « kali-attacker » pendant la fenêtre sont des ouvertures de session locales (règle 5501), dues à l'accès d'administration, pas à l'attaque.

**Phase 2 — T15 rejoué (18:33:01 → 18:33:07), avec une règle OPNsense OPT4 rouverte puis retirée.**

En rouvrant volontairement le chemin de la faille de novembre (Kali → `10.10.3.30:80`), la requête atteint Nextcloud et c'est Apache (`Require ip`) qui la refuse. Wazuh enregistre ce refus, avec l'adresse réelle de Kali :

| Champ | Valeur |
|---|---|
| Agent | server-nextcloud |
| Règle | 30305, niveau 5 |
| Description | Apache: Attempt to access forbidden file or directory |
| `data.srcip` | 10.10.5.50 |
| Heure | 23/12/2026 18:33:04 UTC |
| `full_log` | `AH01630: client denied by server configuration: /var/www/nextcloud/...` |

![T18 : alertes Wazuh filtrées sur l'IP de Kali](screenshots/07-wazuh-t15-events.png)
![T18 : détail de l'alerte 30305, srcip 10.10.5.50](screenshots/08-wazuh-t15-detail.png)

La règle temporaire a été retirée aussitôt après ; depuis Kali, le chemin expire de nouveau (`000`), et les accès légitimes sont inchangés.

**Ce que ce test montre** : la détection dépend de l'endroit où l'attaque est arrêtée. Bloquée au pare-feu, elle est invisible pour Wazuh ; parvenue à un service supervisé, elle est détectée et attribuée à la bonne source. La défense en profondeur (Apache) est donc à la fois une barrière **et** un point de détection.

### T19 — Playbooks Ansible sur les serveurs Docker (23/12/2026)

Les [playbooks](../ansible/README.md) ont été lancés depuis Client-Debian (`ansible-core` 2.19.11) : une simulation, puis deux exécutions réelles à la suite.

| Playbook | Cible | Simulation | 1re exécution | 2e exécution |
|---|---|---|---|---|
| `docker.yml` | Server-IAM | `changed=0 failed=0` | `changed=0 failed=0` | `changed=0 failed=0` |
| `docker.yml` | Server-Monitoring | `changed=0 failed=0` | `changed=0 failed=0` | `changed=0 failed=0` |
| `kernel.yml` | Server-Monitoring | `changed=0 failed=0` | `changed=0 failed=0` | `changed=0 failed=0` |

Les heures de démarrage des sept conteneurs sont identiques avant et après : aucun n'a redémarré. Le dépôt apt de Docker et `99-wazuh.conf` sont inchangés.

**Incident pendant la simulation** : Server-IAM a gelé 984 s et Server-Monitoring 310 s, d'après les journaux de VirtualBox. Ansible a attendu, puis terminé normalement.

**Ce que ce test montre** : les deux serveurs correspondent déjà à ce que décrivent les playbooks, et les relancer ne change rien.

**Ce qu'il ne montre pas** : aucune modification n'a été nécessaire, donc ni l'installation de Docker ni la correction du réglage noyau n'ont été exercées sur un serveur. Seuls deux éléments de l'installation ont été vérifiés à part : elle se déclenche s'il manque un paquet, et la ligne de dépôt générée est identique à celle des serveurs.

## 6. Bilan avant / après

| Attaque | Phase A (réseau plat) | Phase B (Zero Trust) |
|---|---|---|
| Scan Nmap | Tous services visibles | Un seul point d'entrée visible (Traefik 80/443) ; le reste `filtered` (T10) |
| Force brute SSH | Succès en 2 min | Échec immédiat, connexion impossible (T11, T13) |
| Extraction de configuration | Succès | Impossible : prérequis (accès SSH) bloqué |
| Accès direct DB | Succès | Timeout sur 3306 (T11) |
| Mouvement latéral | Succès | Timeout vers MGMT, APPS, MONITORING (T11) |
| Interception HTTP | Succès | Seul chemin : Traefik/TLS, accès par IP rejeté (T12) |
| Bastion MGMT non restreint | *(non testé en Phase A)* | Faille trouvée et corrigée à l'audit (T14) : périmètre d'administration restreint à 4 hôtes |
| Régression hypothétique du T10 | *(non applicable)* | Rattrapée indépendamment par Apache même si le pare-feu était mal configuré à nouveau (T15) |
