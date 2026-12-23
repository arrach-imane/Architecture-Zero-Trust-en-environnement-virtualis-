# Reproduire la pile Wazuh

Cette page décrit comment recréer la pile Wazuh de Server-Monitoring à partir du dépôt. Le fichier [docker-compose.yml](../docker-compose/wazuh/docker-compose.yml) est celui du lab, avec les mots de passe sortis dans un fichier `.env`. Le reste de la configuration vient du dépôt officiel, à la même version.

## Versions relevées sur Server-Monitoring

| Élément | Valeur |
|---|---|
| Système | Debian 13.7, noyau 6.12.113 |
| Ressources | 6 Go de RAM alloués, disque de 38 Go |
| Docker | 29.9.2 (`docker-ce`, dépôt apt de Docker) |
| Docker Compose | 5.6.1 (`docker-compose-plugin`) |
| Wazuh | 4.14.9, `wazuh-docker` au tag `v4.14.9` (commit `56ece955`) |
| `vm.max_map_count` | 262144, dans `/etc/sysctl.d/99-wazuh.conf` |

## Écarts avec la version officielle

- `docker-compose.yml` : 5 lignes de mots de passe.
- `config/wazuh_indexer/internal_users.yml` : hash des comptes `admin` et `kibanaserver`, et suppression des quatre comptes de démonstration.
- `config/wazuh_dashboard/wazuh.yml` : mot de passe de l'API.

Aucun autre réglage n'a été modifié.

## Checklist

### 1. Préparer le système

- [ ] Docker et le plugin Compose sont installés (à la main ou avec les [playbooks Ansible](../ansible/README.md)).
- [ ] Le réglage noyau est appliqué et persistant, avec `kernel.yml` ou à la main :

```bash
echo 'vm.max_map_count=262144' | sudo tee /etc/sysctl.d/99-wazuh.conf
sudo sysctl --system
```

- [ ] L'accès Internet est disponible pendant l'installation, pour télécharger les images et l'outil de certificats. Dans le lab, MONITORING n'a aucune règle sortante : il faut un accès temporaire, à retirer ensuite.

### 2. Récupérer les fichiers

- [ ] Le dépôt officiel est cloné à la bonne version, et le compose du lab remplace l'original :

```bash
git clone -b v4.14.9 --depth 1 https://github.com/wazuh/wazuh-docker.git
cd wazuh-docker/single-node
cp <ce-dépôt>/zero-trust-lab/docker-compose/wazuh/docker-compose.yml .
cp <ce-dépôt>/zero-trust-lab/docker-compose/wazuh/.env.example .env
chmod 600 .env
```

### 3. Définir les mots de passe avant le premier démarrage

- [ ] Les trois valeurs de `.env` sont remplacées. Compose refuse de démarrer si l'une d'elles est vide ou absente, mais il accepte `CHANGE_ME`.
- [ ] Un hash est généré pour `admin`, puis un autre pour `kibanaserver` :

```bash
docker run --rm -it wazuh/wazuh-indexer:4.14.9 \
  bash /usr/share/wazuh-indexer/plugins/opensearch-security/tools/hash.sh
```

- [ ] Ces hash remplacent ceux de `admin` et `kibanaserver` dans `config/wazuh_indexer/internal_users.yml`.
- [ ] Les comptes de démonstration `kibanaro`, `logstash`, `readall` et `snapshotrestore` sont supprimés de ce même fichier. Leur mot de passe par défaut est leur propre nom, et `readall` comme `kibanaro` peuvent lire les alertes.
- [ ] Le mot de passe de l'API est reporté dans `config/wazuh_dashboard/wazuh.yml`.

### 4. Générer les certificats et démarrer

- [ ] Les certificats sont créés avant le premier démarrage. Sinon, Docker crée des dossiers à la place des fichiers manquants et l'indexer ne démarre pas.

```bash
docker compose -f generate-indexer-certs.yml run --rm generator
docker compose up -d
```

### 5. Vérifier

Des erreurs de connexion à l'indexer sont normales pendant les premières minutes.

- [ ] Les trois conteneurs sont `Up` : `docker compose ps`
- [ ] Le manager envoie ses données à l'indexer : `docker compose exec wazuh.manager filebeat test output`
- [ ] Le cluster répond avec le nouveau mot de passe, demandé par `curl`, et son état est `green` : `curl -k -u admin https://localhost:9200/_cluster/health`
- [ ] Les identifiants par défaut sont refusés (`401`) :

```bash
for c in admin:SecretPassword kibanaserver:kibanaserver kibanaro:kibanaro \
         logstash:logstash readall:readall snapshotrestore:snapshotrestore; do
  curl -sk -o /dev/null -w "${c%%:*} %{http_code}\n" -u "$c" https://localhost:9200/
done
```

- [ ] La connexion au tableau de bord fonctionne avec `admin`.
- [ ] Après l'enrôlement des agents, ils sont `Active` : `docker compose exec wazuh.manager /var/ossec/bin/agent_control -l`

## Ce qui a été testé

Un démarrage à partir de zéro a été réalisé le 23/12/2026 dans un environnement Docker isolé, **pas sur Server-Monitoring**.

| Vérification | Résultat |
|---|---|
| Comparaison avec le fichier officiel | Seuls l'en-tête et les 5 lignes de mots de passe diffèrent |
| Variable absente de `.env` | Démarrage refusé |
| Démarrage des trois conteneurs | Réussi, cluster `green` |
| Manager vers indexer (TLS) | Réussi |
| Connexion à l'indexer, à l'API et au tableau de bord | Réussie avec les nouveaux mots de passe |
| Identifiants par défaut, une fois les comptes de démonstration supprimés | Refusés (`401`) |

Deux différences avec la procédure ci-dessus :

- les limites `ulimits` ont été retirées pour ce test, car l'environnement ne les autorisait pas ;
- les certificats ont été créés avec l'outil officiel `wazuh-certs-tool.sh` fourni dans l'image de l'indexer, et non avec le conteneur `generator`, dont le téléchargement était bloqué.

L'enrôlement d'agents n'a pas été rejoué. La pile du lab n'a pas été redéployée avec ce fichier.
