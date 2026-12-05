import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import analyze_journal, parse_journal  # noqa: E402

DOC_SAMPLE = """\
PFLANZEN\r
Prompt.        4\r
MES PLANTES\r
________________\r
Alocasia Ninja (Alocasia 'Ninja', Oreille d’éléphant noire). \r
* 🌍\u200b : Vivace (pérenne en intérieur). 40 cm à 1 m de haut.\r
* 💧 : Garde le substrat légèrement humide, sans excès.\r
* ☀️:  Lumière indirecte brillante.\r
* 🌡️ : Non rustique (gel < 0°C la tue) : à rentrer en hiver à Paris.\r
* 🪴 : Tous les 2-3 ans. Mélange aéré : 50% terreau, 30% perlite, 20% fibre de coco.\r
* 🧪: Engrais liquide, 1 fois/mois au printemps-été.\r
* ✂️ : Couper les feuilles mortes.\r
* 🌱: Bouturage possible au printemps.\r
* 🚨: Toxique en cas d'ingestion.\r
* 🐛: Araignées rouges et cochenilles.\r
________________\r
Pilea peperomiodes diels (plante à monnaie de Chine). \r
* Noms communs : plante pancake, plante des missionnaires\r
* Pérenne ? : plante vivace pérenne, persistante en intérieur.\r
* Gabarit : 20 à 30 cm de haut.\r
* Durée de vie : 10 ans et plus.\r
* Arrosage : laisser sécher la couche superficielle du terreau.\r
* Exposition : lumière vive sans soleil direct.\r
* Rusticité : non rustique, à protéger en dessous de 10 °C.\r
* Rempotage : tous les 2 à 3 ans, au printemps.\r
* Substrat : 2 parts terreau / 1 part fibre de coco / 1 part perlite.\r
* Engrais : engrais liquide tous les 15 jours, avril à septembre.\r
* Bouturage : très facile par les rejets.\r
* Toxicité : non toxique pour l'homme et les animaux.\r
* Maladies/parasites : cochenilles farineuses et araignées rouges.\r
________________\r
Liste des actions par année.\r
2027.\r
* 🌱 - Gynura aurantiaca : bouture printemps.\r
* 🌱 - Lunaria annua : semis (printemps)\r
2028.\r
* 🪴 : Gynura aurantiaca : rempotage.\r
* 🪴 : Nephrolepis exaltata 'Fluffy Ruffle' : rempotage.\r
________________\r
Matériel\r
* Terreau universel.\r
* Perlite.\r
* Billes d’argile.\r
________________\r
Sites web.\r
https://www.mesarbustes.fr/\r
________________\r
Fiche WC\r
Donne des informations principales à savoir sur l'entretien de XXX concernant : ses noms communs, si c'est une plante pérenne, son gabarit, sa durée de vie, l'arrosage, l'exposition, la rusticité, le rempotage. Pour chaque point une phrase très courte. La plante poussera dans des toilettes sans lumière directe mais lumineuses en pot.\r
________________\r
Liste de plante de WC que je veux : \r
* Spathiphyllum 'Petite' (ou 'Torelli') — le meilleur choix.\r
* Peperomia rotundifolia\r
* Fittonia\r
"""


def test_parse_journal_plants() -> None:
    journal = parse_journal(DOC_SAMPLE)

    assert journal["statistiques"]["nb_plantes"] == 2

    alocasia = next(
        plant for plant in journal["plantes"] if plant["nom_scientifique"].startswith("Alocasia")
    )
    assert alocasia["noms_communs"] == ["Alocasia 'Ninja'", "Oreille d’éléphant noire"]
    care = alocasia["entretien"]
    assert care["cycle_vie"].startswith("Vivace")
    assert "humide" in care["arrosage"]
    assert care["exposition"].startswith("Lumière indirecte")
    assert "non rustique" in care["rusticite"].lower()
    assert care["toxicite"].startswith("Toxique")
    assert care["maladies_parasites"].startswith("Araignées")

    pilea = next(
        plant for plant in journal["plantes"] if plant["nom_scientifique"].startswith("Pilea")
    )
    assert pilea["noms_communs"] == ["plante à monnaie de Chine", "plante pancake", "plante des missionnaires"]
    assert pilea["entretien"]["duree_vie"].startswith("10 ans")
    assert "non toxique" in pilea["entretien"]["toxicite"].lower()


def test_parse_journal_lists_and_metadata() -> None:
    journal = parse_journal(DOC_SAMPLE)

    assert journal["statistiques"]["nb_actions"] == 4
    assert journal["actions_par_annee"]["2027"] == [
        {"plante": "Gynura aurantiaca", "action": "bouture printemps", "type": "🌱"},
        {"plante": "Lunaria annua", "action": "semis (printemps)", "type": "🌱"},
    ]
    assert journal["actions_par_annee"]["2028"][1]["plante"] == "Nephrolepis exaltata 'Fluffy Ruffle'"

    assert journal["materiel"] == ["Terreau universel", "Perlite", "Billes d’argile"]
    assert journal["sites_web"] == ["https://www.mesarbustes.fr/"]

    wc_prompt = next(key for key in journal["prompts"] if key.lower().startswith("fiche wc"))
    assert "phrase très courte" in journal["prompts"][wc_prompt]

    wc_wishlist = next(entry for entry in journal["souhaits"] if "WC" in entry["liste"])
    assert wc_wishlist["plantes"][0].startswith("Spathiphyllum")
    assert journal["statistiques"]["nb_souhaits"] == 3
    assert journal["statistiques"]["annees"] == ["2027", "2028"]


def test_analyze_journal() -> None:
    journal = parse_journal(DOC_SAMPLE)
    stats = analyze_journal(journal)

    assert stats["nb_plantes"] == 2
    assert set(stats["plantes_a_proteger_du_gel"]) == {"Alocasia Ninja", "Pilea peperomiodes diels"}
    assert stats["plantes_toxiques"] == ["Alocasia Ninja"]
    assert stats["nb_actions_par_annee"] == {"2027": 2, "2028": 2}
    assert stats["materiel_disponible"] == ["Terreau universel", "Perlite", "Billes d’argile"]
