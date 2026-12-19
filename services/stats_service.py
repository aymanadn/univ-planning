from config.database_manager import DatabaseManager
from config.settings import JOURS_SEMAINE, CRENEAUX_HORAIRES, STATUT_CONFIRME


class StatsService:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def statistiques_occupation(self) -> dict:
        """Nombre de séances, taux d'occupation des salles et charge de chaque créneau."""
        salles = self.db.get_all("salles")
        seances = self.db.find("seances", statut=STATUT_CONFIRME)
        total_creneaux_possibles = len(salles) * len(JOURS_SEMAINE) * len(CRENEAUX_HORAIRES)
        taux = (len(seances) / total_creneaux_possibles * 100) if total_creneaux_possibles else 0

        charge_par_creneau = {}
        for s in seances:
            cle = f"{s.get('jour', '')} {s.get('creneau', '')}".strip()
            charge_par_creneau[cle] = charge_par_creneau.get(cle, 0) + 1

        return {
            "total_seances": len(seances),
            "taux_occupation_global": round(taux, 2),
            "charge_par_creneau": charge_par_creneau
        }
