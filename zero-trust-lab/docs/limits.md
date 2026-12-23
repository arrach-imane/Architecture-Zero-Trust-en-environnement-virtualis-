# Limites connues

Ce lab démontre une architecture, il n'est pas prêt pour la production. Cette page liste les points uniques de défaillance (SPOF), puis les compromis acceptés.

## Points uniques de défaillance

Aucun composant n'est redondant. C'est un choix : la haute disponibilité est hors du périmètre du projet.

| Composant | Si le composant tombe | Atténuation en place | En production |
|---|---|---|---|
| Poste hôte VirtualBox | Tout le lab s'arrête | Aucune | Plusieurs hyperviseurs |
| OPNsense | Plus aucun échange entre segments ; l'accès n'est pas ouvert pour autant | Aucune | Deux pare-feu en haute disponibilité |
| Server-IAM : Traefik | Plus aucun accès aux applications | Healthcheck, redémarrage si le processus s'arrête | Plusieurs instances derrière un répartiteur |
| Server-IAM : Authelia | Les applications protégées deviennent inaccessibles | Healthcheck, redémarrage si le processus s'arrête | Plusieurs instances, sessions dans Redis |
| Server-IAM : Keycloak | Plus de nouvelle connexion SSO à Nextcloud | Healthcheck, redémarrage si le processus s'arrête | Cluster avec base PostgreSQL |
| Server-DB | Nextcloud ne fonctionne plus | Aucune | Réplication MariaDB |
| Server-Monitoring | Plus d'alertes ; les autres services continuent | Redémarrage automatique des conteneurs | Cluster Wazuh |

Les healthchecks signalent un service qui ne répond plus, mais Docker ne le redémarre pas pour autant. Aucune procédure de sauvegarde et de restauration n'est documentée ni testée.

## Compromis techniques

| Compromis | Raison | Conséquence | En production |
|---|---|---|---|
| Keycloak en `start-dev`, base H2 | Simplicité, une seule VM | Mode non prévu pour la production | Mode `start`, PostgreSQL |
| Certificat auto-signé | Domaine interne `zerotrust.lab` | Vérification TLS assouplie côté Nextcloud | Autorité de certification interne, vérification stricte |
| HTTP entre Traefik et Nextcloud | TLS terminé par Traefik | Trafic en clair entre les segments IAM et APPS | TLS de bout en bout |
| SSH direct depuis MGMT vers les 4 serveurs | Administration simple | Ne passe ni par Authelia ni par le MFA | Bastion avec MFA et journal des sessions |
| Clé SSH Ansible sur Client-Debian, acceptée par Server-IAM et Server-Monitoring | Exécution des playbooks | Client-Debian devient plus sensible. Phrase secrète, clé limitée à `10.10.1.50`, mot de passe sudo toujours demandé | Contrôleur dédié, clés de courte durée |
| Comptes de test volontairement faibles | Démonstration de la force brute | Mots de passe à ne jamais réutiliser | Politique de mots de passe, clés SSH |
| MONITORING sans accès sortant | Isolation du segment | Flux de vulnérabilités Wazuh non mis à jour | Miroir interne ou proxy filtrant |
| Journaux OPNsense absents de Wazuh | Intégration optionnelle, non faite | Les attaques bloquées par le pare-feu ne génèrent aucune alerte Wazuh (confirmé au T18) | Envoi syslog vers Wazuh |
| Ports 9200 et 55000 de Wazuh publiés sur la VM | Configuration officielle conservée | Seul OPNsense en limite l'accès depuis les autres segments | Écoute locale uniquement |
| Configuration OPNsense non versionnée | Règles gérées dans l'interface | Le pare-feu n'est pas reproductible depuis ce dépôt | Export expurgé et versionné |
| TOTP comme second facteur | Fonctionne avec une application gratuite | Vulnérable au hameçonnage et dépendant de l'application utilisée | WebAuthn ou passkeys |

## Limites des tests

| Limite | Conséquence |
|---|---|
| Audit et tests ponctuels | Une règle trop large peut réapparaître sur n'importe quelle interface : l'audit doit être refait régulièrement (T14) |
| Script de segmentation limité aux ports TCP de la matrice | UDP, ICMP et autres ports non couverts (T17) |
| Playbooks Ansible testés sur des serveurs déjà conformes | L'installation de Docker à partir de zéro n'est pas vérifiée (T19) |
| La CI ne joint pas le lab | Elle valide les fichiers, pas la sécurité ([détails](ci.md)) |
| Gels de VMs observés, jusqu'à 20 minutes sur Server-Monitoring | Alertes Wazuh possiblement retardées ou manquées. Cause non prouvée : Hyper-V actif sur le poste hôte et manque de RAM sont les pistes |

Aucun secret d'infrastructure n'est publié dans ce dépôt.
