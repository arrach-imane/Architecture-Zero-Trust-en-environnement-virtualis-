# SOAR : de l'alerte Wazuh au blocage OPNsense

> **État : préparé, pas encore déployé dans le lab.** Le workflow a été exécuté dans un vrai n8n, sur un poste isolé et face à un **faux OPNsense**. Le scénario complet avec Wazuh, OPNsense et Kali reste à valider.

## Principe

```mermaid
flowchart LR
  K[Kali] -->|requête refusée| A[Apache]
  A -->|agent| W[Wazuh<br/>règle 30305]
  W -->|webhook + jeton| N[n8n<br/>tri, contexte, ticket]
  N --> H{Décision<br/>humaine}
  H -->|Bloquer| O[OPNsense<br/>alias SOAR_BLOCKLIST]
  H -->|Refuser ou 1 h sans réponse| F[Ticket clos<br/>sans blocage]
```

1. `wazuh-integratord` lance [custom-n8n.py](../soar/wazuh/custom-n8n.py), qui envoie une version réduite de l'alerte.
2. Le [workflow n8n](../soar/n8n/workflow.json) valide l'alerte, ajoute le segment et la technique MITRE, puis cherche un ticket ouvert identique.
3. Il crée un ticket dans la table `soar_tickets`, avec un lien d'approbation.
4. Après accord, il ajoute l'IP à l'alias OPNsense, **relit l'alias**, puis note le résultat et le délai total.

## Choix de conception

| Choix | Raison |
|---|---|
| n8n plutôt que Shuffle | Une seule brique à ajouter : la VM n'a que 6 Go de RAM et a déjà gelé |
| Approbation obligatoire, refus par défaut | Un faux positif ne doit pas couper un accès |
| Seul ATTACKER est blocable | Bloquer Traefik (10.10.2.10) couperait toutes les applications |
| Réponse à Wazuh après la création du ticket | `integratord` traite les alertes une par une : au T15, deux alertes sont arrivées à 123 ms d'écart et ne doivent créer qu'un ticket |
| Relecture de l'alias | L'API répond `done` sans prouver que l'IP est présente |
| Contexte interne, sans VirusTotal | L'IP de Kali est privée et MONITORING n'a pas d'accès sortant |
| T1595 pour la règle 30305 | Hypothèse du lab, pas une attribution de Wazuh |

## Déploiement

### 1. OPNsense

- [ ] Créer l'alias `SOAR_BLOCKLIST`, type *External (advanced)*, vide.
- [ ] Ajouter en **première position** sur OPT4 une règle *Block*, source `SOAR_BLOCKLIST`, journalisée.
- [ ] Ajouter sur OPT5 une seule règle : `10.10.6.10` → `10.10.6.1`, TCP 443. Vérifier que `10.10.6.1` est bien l'adresse d'OPNsense sur ce segment.
- [ ] Créer un utilisateur `soar` limité au privilège des alias, puis sa clé API.

### 2. n8n sur Server-Monitoring

L'image pèse environ 374 Mo compressée. MONITORING n'ayant pas d'accès sortant, il faut un accès temporaire, à retirer ensuite.

```bash
cd zero-trust-lab/docker-compose/soar
cp .env.example .env && chmod 600 .env   # puis remplacer CHANGE_ME
docker compose up -d
```

- [ ] Ouvrir un tunnel depuis Client-Debian : `ssh -L 5678:127.0.0.1:5678 <utilisateur>@10.10.6.10`, puis `http://localhost:5678`.
- [ ] Créer le compte n8n et importer `soar/n8n/workflow.json`.
- [ ] Nœud *Alerte Wazuh* : identifiant *Header Auth*, nom `X-SOAR-Token`, valeur = jeton (`openssl rand -hex 32`).
- [ ] Nœuds *Bloquer dans OPNsense* et *Relire la liste* : identifiant *Basic Auth*, clé API en utilisateur, secret en mot de passe.
- [ ] Publier le workflow.

### 3. Wazuh

Depuis `wazuh-docker/single-node`. Le lanceur est une copie de celui fourni par Wazuh.

```bash
docker compose cp <ce-dépôt>/zero-trust-lab/soar/wazuh/custom-n8n.py wazuh.manager:/var/ossec/integrations/
docker compose exec wazuh.manager sh -c 'cd /var/ossec/integrations &&
  cp shuffle custom-n8n &&
  chown root:wazuh custom-n8n custom-n8n.py && chmod 750 custom-n8n custom-n8n.py'
```

- [ ] Ajouter [integration.xml](../soar/wazuh/integration.xml) dans `config/wazuh_cluster/wazuh_manager.conf`, avec le vrai jeton.
- [ ] `docker compose restart wazuh.manager`

## Retour arrière

- **Débloquer une IP** : la retirer de `SOAR_BLOCKLIST` dans *Firewall > Diagnostics > Aliases*. Il n'y a pas de déblocage automatique.
- **Tout arrêter** : désactiver la règle OPT4, retirer le bloc `<integration>`, puis supprimer la règle OPT5.

## Ce qui a été vérifié

| Contrôle hors ligne | Résultat |
|---|---|
| Envoi de l'alerte, jeton, erreurs (4 tests Python, serveur HTTP local) | Réussi |
| Code et enchaînement du workflow (8 tests Node) | Réussi |
| Retrait volontaire de la restriction à ATTACKER | Détecté par les tests |
| Fichier Compose, avec et sans clé | Valide ; refusé sans clé |

### Exécution dans n8n 2.49.9 (28/12/2026)

Le fichier Compose du dépôt a été lancé sur un poste isolé, **pas sur Server-Monitoring**. Les alertes étaient simulées, envoyées par le vrai `custom-n8n.py`, et un serveur HTTPS imitait l'API des alias à l'adresse `10.10.6.1`.

| Scénario | Résultat |
|---|---|
| Mauvais jeton | Refusé, aucun ticket |
| Deux alertes identiques à la suite | Un seul ticket |
| Avant la décision | Aucun appel à OPNsense |
| Lien d'approbation sans signature, ou déjà utilisé | Refusé |
| Approbation | IP ajoutée, relue dans l'alias, ticket `bloque` |
| Refus | Aucun blocage, ticket `refuse` |
| Aucune réponse | Aucun blocage, ticket `expire` (délai réduit à 5 s pour le test) |
| Adresse de Traefik | Ticket `a_traiter`, sans lien d'approbation |
| IP invalide | Erreur, aucun ticket |
| OPNsense en erreur, ou qui répond `done` sans ajouter l'IP | Ticket `echec_blocage`, laissé ouvert |
| Nouvelle alerte après un blocage | Nouveau ticket |

n8n utilisait environ 390 Mo de RAM sur les 768 autorisés. Son démarrage a pris plus d'une minute.

**À valider dans le lab** : lancement par `integratord`, vraie API OPNsense et privilège `soar`, blocage effectif depuis Kali, RAM disponible sur Server-Monitoring et délai réel de réponse.

## Limites

| Limite | Conséquence |
|---|---|
| Une attaque bloquée par le pare-feu ne génère pas d'alerte (T18) | Le SOAR ne réagit qu'à ce qui atteint un service supervisé |
| Nouvelle règle OPT5 vers OPNsense | MONITORING n'est plus totalement sans sortie : une compromission de n8n donne accès à l'API des alias |
| Le privilège OPNsense couvre tous les alias | La clé volée permettrait aussi de modifier `RFC1918` ou `HOTES_ADMINISTRES` |
| Certificat OPNsense non vérifié | Même compromis que Nextcloud ; en production, une autorité interne |
| Webhook en HTTP sur le réseau Docker | Un conteneur Wazuh compromis pourrait lire le jeton |
| Jeton passé en argument par `integratord` | Visible dans la liste des processus du conteneur |
| Connexions déjà ouvertes | L'alias bloque les nouvelles connexions ; les états existants doivent être supprimés à part |
| Tickets `a_traiter` ou `echec_blocage` | Restent ouverts jusqu'à une clôture manuelle dans la table |
