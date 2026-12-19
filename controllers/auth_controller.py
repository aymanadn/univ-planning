from typing import Optional
from config.database_manager import DatabaseManager
from models.utilisateur import (
    Utilisateur,
    Administrateur,
    Enseignant,
    Etudiant
)
from utils.securite import hacher_mot_de_passe, verifier_mot_de_passe


class AuthController:

    def __init__(self, db: DatabaseManager):
        self.db = db

    def se_connecter(
        self,
        email: str,
        mot_de_passe: str
    ) -> tuple[bool, str, Optional[Utilisateur]]:
        """Vérifie l'email et le mot de passe, puis retourne l'utilisateur connecté."""
        if not isinstance(email, str) or not email.strip():
            return False, "Veuillez saisir un email valide.", None
        if not isinstance(mot_de_passe, str) or not mot_de_passe:
            return False, "Veuillez saisir votre mot de passe.", None

        email_nettoye = email.strip().lower()
        user_data = next(
            (
                u for u in self.db.get_all("utilisateurs")
                if isinstance(u, dict)
                and str(u.get("email", "")).strip().lower() == email_nettoye
            ),
            None
        )

        # Même message dans les deux cas pour ne pas indiquer quels emails existent
        if user_data is None or not verifier_mot_de_passe(user_data.get("mot_de_passe", ""), mot_de_passe):
            return False, "Email ou mot de passe incorrect.", None

        return self._construire_utilisateur(user_data)

    def charger_utilisateur(self, user_id: str) -> Optional[Utilisateur]:
        """Recharge l'utilisateur à partir de l'id gardé en session."""
        user_data = self.db.get_by_id("utilisateurs", user_id)
        if not user_data:
            return None
        succes, _, user = self._construire_utilisateur(user_data)
        return user if succes else None

    def _construire_utilisateur(self, user_data: dict) -> tuple[bool, str, Optional[Utilisateur]]:
        """Crée l'objet Administrateur, Enseignant ou Etudiant correspondant au rôle."""
        role = str(user_data.get("role", "")).strip().lower()
        infos = {
            "id": user_data["id"],
            "nom": user_data.get("nom", ""),
            "prenom": user_data.get("prenom", ""),
            "email": user_data.get("email", ""),
            "mot_de_passe": user_data.get("mot_de_passe", ""),
        }

        if role == "administrateur":
            user_obj = Administrateur(**infos)
        elif role == "enseignant":
            prof_list = self.db.find("enseignants", utilisateur_id=user_data["id"])
            if not prof_list:
                return False, "Profil enseignant introuvable dans la base.", None
            prof_data = prof_list[0]
            user_obj = Enseignant(
                **infos,
                enseignant_id=prof_data["id"],
                departement=prof_data.get("departement", ""),
                specialite=prof_data.get("specialite", ""),
                matieres_ids=prof_data.get("matieres_ids", [])
            )
        elif role == "etudiant":
            etu_list = self.db.find("etudiants", utilisateur_id=user_data["id"])
            if not etu_list:
                return False, "Profil étudiant introuvable dans la base.", None
            etu_data = etu_list[0]
            user_obj = Etudiant(
                **infos,
                etudiant_id=etu_data["id"],
                cne=etu_data.get("cne", ""),
                filiere_id=etu_data.get("filiere_id", ""),
                groupe_id=etu_data.get("groupe_id", "")
            )
        else:
            return False, f"Rôle inconnu : {role}", None

        return True, f"Bienvenue {user_obj.nom_complet()} ({role})", user_obj

    def changer_mot_de_passe(self, user_id: str, ancien_mdp: str, nouveau_mdp: str) -> tuple[bool, str]:
        user = self.db.get_by_id("utilisateurs", user_id)
        if not user:
            return False, "Utilisateur introuvable."
        if not verifier_mot_de_passe(user.get("mot_de_passe", ""), ancien_mdp):
            return False, "L'ancien mot de passe est incorrect."
        if len(nouveau_mdp or "") < 4:
            return False, "Le nouveau mot de passe doit contenir au moins 4 caractères."
        self.db.update("utilisateurs", user_id, {"mot_de_passe": hacher_mot_de_passe(nouveau_mdp)})
        return True, "Mot de passe mis à jour avec succès."

    def se_deconnecter(self, session) -> None:
        """Termine la session de l'utilisateur connecté."""
        session.clear()
