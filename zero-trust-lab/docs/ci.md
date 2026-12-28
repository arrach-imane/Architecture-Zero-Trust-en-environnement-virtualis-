# Intégration continue

Le workflow [ci.yml](../../.github/workflows/ci.yml) s'exécute sur chaque pull request et à chaque mise à jour de `main`.

| Contrôle | Ce qu'il vérifie |
|---|---|
| Configuration | Syntaxe YAML (yamllint) et validité des trois fichiers Docker Compose |
| Recherche de secrets | Tout l'historique git, avec Gitleaks |
| Script de segmentation | Lint Python (Ruff) et tests unitaires |
| SOAR | Lint, tests de l'intégration Wazuh et du workflow, sans démarrer n8n |

## Ce que la CI ne prouve pas

**La CI ne teste pas la sécurité du lab.** Les machines de GitHub ne peuvent pas joindre son réseau isolé. Un résultat vert signifie que les fichiers sont valides, pas que la segmentation, l'authentification ou la supervision fonctionnent.

Ces points sont vérifiés dans le lab et décrits dans les [tests de validation](tests.md). En particulier :

- les tests unitaires vérifient comment le script classe des résultats simulés ; la segmentation réelle est vérifiée au test T17 ;
- `docker compose config` valide les fichiers sans démarrer de conteneur ;
- Gitleaks reconnaît des formats de secrets connus : il peut en manquer et ne lit pas les captures d'écran.

Les actions GitHub sont fixées par empreinte de commit, Gitleaks par empreinte d'image, et le workflow n'a qu'un droit de lecture sur le dépôt.
