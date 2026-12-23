# Validation de la segmentation

`segcheck.py` compare les flux réels du lab à ceux décrits dans [matrice.json](matrice.json). Il n'utilise que la bibliothèque standard de Python 3.

## Lire les résultats

| Résultat | Signification |
|---|---|
| AUTORISÉ | Flux attendu, connexion établie |
| BLOQUÉ | Flux interdit, aucune réponse, et la cible confirme que son service était en écoute au même moment |
| INATTENDU | Flux interdit qui obtient une réponse, même un refus, ou flux attendu en échec alors que le service est en écoute |
| NON CONCLUANT | Tous les autres cas : service arrêté, cible sans sonde, VM figée, réseau de la source non confirmé |

Un délai dépassé seul n'est jamais compté comme un blocage. Même `BLOQUÉ` ne dit pas quel équipement a bloqué : pour l'attribuer à OPNsense, il faut consulter ses journaux.

## Utilisation

Lancer la sonde en même temps sur chaque VM, avec son nom dans la matrice :

```bash
python3 segcheck.py sonder --hote server-db --duree 120 -o server-db.json
```

Rassembler ensuite les fichiers et produire le rapport :

```bash
python3 segcheck.py rapport *.json
```

Les fichiers sont comparés par l'heure. MONITORING n'a pas d'accès Internet, donc son horloge peut dériver. Mesurer l'écart avant et après la sonde, puis le corriger avec `--decalage server-monitoring=SECONDES`.

Codes de retour du rapport : `0` conforme, `1` au moins un résultat inattendu, `2` au moins un résultat non concluant.

## Limites

- Seuls les flux TCP listés dans la matrice sont testés, pas l'UDP ni les autres ports.
- « En écoute » est lu dans le noyau de la cible. Cela ne prouve pas que l'application répond correctement.
- Un pare-feu local sur la cible donnerait le même résultat qu'OPNsense.

## Tests unitaires

```bash
python3 -m unittest
```

Ils vérifient le classement des résultats, pas la sécurité du lab.
