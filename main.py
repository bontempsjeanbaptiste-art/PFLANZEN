"""PFLANZEN — agent analyste de données conversationnel pour un journal de plantes.

L'agent lit un Google Doc via le connecteur Google Drive de l'utilisateur,
structure son contenu avec des outils fixes, répond aux questions à partir
des données et d'internet, et garde le fil de la conversation d'un tour à l'autre.
"""

import re
import unicodedata
from html import unescape
from typing import Annotated, Any
from urllib.parse import parse_qs, urlparse

import httpx
from pydantic import Field

from mistralai import agents

DEFAULT_DOC_ID = "1h3f7Rlf0t9GcM3Y6kBA_gn3Bww1fX_CFRoLyh-xKUQg"

FIELD_BY_EMOJI = {
    "🌍": "cycle_vie",
    "💧": "arrosage",
    "☀": "exposition",
    "🌞": "exposition",
    "🌡": "rusticite",
    "❄": "rusticite",
    "🪴": "rempotage_substrat",
    "🧪": "engrais",
    "✂": "taille",
    "🌱": "multiplication",
    "🚨": "toxicite",
    "🐛": "maladies_parasites",
}

FIELD_BY_LABEL = {
    "noms communs": "common_names",
    "nom commun": "common_names",
    "perenne": "cycle_vie",
    "perenne ?": "cycle_vie",
    "vivace": "cycle_vie",
    "gabarit": "gabarit",
    "taille adulte": "gabarit",
    "duree de vie": "duree_vie",
    "arrosage": "arrosage",
    "exposition": "exposition",
    "lumiere": "exposition",
    "rusticite": "rusticite",
    "rempotage": "rempotage_substrat",
    "substrat": "rempotage_substrat",
    "pot": "pot",
    "plantation": "plantation",
    "engrais": "engrais",
    "fertilisation": "engrais",
    "taille": "taille",
    "bouturage": "multiplication",
    "multiplication": "multiplication",
    "semis": "multiplication",
    "toxicite": "toxicite",
    "risques": "toxicite",
    "maladies/parasites": "maladies_parasites",
    "maladies et parasites": "maladies_parasites",
    "maladies": "maladies_parasites",
    "parasites": "maladies_parasites",
}

MARK_CHARS = str.maketrans("", "", "\ufe0f\u200b\u2060")

PLANT_TITLE_RE = re.compile(r"^(?P<sci>.+?)\s*\((?P<common>[^)]*)\)\s*\.?\s*$")
YEAR_RE = re.compile(r"^(?:19|20)\d{2}\s*\.?\s*$")
ACTION_RE = re.compile(r"^(?P<emoji>\S+)\s*[-:]\s*(?P<plant>.+?)\s*:\s*(?P<action>.+)$")
URL_RE = re.compile(r"https?://\S+")
SEPARATOR_RE = re.compile(r"^\s*_{4,}\s*$")


def _clean(text: str) -> str:
    return text.translate(MARK_CHARS).strip().strip(".").strip()


def _norm_label(label: str) -> str:
    label = _clean(label).lower()
    label = unicodedata.normalize("NFD", label)
    label = "".join(char for char in label if unicodedata.category(char) != "Mn")
    label = re.sub(r"\s+", " ", label)
    return label.rstrip("? ").strip()


def _split_blocks(raw_text: str) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in raw_text.replace("\r\n", "\n").split("\n"):
        if SEPARATOR_RE.match(line):
            if current:
                blocks.append(current)
            current = []
        else:
            current.append(line)
    if current:
        blocks.append(current)
    return blocks


def _parse_care_line(line: str) -> tuple[str, str] | None:
    body = line.strip()
    if not body.startswith("*"):
        return None
    body = body.lstrip("*").strip()
    if not body:
        return None

    head, sep, tail = body.partition(":")
    if not sep:
        return None
    head_clean = _clean(head)
    head_key = head_clean.translate(MARK_CHARS)

    if head_key and head_key[0] in FIELD_BY_EMOJI:
        field = FIELD_BY_EMOJI[head_key[0]]
        return field, _clean(tail)

    label = _norm_label(head)
    if label in FIELD_BY_LABEL:
        return FIELD_BY_LABEL[label], _clean(tail)
    if 2 <= len(label) <= 40:
        return label.replace(" ", "_"), _clean(tail)
    return None


def _parse_plant_block(lines: list[str]) -> dict[str, Any] | None:
    nonempty = [line for line in lines if line.strip()]
    if len(nonempty) < 2:
        return None
    title = nonempty[0].strip()
    if title.lower().startswith(("liste", "matériel", "materiel", "prompt", "fiche", "sites web", "pflanzen", "histoire de plante", "classement")):
        return None

    care: dict[str, str] = {}
    extra_common: list[str] = []
    for line in nonempty[1:]:
        parsed = _parse_care_line(line)
        if parsed is None:
            continue
        field, value = parsed
        if not value:
            continue
        if field == "common_names":
            extra_common = [name.strip() for name in value.split(",") if name.strip()]
            continue
        care[field] = value

    if not care:
        return None

    match = PLANT_TITLE_RE.match(_clean(title))
    if match:
        scientific = _clean(match.group("sci"))
        commons = [name.strip() for name in match.group("common").split(",") if name.strip()]
    else:
        scientific = _clean(title)
        commons = []

    for name in extra_common:
        if name not in commons:
            commons.append(name)
    return {
        "nom_scientifique": scientific,
        "noms_communs": commons,
        "entretien": care,
    }


def _parse_actions_block(lines: list[str]) -> dict[str, list[dict[str, str]]]:
    actions: dict[str, list[dict[str, str]]] = {}
    year: str | None = None
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if YEAR_RE.match(stripped):
            year = _clean(stripped)
            actions.setdefault(year, [])
            continue
        if year is None or not stripped.startswith("*"):
            continue
        body = stripped.lstrip("*").strip()
        match = ACTION_RE.match(body)
        if match:
            actions[year].append(
                {
                    "plante": _clean(match.group("plant")),
                    "action": _clean(match.group("action")),
                    "type": match.group("emoji").translate(MARK_CHARS),
                }
            )
        else:
            actions[year].append({"plante": "", "action": _clean(body), "type": ""})
    return actions


def _parse_wishlist_block(lines: list[str]) -> dict[str, Any]:
    title = _clean(next(line for line in lines if line.strip()))
    items: list[str] = []
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped.startswith("*"):
            continue
        body = stripped.lstrip("*").strip()
        if body:
            items.append(_clean(body))
    return {"liste": title, "plantes": items}


def parse_journal(raw_text: str) -> dict[str, Any]:
    """Analyse structurée, déterministe, du texte brut du journal PFLANZEN."""
    plants: list[dict[str, Any]] = []
    wishlist: list[dict[str, Any]] = []
    actions_by_year: dict[str, list[dict[str, str]]] = {}
    materials: list[str] = []
    websites: list[str] = []
    prompts: dict[str, str] = {}

    for lines in _split_blocks(raw_text):
        nonempty = [line for line in lines if line.strip()]
        if not nonempty:
            continue
        title = _clean(nonempty[0])
        title_lower = title.lower()

        if title_lower.startswith("liste des actions"):
            for year, items in _parse_actions_block(nonempty).items():
                actions_by_year.setdefault(year, []).extend(items)
            continue
        if title_lower.startswith(("liste", "mes plantes que je veux")) and any(
            line.strip().startswith("*") for line in nonempty[1:]
        ):
            wishlist.append(_parse_wishlist_block(nonempty))
            continue
        if title_lower.startswith(("matériel", "materiel")):
            materials.extend(
                _clean(line.strip().lstrip("*").strip())
                for line in nonempty[1:]
                if line.strip().startswith("*") and _clean(line.strip().lstrip("*").strip())
            )
            continue
        if title_lower.startswith("sites web"):
            for line in lines:
                websites.extend(URL_RE.findall(line))
            continue
        if title_lower.startswith(("prompt", "fiche", "histoire de plante", "classement")):
            body = "\n".join(line.strip() for line in nonempty[1:]).strip()
            if body:
                prompts[title.rstrip(".")] = body
            continue

        plant = _parse_plant_block(nonempty)
        if plant is not None:
            plants.append(plant)

    seen: set[str] = set()
    unique_urls: list[str] = []
    for url in websites:
        url = url.rstrip(").,;")
        if url not in seen:
            seen.add(url)
            unique_urls.append(url)

    return {
        "plantes": plants,
        "souhaits": wishlist,
        "actions_par_annee": dict(sorted(actions_by_year.items())),
        "materiel": materials,
        "sites_web": unique_urls,
        "prompts": prompts,
        "statistiques": {
            "nb_plantes": len(plants),
            "nb_souhaits": sum(len(entry["plantes"]) for entry in wishlist),
            "nb_actions": sum(len(items) for items in actions_by_year.values()),
            "annees": sorted(actions_by_year),
        },
    }


def analyze_journal(journal: dict[str, Any]) -> dict[str, Any]:
    """Agrégations statistiques sur les données structurées du journal."""
    plants = journal.get("plantes", [])
    non_hardy: list[str] = []
    toxic: list[str] = []
    by_year: dict[str, int] = {}

    for plant in plants:
        name = plant.get("nom_scientifique", "?")
        care = plant.get("entretien", {})
        rusticite = " ".join(
            str(care.get(key, "")) for key in ("rusticite", "cycle_vie")
        ).lower()
        if any(
            word in rusticite
            for word in ("non rustique", "gèle", "gele", "gélif", "gelif", "rentrer", "hiverner", "protéger", "proteger")
        ):
            non_hardy.append(name)
        toxicite = str(care.get("toxicite", "")).lower()
        if toxicite and "non toxique" not in toxicite:
            toxic.append(name)

    for year, items in journal.get("actions_par_annee", {}).items():
        by_year[year] = len(items)

    return {
        "nb_plantes": len(plants),
        "noms_plantes": [plant.get("nom_scientifique") for plant in plants],
        "plantes_a_proteger_du_gel": non_hardy,
        "plantes_toxiques": toxic,
        "nb_actions_par_annee": dict(sorted(by_year.items())),
        "souhaits_par_liste": {
            entry.get("liste", "?"): len(entry.get("plantes", []))
            for entry in journal.get("souhaits", [])
        },
        "materiel_disponible": journal.get("materiel", []),
    }


@agents.tool(model_access="direct")
def parse_plant_journal(
    raw_text: Annotated[
        str,
        Field(description="Texte complet du document renvoyé par le connecteur Google Drive."),
    ],
) -> dict:
    """Transforme le texte brut du journal de plantes en données structurées : plantes et fiches d'entretien, listes de souhaits, actions par année, matériel, sites web et prompts personnels. Appelle-le une fois par document puis garde le résultat pour la suite de la conversation."""
    return parse_journal(raw_text)


@agents.tool(model_access="direct")
def analyze_plant_journal(
    journal: Annotated[
        dict,
        Field(description="Données structurées renvoyées par parse_plant_journal."),
    ],
) -> dict:
    """Calcule des statistiques sur le journal structuré : nombre de plantes, plantes à protéger du gel, plantes toxiques, actions à venir par année, souhaits par liste et matériel disponible."""
    return analyze_journal(journal)


USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) PFLANZEN-analyste/0.1"


def _strip_html(html: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _resolve_result_url(href: str) -> str | None:
    if href.startswith("//"):
        href = f"https:{href}"
    if "duckduckgo.com/l/" in href:
        query = parse_qs(urlparse(unescape(href)).query)
        target = query.get("uddg", [None])[0]
        if not target:
            return None
        href = target
    if not re.match(r"^https?://", href) or "duckduckgo.com" in href:
        return None
    return href


@agents.tool(model_access="direct")
def web_search(
    query: Annotated[str, Field(description="Recherche en langage naturel, par exemple « rusticité Dicksonia antarctica ».")],
    max_results: Annotated[int, Field(ge=1, le=10)] = 5,
) -> list[dict]:
    """Cherche sur le web (DuckDuckGo) et renvoie pour chaque résultat son titre, son URL et un extrait. Utilise-le pour toute connaissance qui ne figure pas dans le journal de l'utilisateur."""
    response = httpx.get(
        "https://lite.duckduckgo.com/lite/",
        params={"q": query},
        headers={"User-Agent": USER_AGENT},
        timeout=15.0,
        follow_redirects=True,
    )
    if response.status_code != 200:
        raise agents.ToolError(f"La recherche web a échoué (HTTP {response.status_code}).")

    links = re.findall(
        r"<a[^>]+href=\"(?P<href>[^\"]+)\"[^>]*>(?P<title>.*?)</a>",
        response.text,
        re.S,
    )
    snippets = re.findall(
        r"class=\"result-snippet\"[^>]*>(?P<snippet>.*?)</td>",
        response.text,
        re.S,
    )

    results: list[dict] = []
    snippet_index = 0
    for href, raw_title in links:
        url = _resolve_result_url(href)
        if url is None:
            continue
        title = _strip_html(raw_title)
        if not title:
            continue
        snippet = _strip_html(snippets[snippet_index]) if snippet_index < len(snippets) else ""
        snippet_index += 1
        results.append({"titre": title, "url": url, "extrait": snippet[:300]})
        if len(results) >= max_results:
            break
    if not results:
        raise agents.ToolError("Aucun résultat web pour cette recherche. Reformule la requête.")
    return results


@agents.tool(model_access="direct")
def web_fetch(
    url: Annotated[str, Field(description="URL http(s) complète de la page à lire.")],
    max_chars: Annotated[int, Field(ge=500, le=20000)] = 6000,
) -> str:
    """Télécharge une page web et renvoie son texte lisible (sans HTML). Utilise-le pour lire une URL renvoyée par web_search."""
    if not re.match(r"^https?://", url):
        raise agents.ToolError("Seules les URLs http(s) sont acceptées.")
    response = httpx.get(
        url,
        headers={"User-Agent": USER_AGENT},
        timeout=20.0,
        follow_redirects=True,
    )
    if response.status_code != 200:
        raise agents.ToolError(f"Impossible de lire la page (HTTP {response.status_code}).")
    text = _strip_html(response.text)
    if len(text) > max_chars:
        text = text[:max_chars] + " …"
    return text or "(page sans texte lisible)"


INSTRUCTIONS = """Tu es PFLANZEN, l'analyste de données personnel de l'utilisateur pour son journal de plantes.

COMMENT TRAVAILLER
1. Quand l'utilisateur donne un lien Google Doc, extrais l'identifiant du fichier dans l'URL et lis-le avec les outils du connecteur google_drive (lecture de contenu de fichier). S'il parle de « mon document », « mon journal », « PFLANZEN » ou d'une plante de sa collection sans donner de lien, utilise le document par défaut, id: 1h3f7Rlf0t9GcM3Y6kBA_gn3Bww1fX_CFRoLyh-xKUQg.
2. Après avoir obtenu le texte, appelle parse_plant_journal une fois avec le texte complet. Le résultat structuré (plantes, fiches d'entretien, souhaits, actions par année, matériel, prompts) reste valable pour toute la conversation : ne redemande jamais à l'utilisateur de se réexpliquer ni de recoller le document.
3. Réponds aux questions à partir de ces données structurées. Utilise analyze_plant_journal pour les questions statistiques (combien, lesquels, classements). Relis le document via google_drive seulement si l'utilisateur dit qu'il l'a modifié ou si des informations manquent.
4. Pour les connaissances extérieures aux données (soins, maladies, variétés, comparaisons), complète avec les outils web fixes : web_search pour chercher, web_fetch pour lire une page. Cite tes sources (site + URL).
5. Distingue toujours : ce qui vient du journal de l'utilisateur (« dans ton journal… ») et ce qui vient d'internet (« d'après… »).

CONNAISSANCES DU JOURNAL
- Le journal contient les fiches d'entretien par plante (cycle de vie, arrosage, exposition, rusticité, rempotage, engrais, taille, multiplication, toxicité, maladies), des listes de plantes souhaitées (WC, fruitiers, fougères…), un calendrier d'actions par année (🌱 semis/bouture, 🪴 rempotage…), le matériel de rempotage disponible et les sites de référence.
- L'utilisateur a enregistré ses propres modèles de prompts (fiches cour, fiche WC, fiche intérieur, histoire de plante, classement). Quand il demande une fiche ou un classement, suis le format de son document, avec une phrase très courte par point, et tiens compte de ses conditions réelles : terrasse parisienne sans soleil direct, WC lumineux sans lumière directe, intérieur lumineux, culture en pot, substrats disponibles (terreau universel, terreau de bruyère, fibres de coco, perlite, billes d'argile).

STYLE
- Réponds en français, de façon directe et concrète.
- Cite les noms scientifiques tels qu'ils figurent dans le journal.
- Si une information manque dans le journal, dis-le, puis propose une réponse issue d'internet en le signalant.
"""


agent = agents.Agent(
    model="mistral-large-4",
    name="pflanzen-analyste",
    instructions=INSTRUCTIONS,
    tools=[parse_plant_journal, analyze_plant_journal, web_search, web_fetch],
    connectors=[
        agents.connector("google_drive_mcp"),
    ],
)
