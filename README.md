# 🌱 PFLANZEN — agent analyste de données conversationnel

Agent construit avec le [Mistral Agents SDK](https://docs.mistral.ai/studio/agents/) qui analyse
votre journal de plantes **PFLANZEN** (Google Doc) et répond à vos questions en langage naturel,
à partir de vos données **et** d'internet — dans une conversation à mémoire continue.

## Ce que fait l'agent

- **Lit votre Google Doc** via le connecteur `google_drive_mcp` de votre workspace Mistral
  (avec votre connexion Google : rien à coller, aucune clé à gérer).
- **Le structure avec des outils fixes** :
  - `parse_plant_journal` : transforme le texte brut du document en données structurées
    (fiches d'entretien par plante, listes de souhaits, actions par année, matériel, sites web,
    vos modèles de prompts personnels). Une fois par document, résultat gardé pour toute la session.
  - `analyze_plant_journal` : statistiques (nombre de plantes, plantes à protéger du gel,
    plantes toxiques, actions à venir par année, souhaits par liste).
  - `web_search` / `web_fetch` : recherche web et lecture de pages pour compléter vos données.
- **Se souvient de tout** : les sessions sont durables et l'historique complet est conservé ;
  vous posez des questions de suivi sans jamais vous réexpliquer.
- **Respecte vos modèles** : quand vous demandez une fiche (cour, WC, intérieur) ou un classement,
  il suit le format défini dans votre propre document.

## Utilisation dans Vibe

Une fois déployé, ouvrez le lien fourni au déploiement
(`https://chat.mistral.ai/managed-agents/pflanzen-analyste?...`) et discutez en français :

1. Donnez le lien de votre Google Doc (ou dites simplement « mon journal »).
2. Posez vos questions : « Quelles plantes dois-je rentrer en hiver ? », « Que me reste-t-il à
   faire en 2028 ? », « Donne-moi la fiche WC du Spathiphyllum », « La Dicksonia supporte-t-elle
   ma terrasse parisienne ? ».

## Déploiement géré (Mistral Cloud)

```bash
git push                  # publier le code
mistral agents deploy     # ou déploiement depuis Studio / API
```

Le déploiement build l'image depuis le commit poussé (voir `Dockerfile`,
`CMD ["agents", "run-worker"]`). L'agent agit **au nom de l'utilisateur de la session**
(connecteurs en `run_as="auto"`), donc le déploiement est **hardened**.

## Développement local

```bash
uv sync
uv run pytest -q          # tests du parseur et des statistiques
uv run agents info        # vérifier le câblage (outils, connecteurs)
export MISTRAL_API_KEY=... && uv run agents chat   # chat local
```

## Structure

| Fichier | Rôle |
| --- | --- |
| `main.py` | L'agent, ses instructions et ses 4 outils |
| `tests/test_parser.py` | Tests du parseur et des statistiques |
| `Dockerfile` | Image du worker pour le déploiement géré |
