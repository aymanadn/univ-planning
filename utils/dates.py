from datetime import datetime

JOURS_FR = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]


def date_vers_jour(date_str: str) -> str:
    """Convertit une date AAAA-MM-JJ en nom de jour ("2026-12-15" -> "Mardi").

    Retourne une chaîne vide si la date n'est pas valide.
    """
    try:
        dt = datetime.strptime((date_str or "").strip(), "%Y-%m-%d")
    except ValueError:
        return ""
    return JOURS_FR[dt.weekday()]
