import uuid
from config.database_manager import DatabaseManager
from config.settings import JOURS_SEMAINE, CRENEAUX_HORAIRES, STATUT_CONFIRME
from services.conflict_detector import ConflictDetector


class SchedulerService:
    def __init__(self, db: DatabaseManager):
        self.db = db
        self.detector = ConflictDetector(db)

    def _conflit_hierarchie_groupe(self, jour: str, creneau: str, groupe: dict, groupes_filiere: list) -> bool:
        """Empêche un CM de chevaucher un TD/TP de la même filière (et inversement)."""
        seances_creneau = self.db.find("seances", jour=jour, creneau=creneau, statut=STATUT_CONFIRME)
        ids_occupes = {str(s.get("groupe_id")) for s in seances_creneau}

        if str(groupe.get("type", "")).upper() == "CM":
            tous_ids_filiere = {str(g.get("id")) for g in groupes_filiere}
            return bool(ids_occupes & tous_ids_filiere)
        else:
            ids_cm_filiere = {
                str(g.get("id")) for g in groupes_filiere
                if str(g.get("type", "")).upper() == "CM"
            }
            return bool(ids_occupes & ids_cm_filiere)

    def trouver_meilleure_salle(
        self,
        jour: str,
        creneau: str,
        effectif: int,
        equipements_requis: list,
        enseignant_id: str,
        groupe_id: str
    ):
        """Sélectionne la salle libre la plus adaptée (capacité minimale suffisante + équipements requis)."""
        salles = self.db.get_all("salles")
        salles_triees = sorted(salles, key=lambda s: int(s.get("capacite", 0)))
        eq_norm = [str(e).strip().lower() for e in (equipements_requis or []) if str(e).strip()]

        for salle in salles_triees:
            if int(salle.get("capacite", 0)) < int(effectif):
                continue
            eq_salle = [str(e).strip().lower() for e in salle.get("equipements", [])]
            if not all(eq in eq_salle for eq in eq_norm):
                continue

            libre, _ = self.detector.verifier_disponibilite(
                jour, creneau, salle["id"], enseignant_id, groupe_id
            )
            if libre:
                return salle
        return None

    def generer_emploi_du_temps(self, filiere_id: str, reinitialiser_filiere: bool = True) -> dict:
        """Génère automatiquement toutes les séances (CM, TD, TP) d'une filière sans chevauchement."""
        matieres = self.db.find("matieres", filiere_id=filiere_id)
        groupes = self.db.find("groupes", filiere_id=filiere_id)
        ids_groupes_filiere = {str(g.get("id")) for g in groupes}

        if reinitialiser_filiere:
            seances_restantes = [
                s for s in self.db.get_all("seances")
                if str(s.get("groupe_id")) not in ids_groupes_filiere
                and s.get("filiere_id") != filiere_id
            ]
            self.db.save_all("seances", seances_restantes)

        seances_creees = []
        echecs = []

        for matiere in matieres:
            enseignant_id = matiere.get("enseignant_id")
            if not enseignant_id:
                echecs.append(f"{matiere.get('nom', matiere['id'])} : aucun enseignant affecté")
                continue

            types_a_planifier = [
                ("CM", int(matiere.get("heures_cm", 0)), matiere.get("equipements_requis_cm", [])),
                ("TD", int(matiere.get("heures_td", 0)), []),
                ("TP", int(matiere.get("heures_tp", 0)), matiere.get("equipements_requis_tp", [])),
            ]

            for type_seance, heures, equipements in types_a_planifier:
                if heures <= 0:
                    continue
                nb_creneaux = max(1, heures // 2)
                # Un groupe sans type (classe unique) suit le CM, les TD et les TP
                groupes_cibles = [
                    g for g in groupes if str(g.get("type", "")).upper() == type_seance
                ] or [g for g in groupes if not g.get("type")]

                for groupe in groupes_cibles:
                    jours_deja_pris = set()
                    for _ in range(nb_creneaux):
                        placee = False
                        # Privilégier d'abord les jours où cette matière n'est pas encore programmée
                        ordre_jours = [j for j in JOURS_SEMAINE if j not in jours_deja_pris] + [
                            j for j in JOURS_SEMAINE if j in jours_deja_pris
                        ]
                        for jour in ordre_jours:
                            for creneau in CRENEAUX_HORAIRES:
                                if self._conflit_hierarchie_groupe(jour, creneau, groupe, groupes):
                                    continue
                                salle = self.trouver_meilleure_salle(
                                    jour,
                                    creneau,
                                    groupe.get("effectif", 25),
                                    equipements,
                                    enseignant_id,
                                    groupe["id"],
                                )
                                if salle:
                                    nouvelle_seance = {
                                        "id": f"SEA_{uuid.uuid4().hex[:6].upper()}",
                                        "filiere_id": filiere_id,
                                        "matiere_id": matiere["id"],
                                        "enseignant_id": enseignant_id,
                                        "groupe_id": groupe["id"],
                                        "salle_id": salle["id"],
                                        "type_seance": type_seance,
                                        "jour": jour,
                                        "creneau": creneau,
                                        "statut": STATUT_CONFIRME,
                                    }
                                    self.db.insert("seances", nouvelle_seance)
                                    seances_creees.append(nouvelle_seance)
                                    jours_deja_pris.add(jour)
                                    placee = True
                                    break
                            if placee:
                                break
                        if not placee:
                            echecs.append(f"{matiere.get('nom', matiere['id'])} ({type_seance}) - {groupe.get('nom', groupe['id'])}")

        return {"creees": len(seances_creees), "echecs": echecs}
