# Playbooks Ansible

Ces deux playbooks décrivent la préparation des serveurs Docker du lab. Ils n'utilisent que les modules fournis avec `ansible-core`.

| Playbook | Cible | Rôle |
|---|---|---|
| [docker.yml](docker.yml) | Server-IAM, Server-Monitoring | Installe Docker s'il manque, puis vérifie que le service est actif |
| [kernel.yml](kernel.yml) | Server-Monitoring | Fixe `vm.max_map_count` à 262144 pour l'indexer Wazuh |

Ils ne gèrent ni OPNsense, ni les conteneurs, ni Nextcloud, ni la base de données. Si Docker est déjà installé, il n'est **jamais mis à jour**, car cela pourrait redémarrer les conteneurs.

## Préparer le contrôleur

Le contrôleur est Client-Debian, dans le segment MGMT, déjà autorisé en SSH vers les deux cibles.

```bash
sudo apt-get update
sudo apt-get install --no-install-recommends ansible-core
ssh-keygen -t ed25519 -f ~/.ssh/ansible_ed25519
```

Protéger la clé par une phrase secrète. Ajouter ensuite la clé publique à `~/.ssh/authorized_keys` sur chaque cible, limitée à l'adresse du contrôleur :

```text
from="10.10.1.50",no-agent-forwarding,no-port-forwarding,no-X11-forwarding ssh-ed25519 AAAA...
```

Se connecter une première fois à chaque cible pour vérifier et enregistrer son empreinte SSH : Ansible refuse les hôtes inconnus.

## Utilisation

Depuis ce dossier, une cible à la fois, car chaque serveur a son propre mot de passe sudo :

```bash
eval "$(ssh-agent)" && ssh-add ~/.ssh/ansible_ed25519

# Simulation, sans modification
ansible-playbook docker.yml --limit server-iam --check --diff --ask-become-pass

# Exécution
ansible-playbook docker.yml --limit server-iam --diff --ask-become-pass
ansible-playbook docker.yml --limit server-monitoring --diff --ask-become-pass
ansible-playbook kernel.yml --diff --ask-become-pass
```

Sur un serveur déjà conforme, le résultat attendu est `changed=0`. La simulation n'est pas fiable sur un serveur sans Docker : elle n'installe rien, donc les vérifications suivantes échouent.

## Limites

- L'installation complète de Docker n'a pas été testée : les deux serveurs l'avaient déjà ([T19](../docs/tests.md)).
- Elle demande un accès Internet. MONITORING n'en a pas : il faudrait un accès temporaire, à retirer ensuite.
- La version de Docker n'est pas fixée : une nouvelle installation prend la plus récente.
- La valeur 262144 est celle du lab. Elle est inférieure à la valeur par défaut de Debian 13 (1048576).
