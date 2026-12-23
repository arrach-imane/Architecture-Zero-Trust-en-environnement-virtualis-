# Provisionnement Ansible (borné)

Ces playbooks reproduisent **uniquement la base** des serveurs du lab : Docker et les réglages noyau. Ils ne gèrent ni OPNsense, ni le pare-feu, ni la configuration des applications.

- **Contrôleur** : Client-Debian (segment MGMT).
- **Cibles** : Server-IAM et Server-Monitoring.
- **Hors périmètre, volontairement** : OPNsense (le pare-feu se gère dans son interface), la pile IAM, Nextcloud, la base de données, Wazuh lui-même.

## Rôles

| Rôle | Ce qu'il fait |
|---|---|
| `docker` | Installe `docker-ce` et le plugin Compose depuis le dépôt officiel, active le service. Version figée (`state: present`) pour ne pas redémarrer les conteneurs en cours. |
| `kernel` | Garantit `vm.max_map_count >= 262144` (prérequis de l'indexer Wazuh). N'abaisse jamais une valeur déjà plus haute. Appliqué au seul segment MONITORING. |

## Prérequis

1. Sur le contrôleur (Client-Debian) : `sudo apt install ansible-core`.
2. Une clé SSH du contrôleur, déployée sur les deux cibles, et le compte renseigné dans `inventory/hosts.ini` (`ansible_user`).
3. Les cibles ont besoin de `sudo` : lancer avec `--ask-become-pass`.

## Utilisation

```bash
cd zero-trust-lab/ansible
ansible-playbook site.yml --ask-become-pass --check   # simulation, ne change rien
ansible-playbook site.yml --ask-become-pass           # application réelle
```

- Server-IAM a un accès Internet : le rôle `docker` peut s'y appliquer réellement.
- Server-Monitoring **n'a aucun accès sortant** (segment MONITORING). L'installation de Docker depuis Internet ne peut donc pas s'y faire ; `--check` et le réglage noyau, qui ne nécessitent pas Internet, fonctionnent. C'est une conséquence voulue de la segmentation, pas un défaut des playbooks.

## Limites

- Les playbooks supposent une cible Debian (vérifié par une assertion).
- Ils ne configurent pas le pare-feu : la connectivité entre segments reste gérée par OPNsense.
- Ils ne déploient pas la pile applicative. Pour Wazuh, voir [la checklist de reproductibilité](../docs/reproductibilite.md).
