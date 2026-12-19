import uuid
from config.database_manager import DatabaseManager
from config.settings import JOURS_SEMAINE, STATUT_CONFIRME
from services.conflict_detector import ConflictDetector
from services.scheduler_service import SchedulerService
from services.stats_service import StatsService
from utils.dates import date_vers_jour
from utils.securite import hacher_mot_de_passe


class AdminController:
    def __init__(self, db: DatabaseManager):
        self.db = db
        self.scheduler = SchedulerService(db)
        self.detector = ConflictDetector(db)
        self.stats = StatsService(db)

    def _seances_confirmees(self) -> list:
        return self.db.find("seances", statut=STATUT_CONFIRME)

    def lancer_generation_edt(self, filiere_id: str) -> dict:
        return self.scheduler.generer_emploi_du_temps(filiere_id)

    def ajouter_salle(self, id: str, nom: str, type_salle: str, capacite: int, equipements: list) -> tuple[bool, str]:
        id = (id or "").strip()
        nom = (nom or "").strip()
        if not id or not nom:
            return False, "L'identifiant et le nom de la salle sont obligatoires."
        if capacite <= 0:
            return False, "La capacité doit être supérieure à 0."
        if self.db.get_by_id("salles", id):
            return False, f"Une salle avec l'identifiant {id} existe déjà."

        self.db.insert("salles", {
            "id": id,
            "nom": nom,
            "type": type_salle,
            "capacite": capacite,
            "equipements": equipements,
            "plages_bloquees": []
        })
        return True, f"Salle {nom} ajoutée avec succès."

    def bloquer_plage_salle(self, salle_id: str, jour: str, creneau: str, motif: str) -> bool:
        salle = self.db.get_by_id("salles", salle_id)
        if not salle:
            return False
        salle.setdefault("plages_bloquees", []).append({"jour": jour, "creneau": creneau, "motif": motif})
        return self.db.update("salles", salle_id, {"plages_bloquees": salle["plages_bloquees"]})

    def ajouter_referentiel(self, type_ref: str, id: str, nom: str, filiere_id: str = "",
                            effectif: str = "", enseignant_id: str = "",
                            heures_cm: str = "", heures_td: str = "", heures_tp: str = "") -> tuple[bool, str]:
        """Ajoute une filière, un groupe ou une matière."""
        type_ref = (type_ref or "").strip()
        id, nom = (id or "").strip(), (nom or "").strip()
        filiere_id = (filiere_id or "").strip()

        tables = {
            "filiere": ("filieres", "Filière", "ajoutée"),
            "groupe": ("groupes", "Groupe", "ajouté"),
            "matiere": ("matieres", "Matière", "ajoutée"),
        }
        if type_ref not in tables:
            return False, "Type de référentiel invalide."
        table, libelle, accord = tables[type_ref]

        if not id or not nom:
            return False, "L'identifiant et le nom sont obligatoires."
        if any(str(x.get("id", "")).strip().lower() == id.lower() for x in self.db.get_all(table)):
            return False, f"{libelle} {id} existe déjà."
        if type_ref != "filiere" and not self.db.get_by_id("filieres", filiere_id):
            return False, "Veuillez choisir une filière existante."

        try:
            if type_ref == "filiere":
                element = {"id": id, "nom": nom, "code": id.replace("FIL_", "")}
            elif type_ref == "groupe":
                element = {"id": id, "nom": nom, "filiere_id": filiere_id, "effectif": int(effectif or 0)}
                if element["effectif"] <= 0:
                    return False, "L'effectif du groupe doit être supérieur à 0."
            else:
                if not self.db.get_by_id("enseignants", enseignant_id):
                    return False, "Veuillez choisir un enseignant pour la matière."
                element = {
                    "id": id,
                    "nom": nom,
                    "filiere_id": filiere_id,
                    "enseignant_id": enseignant_id,
                    "heures_cm": int(heures_cm or 0),
                    "heures_td": int(heures_td or 0),
                    "heures_tp": int(heures_tp or 0),
                    "equipements_requis_cm": [],
                    "equipements_requis_tp": [],
                }
        except ValueError:
            return False, "L'effectif et les heures doivent être des nombres entiers."

        self.db.insert(table, element)
        return True, f"{libelle} {nom} {accord}."

    # --- Gestion des comptes étudiants et enseignants ---
    def lister_etudiants(self) -> list:
        users = {str(u.get("id")): u for u in self.db.get_all("utilisateurs")}
        filieres = {str(f.get("id")): f.get("nom", f.get("id")) for f in self.db.get_all("filieres")}
        groupes = {str(g.get("id")): g.get("nom", g.get("id")) for g in self.db.get_all("groupes")}
        resultat = []
        for etu in self.db.get_all("etudiants"):
            u = users.get(str(etu.get("utilisateur_id")), {})
            resultat.append({
                "id": etu.get("id"),
                "utilisateur_id": etu.get("utilisateur_id"),
                "nom": u.get("nom", ""),
                "prenom": u.get("prenom", ""),
                "email": u.get("email", ""),
                "cne": etu.get("cne", ""),
                "filiere_nom": filieres.get(str(etu.get("filiere_id")), etu.get("filiere_id", "")),
                "groupe_nom": groupes.get(str(etu.get("groupe_id")), etu.get("groupe_id", "")),
            })
        return resultat

    def lister_enseignants(self) -> list:
        users = {str(u.get("id")): u for u in self.db.get_all("utilisateurs")}
        resultat = []
        for ens in self.db.get_all("enseignants"):
            u = users.get(str(ens.get("utilisateur_id")), {})
            resultat.append({
                "id": ens.get("id"),
                "utilisateur_id": ens.get("utilisateur_id"),
                "nom": u.get("nom", ""),
                "prenom": u.get("prenom", ""),
                "email": u.get("email", ""),
                "departement": ens.get("departement", ""),
                "specialite": ens.get("specialite", ""),
            })
        return resultat

    def _verifier_compte(self, nom: str, prenom: str, email: str, mot_de_passe: str) -> str:
        """Retourne un message d'erreur, ou une chaîne vide si les champs sont corrects."""
        if not nom or not prenom or not email or not mot_de_passe:
            return "Erreur : le nom, le prénom, l'email et le mot de passe sont obligatoires."
        if "@" not in email:
            return "Erreur : l'adresse email n'est pas valide."
        if len(mot_de_passe) < 4:
            return "Erreur : le mot de passe doit contenir au moins 4 caractères."
        if any(str(u.get("email", "")).strip().lower() == email for u in self.db.get_all("utilisateurs")):
            return "Erreur : cet email est déjà utilisé par un autre compte."
        return ""

    def _creer_utilisateur(self, nom: str, prenom: str, email: str, mot_de_passe: str, role: str) -> str:
        uid = f"U_{uuid.uuid4().hex[:5].upper()}"
        self.db.insert("utilisateurs", {
            "id": uid,
            "nom": nom,
            "prenom": prenom,
            "email": email,
            "mot_de_passe": hacher_mot_de_passe(mot_de_passe),
            "role": role
        })
        return uid

    def ajouter_etudiant(self, nom: str, prenom: str, email: str, mot_de_passe: str, cne: str, filiere_id: str, groupe_id: str) -> tuple[bool, str]:
        nom, prenom = (nom or "").strip(), (prenom or "").strip()
        email = (email or "").strip().lower()
        mot_de_passe = (mot_de_passe or "").strip()
        cne = (cne or "").strip().upper()
        filiere_id, groupe_id = (filiere_id or "").strip(), (groupe_id or "").strip()

        erreur = self._verifier_compte(nom, prenom, email, mot_de_passe)
        if erreur:
            return False, erreur
        if not cne:
            return False, "Erreur : le CNE est obligatoire."
        if any(str(e.get("cne", "")).strip().upper() == cne for e in self.db.get_all("etudiants")):
            return False, "Erreur : ce CNE existe déjà."

        groupe = self.db.get_by_id("groupes", groupe_id)
        if not groupe or groupe.get("filiere_id") != filiere_id:
            return False, "Erreur : le groupe choisi n'appartient pas à cette filière."

        uid = self._creer_utilisateur(nom, prenom, email, mot_de_passe, "etudiant")
        self.db.insert("etudiants", {
            "id": f"ETU_{uuid.uuid4().hex[:5].upper()}",
            "utilisateur_id": uid,
            "cne": cne,
            "filiere_id": filiere_id,
            "groupe_id": groupe_id
        })
        return True, f"Compte étudiant créé pour {prenom} {nom}."

    def ajouter_enseignant(self, nom: str, prenom: str, email: str, mot_de_passe: str, departement: str, specialite: str) -> tuple[bool, str]:
        nom, prenom = (nom or "").strip(), (prenom or "").strip()
        email = (email or "").strip().lower()
        mot_de_passe = (mot_de_passe or "").strip()

        erreur = self._verifier_compte(nom, prenom, email, mot_de_passe)
        if erreur:
            return False, erreur

        uid = self._creer_utilisateur(nom, prenom, email, mot_de_passe, "enseignant")
        self.db.insert("enseignants", {
            "id": f"ENS_{uuid.uuid4().hex[:5].upper()}",
            "utilisateur_id": uid,
            "departement": (departement or "").strip(),
            "specialite": (specialite or "").strip(),
            "matieres_ids": []
        })
        return True, f"Compte enseignant créé pour {prenom} {nom}."

    def supprimer_utilisateur(self, utilisateur_id: str, admin_connecte_id: str) -> tuple[bool, str]:
        uid_str = str(utilisateur_id)
        if uid_str == str(admin_connecte_id):
            return False, "Vous ne pouvez pas supprimer votre propre compte."
        if not self.db.get_by_id("utilisateurs", uid_str):
            return False, "Compte introuvable."

        # Un enseignant qui a encore des cours planifiés laisserait des séances sans enseignant
        for ens in self.db.find("enseignants", utilisateur_id=uid_str):
            nb = len(self.db.find("seances", enseignant_id=ens.get("id")))
            if nb:
                return False, f"Suppression impossible : cet enseignant a encore {nb} séance(s) planifiée(s)."

        self.db.delete("utilisateurs", uid_str)
        etudiants = [e for e in self.db.get_all("etudiants") if str(e.get("utilisateur_id")) != uid_str]
        self.db.save_all("etudiants", etudiants)
        enseignants = [e for e in self.db.get_all("enseignants") if str(e.get("utilisateur_id")) != uid_str]
        self.db.save_all("enseignants", enseignants)

        return True, "Compte supprimé avec succès."

    # --- Réservations et statistiques ---
    def lister_demandes_reservation(self) -> list:
        return self.db.find("reservations", statut="en_attente")

    def traiter_reservation(self, reservation_id: str, decision: str) -> tuple[bool, str]:
        res = self.db.get_by_id("reservations", reservation_id)
        if not res:
            return False, "Réservation introuvable."
        if res.get("statut") != "en_attente":
            return False, "Cette réservation a déjà été traitée."

        decision_clean = (decision or "").strip().lower()
        if decision_clean not in ("validee", "rejetee"):
            return False, "Décision invalide."

        if decision_clean == "rejetee":
            self.db.update("reservations", reservation_id, {"statut": "rejetee"})
            return True, "Réservation rejetée."

        jour = date_vers_jour(res.get("date", ""))
        if jour not in JOURS_SEMAINE:
            return False, "Date de réservation invalide (les cours ont lieu du lundi au samedi)."

        creneau = res.get("creneau", "")
        salle_id = res.get("salle_id", "")
        enseignant_id = res.get("enseignant_id", "")
        groupe_id = res.get("groupe_id", "")
        groupe = self.db.get_by_id("groupes", groupe_id) or {}

        libre, message = self.detector.verifier_tout(
            salle_id, enseignant_id, groupe_id, jour, creneau,
            effectif_requis=groupe.get("effectif", 0)
        )
        if not libre:
            return False, f"Conflit détecté le {jour} ({creneau}) : {message}"

        self.db.update("reservations", reservation_id, {"statut": "validee"})
        self.db.insert("seances", {
            "id": f"RAT_{uuid.uuid4().hex[:6].upper()}",
            "filiere_id": (groupe.get("filiere_id") or "").strip(),
            "jour": jour,
            "creneau": creneau,
            "type_seance": "Rattrapage",
            "matiere_id": "",
            "libelle": res.get("motif") or "Rattrapage",
            "enseignant_id": enseignant_id,
            "groupe_id": groupe_id,
            "salle_id": salle_id,
            "statut": STATUT_CONFIRME,
        })
        return True, "Réservation validée et ajoutée à l'emploi du temps."

    def statistiques_occupation(self) -> dict:
        return self.stats.statistiques_occupation()
