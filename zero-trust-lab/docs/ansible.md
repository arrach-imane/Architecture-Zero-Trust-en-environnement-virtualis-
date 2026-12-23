# Playbooks Ansible

Le dossier [ansible/](../ansible/) provisionne la base des serveurs du lab de façon reproductible : Docker et les réglages noyau, rien d'autre.

## Pourquoi, et jusqu'où

La documentation décrivait l'installation des hôtes en prose. Ces playbooks la rendent rejouable, en restant **volontairement bornés** : ils ne touchent ni OPNsense, ni le pare-feu, ni la configuration des applications. Le contrôleur est Client-Debian ; les cibles sont Server-IAM et Server-Monitoring.

## Ce qui a été testé

| Vérification | Résultat |
|---|---|
| `ansible-playbook --syntax-check` | OK |
| `ansible-lint` (profil `production`) | OK, aucune violation |
| Rôle `kernel`, noyau sous le minimum | Écrit `99-wazuh.conf` avec 262144 |
| Rôle `kernel`, relance | Idempotent, aucune modification |
| Rôle `kernel`, noyau déjà au-dessus | Ne touche à rien (aucun abaissement) |

Ces tests ont été réalisés hors du lab. Le rôle `docker` installe des paquets depuis le dépôt officiel : sa logique est validée par le lint et la simulation, et son application réelle se fait sur Server-IAM, qui a un accès Internet. Sur Server-Monitoring, sans accès sortant, seuls `--check` et le réglage noyau s'appliquent.

Comme Docker est déjà installé et à la bonne version sur les deux cibles, une exécution réelle ne fait que confirmer l'état : c'est la démonstration d'idempotence attendue.
