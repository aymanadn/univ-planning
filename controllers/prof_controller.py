import uuid
from datetime import date
from config.database_manager import DatabaseManager
from config.settings import JOURS_SEMAINE, CRENEAUX_HORAIRES, STATUT_CONFIRME
from models.utilisateur import Enseignant
from services.room_finder import RoomFinder
from services.scheduler_service import SchedulerService
from utils.dates import date_vers_jour


class ProfController:
    def __init__(self, db: DatabaseManager, enseignant: Enseignant):
        self.db = db
        self.prof = enseignant
        self.room_finder = RoomFinder(db)
        self.scheduler = SchedulerService(db)

    def consulter_emploi_du_temps(self) -> list:
        """Retourne toutes les séances confirmées de l'enseignant."""
        return self.db.find("seances", enseignant_id=self.prof.enseignant_id, statut=STATUT_CONFIRME)

    def rechercher_salle(self, jour: str, creneau: str, capacite_min: int, equipements: list) -> list:
        """Recherche une salle vacante selon des critères."""
        return self.room_finder.rechercher_salles_libres(jour, creneau, capacite_min, equipements)

    def demander_reservation(self, groupe_id: str, salle_id: str, date_res: str, creneau: str, motif: str) -> tuple[bool, str]:
        """Soumet une demande de réservation ponctuelle (ex : rattrapage) à l'administrateur."""
        groupe_id, salle_id = (groupe_id or "").strip(), (salle_id or "").strip()
        date_res, motif = (date_res or "").strip(), (motif or "").strip()

        if not all([groupe_id, salle_id, date_res, creneau, motif]):
            return False, "Veuillez remplir tous les champs de la demande."
        if not self.db.get_by_id("groupes", groupe_id) or not self.db.get_by_id("salles", salle_id):
            return False, "Groupe ou salle introuvable."
        if creneau not in CRENEAUX_HORAIRES:
            return False, "Créneau invalide."
        if date_vers_jour(date_res) not in JOURS_SEMAINE:
            return False, "Date invalide : choisissez un jour du lundi au samedi."
        if date_res < date.today().isoformat():
            return False, "La date de rattrapage est déjà passée."

        res_id = f"RES_{uuid.uuid4().hex[:6].upper()}"
        nouvelle_res = {
            "id": res_id,
            "enseignant_id": self.prof.enseignant_id,
            "groupe_id": groupe_id,
            "salle_id": salle_id,
            "date": date_res,
            "creneau": creneau,
            "motif": motif,
            "statut": "en_attente"
        }
        self.db.insert("reservations", nouvelle_res)
        return True, f"Demande {res_id} enregistrée (en attente de validation par l'administrateur)."

    def signaler_indisponibilite_et_reajuster(
        self,
        jour: str,
        creneau: str,
        motif: str,
        type_indispo: str = "recurrente",
        date_specifique: str = None
    ) -> tuple[bool, str]:
        """Enregistre l'indisponibilité et déplace automatiquement toute séance impactée vers un créneau libre."""
        if jour not in JOURS_SEMAINE or creneau not in CRENEAUX_HORAIRES:
            return False, "Jour ou créneau invalide."

        deja_declaree = self.db.find(
            "disponibilites", enseignant_id=self.prof.enseignant_id, jour=jour, creneau=creneau, statut="indisponible"
        )
        if deja_declaree:
            return False, f"Une indisponibilité est déjà enregistrée le {jour} ({creneau})."

        ind_id = f"DISP_{uuid.uuid4().hex[:6].upper()}"
        self.db.insert("disponibilites", {
            "id": ind_id,
            "enseignant_id": self.prof.enseignant_id,
            "jour": jour,
            "creneau": creneau,
            "statut": "indisponible",
            "type": type_indispo,
            "date_specifique": date_specifique,
            "motif": (motif or "").strip()
        })

        seances_impactees = self.db.find(
            "seances", enseignant_id=self.prof.enseignant_id, jour=jour, creneau=creneau, statut=STATUT_CONFIRME
        )
        if not seances_impactees:
            return True, "Indisponibilité enregistrée. Aucune séance n'était prévue sur ce créneau."

        messages = []
        for seance in seances_impactees:
            groupe = self.db.get_by_id("groupes", seance.get("groupe_id"))
            matiere = self.db.get_by_id("matieres", seance.get("matiere_id"))
            effectif = groupe.get("effectif", 20) if groupe else 20
            grp_id = seance.get("groupe_id")
            type_seance = str(seance.get("type_seance", "")).upper()
            equipements = []
            if matiere and type_seance == "TP":
                equipements = matiere.get("equipements_requis_tp", [])
            elif matiere and type_seance in ("CM", "COURS"):
                equipements = matiere.get("equipements_requis_cm", [])

            deplacee = False
            for j in JOURS_SEMAINE:
                for c in CRENEAUX_HORAIRES:
                    if j == jour and c == creneau:
                        continue
                    salle = self.scheduler.trouver_meilleure_salle(
                        j, c, effectif, equipements, self.prof.enseignant_id, grp_id
                    )
                    if salle:
                        self.db.update("seances", seance["id"], {
                            "jour": j,
                            "creneau": c,
                            "salle_id": salle["id"]
                        })
                        messages.append(f"Séance {seance['id']} déplacée au {j} ({c}) en salle {salle['nom']}.")
                        deplacee = True
                        break
                if deplacee:
                    break

            if not deplacee:
                self.db.update("seances", seance["id"], {"statut": "a_replanifier"})
                messages.append(f"Séance {seance['id']} mise en attente (aucun créneau de remplacement libre).")

        return True, "Indisponibilité enregistrée. " + " | ".join(messages)
