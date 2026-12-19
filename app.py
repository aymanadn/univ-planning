import os
import secrets
import shutil
import uuid
from datetime import datetime

from flask import Flask, redirect, render_template, request, send_file, session, url_for

from config.database_manager import DatabaseManager
from config.settings import (
    BACKUP_DIR,
    CRENEAUX_HORAIRES,
    DB_DIR,
    JOURS_SEMAINE,
    STATUT_CONFIRME,
)
from controllers.admin_controller import AdminController
from controllers.auth_controller import AuthController
from controllers.etud_controller import EtudController
from controllers.prof_controller import ProfController
from services.conflict_detector import ConflictDetector
from services.export_service import ExportService

app = Flask(__name__)
# Sans variable d'environnement, une clé aléatoire est générée à chaque lancement
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

db = DatabaseManager(db_folder=DB_DIR)
auth_ctrl = AuthController(db)
export_service = ExportService(db)

# Fenêtre pywebview, renseignée par main.py quand l'application est lancée en mode bureau
main_window = None

FORMATS_EXPORT = {
    "pdf": ("pdf", "Fichiers PDF (*.pdf)"),
    "excel": ("xlsx", "Fichiers Excel (*.xlsx)"),
    "image": ("png", "Images PNG (*.png)"),
}


# --- Fonctions utilitaires ---

def sauvegarder_collection(table: str, items: list) -> None:
    """Enregistre toute une collection (liste de dictionnaires) dans database/<table>.json."""
    db.save_all(table, items)


def _dedupliquer_par_id(items: list) -> list:
    """Retire les doublons d'identifiant pour ne pas afficher deux fois la même option."""
    vus = set()
    resultat = []
    for item in items:
        if not isinstance(item, dict):
            continue
        cle = str(item.get("id", "")).strip().lower()
        if cle and cle in vus:
            continue
        if cle:
            vus.add(cle)
        resultat.append(item)
    return resultat


def verifier_conflit_seance(jour, creneau, salle_id, enseignant_id, groupe_id, ignorer_seance_id=None):
    """Retourne un message de conflit, ou None si la séance peut être enregistrée."""
    for s in db.find("seances", statut=STATUT_CONFIRME):
        # En modification, la séance ne doit pas entrer en conflit avec elle-même
        if ignorer_seance_id and str(s.get("id")) == str(ignorer_seance_id):
            continue
        if s.get("jour") == jour and s.get("creneau") == creneau:
            if str(s.get("salle_id")) == str(salle_id):
                return f"Conflit Salle : la salle est déjà occupée le {jour} ({creneau})."
            if str(s.get("enseignant_id")) == str(enseignant_id):
                return f"Conflit Enseignant : l'enseignant a déjà un cours le {jour} ({creneau})."
            if str(s.get("groupe_id")) == str(groupe_id):
                return f"Conflit Groupe : le groupe a déjà une séance le {jour} ({creneau})."

    # Contrôles complémentaires : capacité, équipements, salle bloquée, indisponibilité de l'enseignant
    detecteur = ConflictDetector(db)
    groupe = db.get_by_id("groupes", groupe_id) or {}
    libre, message = detecteur.verifier_salle_disponible(
        salle_id, jour, creneau, groupe.get("effectif", 0), seance_ignoree_id=ignorer_seance_id
    )
    if not libre:
        return f"Conflit Salle : {message}"
    libre, message = detecteur.verifier_enseignant_disponible(
        enseignant_id, jour, creneau, seance_ignoree_id=ignorer_seance_id
    )
    if not libre:
        return f"Conflit Enseignant : {message}"
    return None

def _noms_utilisateurs() -> dict:
    return {
        str(u.get("id")): f"{u.get('prenom', '')} {u.get('nom', '')}".strip()
        for u in db.get_all("utilisateurs")
    }


def _noms_enseignants() -> dict:
    users = _noms_utilisateurs()
    return {
        str(e.get("id")): users.get(str(e.get("utilisateur_id")), e.get("id"))
        for e in db.get_all("enseignants")
    }


def _groupe_vers_filiere() -> dict:
    return {str(g.get("id")): (g.get("filiere_id") or "").strip() for g in db.get_all("groupes")}


def _filiere_de_seance(seance: dict, groupe_vers_filiere: dict) -> str:
    """Une séance garde sa filière, sinon on la retrouve à partir de son groupe."""
    return (seance.get("filiere_id") or "").strip() or groupe_vers_filiere.get(str(seance.get("groupe_id")), "")


def get_referentiels() -> dict:
    enseignants = [{"id": eid, "nom": nom} for eid, nom in _noms_enseignants().items()]
    return {
        "filieres": _dedupliquer_par_id(db.get_all("filieres")),
        "groupes": _dedupliquer_par_id(db.get_all("groupes")),
        "salles": _dedupliquer_par_id(db.get_all("salles")),
        "matieres": _dedupliquer_par_id(db.get_all("matieres")),
        "enseignants": _dedupliquer_par_id(enseignants),
    }


def enrichir_seances(seances: list) -> list:
    """Ajoute aux séances les noms lisibles (matière, salle, groupe, enseignant, filière)."""
    matieres = {str(m.get("id")): m.get("nom", m.get("id")) for m in db.get_all("matieres")}
    salles = {str(s.get("id")): s.get("nom", s.get("id")) for s in db.get_all("salles")}
    filieres = {str(f.get("id")): f.get("nom", f.get("id")) for f in db.get_all("filieres")}
    groupes = {str(g.get("id")): g for g in db.get_all("groupes")}
    profs = _noms_enseignants()

    res = []
    for s in seances:
        item = dict(s)
        grp = groupes.get(str(s.get("groupe_id")), {})
        fid = (s.get("filiere_id") or grp.get("filiere_id") or "").strip()
        item["filiere_id"] = fid
        item["filiere_nom"] = filieres.get(fid, fid)
        item["matiere_nom"] = matieres.get(str(s.get("matiere_id"))) or s.get("libelle") or "Non définie"
        item["salle_nom"] = salles.get(str(s.get("salle_id")), s.get("salle_id") or "Non définie")
        item["groupe_nom"] = grp.get("nom", s.get("groupe_id") or "Groupe non défini")
        item["enseignant_nom"] = profs.get(str(s.get("enseignant_id")), s.get("enseignant_id") or "Non défini")
        res.append(item)
    return res


def enrichir_demandes(demandes: list) -> list:
    salles = {str(s.get("id")): s.get("nom", s.get("id")) for s in db.get_all("salles")}
    groupes = {str(g.get("id")): g.get("nom", g.get("id")) for g in db.get_all("groupes")}
    profs = _noms_enseignants()

    res = []
    for d in demandes:
        item = dict(d)
        item["enseignant_nom"] = profs.get(str(d.get("enseignant_id")), d.get("enseignant_id", ""))
        item["groupe_nom"] = groupes.get(str(d.get("groupe_id")), d.get("groupe_id", ""))
        item["salle_nom"] = salles.get(str(d.get("salle_id")), d.get("salle_id", ""))
        res.append(item)
    return res


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return auth_ctrl.charger_utilisateur(user_id)


def utilisateur_avec_role(role: str):
    """Retourne l'utilisateur connecté s'il a le rôle demandé, sinon None."""
    user = get_current_user()
    if user and user.role == role:
        return user
    return None


def afficher_dashboard(user, **options):
    """Prépare les données du tableau de bord selon le rôle de l'utilisateur."""
    filiere_selectionnee = (options.get("filiere_selectionnee") or "").strip()
    stats, demandes, mes_demandes = None, [], []
    etudiants_liste, enseignants_liste, filieres_detaillees = [], [], []

    if user.role == "administrateur":
        admin_ctrl = AdminController(db)
        seances_confirmees = db.find("seances", statut=STATUT_CONFIRME)
        groupe_vers_filiere = _groupe_vers_filiere()

        seances = seances_confirmees
        if filiere_selectionnee:
            seances = [
                s for s in seances_confirmees
                if _filiere_de_seance(s, groupe_vers_filiere) == filiere_selectionnee
            ]

        toutes_enrichies = enrichir_seances(seances_confirmees)
        for f in db.get_all("filieres"):
            fid = str(f.get("id"))
            f_seances = [s for s in toutes_enrichies if s.get("filiere_id") == fid]
            filieres_detaillees.append({
                **f,
                "groupes": [g for g in db.get_all("groupes") if str(g.get("filiere_id")) == fid],
                "seances": f_seances,
                "nb_seances": len(f_seances),
            })

        stats = admin_ctrl.statistiques_occupation()
        demandes = enrichir_demandes(admin_ctrl.lister_demandes_reservation())
        etudiants_liste = admin_ctrl.lister_etudiants()
        enseignants_liste = admin_ctrl.lister_enseignants()
    elif user.role == "enseignant":
        seances = ProfController(db, user).consulter_emploi_du_temps()
        mes_demandes = enrichir_demandes(db.find("reservations", enseignant_id=user.enseignant_id))
    else:
        seances = EtudController(db, user).consulter_emploi_du_temps()

    return render_template(
        "dashboard.html",
        nom=user.nom_complet(),
        role=user.role,
        seances=enrichir_seances(seances),
        filieres=filieres_detaillees,
        stats=stats,
        demandes=demandes,
        mes_demandes=mes_demandes,
        etudiants_liste=etudiants_liste,
        enseignants_liste=enseignants_liste,
        msg=options.get("msg"),
        err=options.get("err"),
        jours=JOURS_SEMAINE,
        creneaux=CRENEAUX_HORAIRES,
        salles_trouvees=options.get("salles_trouvees"),
        jour_selectionne=options.get("jour_selectionne"),
        creneau_selectionne=options.get("creneau_selectionne"),
        filiere_selectionnee=filiere_selectionnee,
        ref=get_referentiels(),
    )


def retour_dashboard(ok: bool, message: str, **params):
    """Redirige vers le tableau de bord avec un message de succès ou d'erreur."""
    if ok:
        return redirect(url_for("dashboard", msg=message, **params))
    return redirect(url_for("dashboard", err=message, **params))


# --- Connexion ---

@app.route("/", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        mdp = request.form.get("mdp") or ""
        succes, message, user = auth_ctrl.se_connecter(email, mdp)
        if succes:
            session.clear()
            # Le mot de passe n'est jamais gardé dans la session
            session["user_id"] = user.id
            session["email"] = user.email
            session["role"] = user.role
            return redirect(url_for("dashboard"))
        error = message
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    auth_ctrl.se_deconnecter(session)
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))
    return afficher_dashboard(
        user,
        msg=request.args.get("msg"),
        err=request.args.get("err"),
        filiere_selectionnee=request.args.get("filiere_id"),
    )


# --- Administration ---

@app.route("/admin/backup")
def admin_backup():
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))
    os.makedirs(BACKUP_DIR, exist_ok=True)
    horodatage = datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copytree(DB_DIR, os.path.join(BACKUP_DIR, f"db_{horodatage}"))
    return retour_dashboard(True, f"Sauvegarde créée dans backups/db_{horodatage}")


@app.route("/admin/generer", methods=["POST"])
def admin_generer():
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))
    filiere_id = (request.form.get("filiere_id") or "").strip()
    if not db.get_by_id("filieres", filiere_id):
        return retour_dashboard(False, "Veuillez choisir une filière valide.")

    res = AdminController(db).lancer_generation_edt(filiere_id)
    if res["creees"] == 0 and not res["echecs"]:
        return retour_dashboard(
            False, "Aucune matière avec un volume horaire n'est définie pour cette filière.", filiere_id=filiere_id
        )

    message = f"{res['creees']} séance(s) générée(s) automatiquement."
    if res["echecs"]:
        message += f" Non placées : {' ; '.join(res['echecs'])}"
    return retour_dashboard(res["creees"] > 0, message, filiere_id=filiere_id)


@app.route("/admin/ajouter_seance", methods=["POST"])
def admin_ajouter_seance():
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))

    jour = (request.form.get("jour") or "").strip()
    creneau = (request.form.get("creneau") or "").strip()
    type_seance = (request.form.get("type_seance") or "Cours").strip()
    matiere_id = (request.form.get("matiere_id") or "").strip()
    enseignant_id = (request.form.get("enseignant_id") or "").strip()
    groupe_id = (request.form.get("groupe_id") or "").strip()
    salle_id = (request.form.get("salle_id") or "").strip()

    if not all([jour, creneau, matiere_id, enseignant_id, groupe_id, salle_id]):
        return retour_dashboard(False, "Veuillez remplir tous les champs obligatoires de la séance.")
    if jour not in JOURS_SEMAINE or creneau not in CRENEAUX_HORAIRES:
        return retour_dashboard(False, "Jour ou créneau invalide.")

    groupe = db.get_by_id("groupes", groupe_id)
    if not groupe:
        return retour_dashboard(False, "Groupe introuvable.")
    filiere_id = groupe.get("filiere_id", "")

    conflit = verifier_conflit_seance(jour, creneau, salle_id, enseignant_id, groupe_id)
    if conflit:
        return retour_dashboard(False, conflit, filiere_id=filiere_id)

    nouvelle_seance = {
        "id": f"SEA_{uuid.uuid4().hex[:6].upper()}",
        "filiere_id": filiere_id,
        "jour": jour,
        "creneau": creneau,
        "type_seance": type_seance,
        "matiere_id": matiere_id,
        "enseignant_id": enseignant_id,
        "groupe_id": groupe_id,
        "salle_id": salle_id,
        "statut": STATUT_CONFIRME,
    }
    db.insert("seances", nouvelle_seance)
    return retour_dashboard(True, f"Séance {nouvelle_seance['id']} ajoutée au planning.", filiere_id=filiere_id)


@app.route("/admin/modifier_seance/<seance_id>", methods=["POST"])
def admin_modifier_seance(seance_id):
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))

    courante = db.get_by_id("seances", seance_id)
    if not courante:
        return retour_dashboard(False, "Séance introuvable.")

    # Un champ laissé vide garde l'ancienne valeur
    jour = (request.form.get("jour") or courante.get("jour", "")).strip()
    creneau = (request.form.get("creneau") or courante.get("creneau", "")).strip()
    salle_id = (request.form.get("salle_id") or courante.get("salle_id", "")).strip()
    enseignant_id = (request.form.get("enseignant_id") or courante.get("enseignant_id", "")).strip()
    groupe_id = courante.get("groupe_id", "")

    if jour not in JOURS_SEMAINE or creneau not in CRENEAUX_HORAIRES:
        return retour_dashboard(False, "Jour ou créneau invalide.")

    conflit = verifier_conflit_seance(
        jour, creneau, salle_id, enseignant_id, groupe_id, ignorer_seance_id=seance_id
    )
    if conflit:
        return retour_dashboard(False, conflit)

    db.update("seances", seance_id, {
        "jour": jour,
        "creneau": creneau,
        "salle_id": salle_id,
        "enseignant_id": enseignant_id,
        "statut": STATUT_CONFIRME,
    })
    return retour_dashboard(True, f"Séance {seance_id} modifiée.")


@app.route("/admin/ajouter_referentiel", methods=["POST"])
def admin_ajouter_referentiel():
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))
    ok, message = AdminController(db).ajouter_referentiel(
        request.form.get("type_ref", ""),
        request.form.get("id", ""),
        request.form.get("nom", ""),
        request.form.get("filiere_id", ""),
        request.form.get("effectif", ""),
        request.form.get("enseignant_id", ""),
        request.form.get("heures_cm", ""),
        request.form.get("heures_td", ""),
        request.form.get("heures_tp", ""),
    )
    return retour_dashboard(ok, message)


@app.route("/admin/supprimer_seance/<seance_id>", methods=["POST"])
def admin_supprimer_seance(seance_id):
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))
    seances = db.get_all("seances")
    restantes = [x for x in seances if str(x.get("id")) != str(seance_id)]
    if len(restantes) == len(seances):
        return retour_dashboard(False, "Séance introuvable.")
    sauvegarder_collection("seances", restantes)
    return retour_dashboard(True, "Séance supprimée du planning.")


@app.route("/admin/ajouter_salle", methods=["POST"])
def admin_ajouter_salle():
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))
    try:
        capacite = int(request.form.get("capacite", "0"))
    except ValueError:
        return retour_dashboard(False, "La capacité doit être un nombre entier.")

    equipements = [e.strip() for e in request.form.get("equipements", "").split(",") if e.strip()]
    ok, message = AdminController(db).ajouter_salle(
        request.form.get("id", ""),
        request.form.get("nom", ""),
        (request.form.get("type") or "Salle TD").strip(),
        capacite,
        equipements,
    )
    return retour_dashboard(ok, message)


@app.route("/admin/ajouter_etudiant", methods=["POST"])
def admin_ajouter_etudiant():
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))
    ok, message = AdminController(db).ajouter_etudiant(
        request.form.get("nom", ""),
        request.form.get("prenom", ""),
        request.form.get("email", ""),
        request.form.get("mot_de_passe", ""),
        request.form.get("cne", ""),
        request.form.get("filiere_id", ""),
        request.form.get("groupe_id", ""),
    )
    return retour_dashboard(ok, message)


@app.route("/admin/ajouter_enseignant", methods=["POST"])
def admin_ajouter_enseignant():
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))
    ok, message = AdminController(db).ajouter_enseignant(
        request.form.get("nom", ""),
        request.form.get("prenom", ""),
        request.form.get("email", ""),
        request.form.get("mot_de_passe", ""),
        request.form.get("departement", ""),
        request.form.get("specialite", ""),
    )
    return retour_dashboard(ok, message)


@app.route("/admin/supprimer_utilisateur/<utilisateur_id>", methods=["POST"])
def admin_supprimer_utilisateur(utilisateur_id):
    user = utilisateur_avec_role("administrateur")
    if not user:
        return redirect(url_for("login"))
    ok, message = AdminController(db).supprimer_utilisateur(utilisateur_id, user.id)
    return retour_dashboard(ok, message)


@app.route("/admin/reservation/<res_id>/<decision>", methods=["POST"])
def admin_decision_res(res_id, decision):
    if not utilisateur_avec_role("administrateur"):
        return redirect(url_for("login"))
    ok, message = AdminController(db).traiter_reservation(res_id, decision)
    return retour_dashboard(ok, message)


# --- Export de l'emploi du temps ---

@app.route("/export/<fmt>")
def export_edt(fmt):
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))
    if fmt not in FORMATS_EXPORT:
        return retour_dashboard(False, "Format d'export inconnu.")

    if user.role == "administrateur":
        seances = db.find("seances", statut=STATUT_CONFIRME)
        filiere_id = request.args.get("filiere_id")
        groupe_id = request.args.get("groupe_id")
        if filiere_id:
            groupe_vers_filiere = _groupe_vers_filiere()
            seances = [s for s in seances if _filiere_de_seance(s, groupe_vers_filiere) == filiere_id]
        if groupe_id:
            seances = [s for s in seances if str(s.get("groupe_id")) == str(groupe_id)]
    elif user.role == "enseignant":
        seances = ProfController(db, user).consulter_emploi_du_temps()
    else:
        seances = EtudController(db, user).consulter_emploi_du_temps()

    if fmt == "pdf":
        chemin_temp = export_service.exporter_pdf(seances)
    elif fmt == "excel":
        chemin_temp = export_service.exporter_excel(seances)
    else:
        chemin_temp = export_service.exporter_image(seances)

    extension, filtre = FORMATS_EXPORT[fmt]
    nom_defaut = f"Emploi_Du_Temps_UNIV_{datetime.now().strftime('%Y%m%d')}.{extension}"

    # En mode bureau, on ouvre la boîte "Enregistrer sous" de pywebview
    if main_window is not None:
        import webview

        type_dialogue = webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG
        destination = main_window.create_file_dialog(
            type_dialogue, save_filename=nom_defaut, file_types=(filtre,)
        )
        if not destination:
            return retour_dashboard(True, "Export annulé.")
        dest_path = destination[0] if isinstance(destination, (list, tuple)) else destination
        shutil.copyfile(chemin_temp, dest_path)
        return retour_dashboard(True, f"Export enregistré : {os.path.basename(dest_path)}")

    return send_file(chemin_temp, as_attachment=True, download_name=nom_defaut)


# --- Enseignants et étudiants ---

@app.route("/rechercher_salle", methods=["POST"])
def rechercher_salle():
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))
    if user.role not in ("enseignant", "etudiant"):
        return retour_dashboard(False, "Recherche réservée aux enseignants et aux étudiants.")

    jour = request.form.get("jour", "")
    creneau = request.form.get("creneau", "")
    if jour not in JOURS_SEMAINE or creneau not in CRENEAUX_HORAIRES:
        return retour_dashboard(False, "Jour ou créneau invalide.")
    try:
        capacite = max(1, int(request.form.get("capacite", "1")))
    except ValueError:
        capacite = 1

    if user.role == "enseignant":
        equipements = [e.strip() for e in request.form.get("equipements", "").split(",") if e.strip()]
        salles = ProfController(db, user).rechercher_salle(jour, creneau, capacite, equipements)
    else:
        salles = EtudController(db, user).rechercher_salle_revision(jour, creneau, capacite)

    return afficher_dashboard(
        user,
        salles_trouvees=salles,
        jour_selectionne=jour,
        creneau_selectionne=creneau,
    )


@app.route("/prof/reserver", methods=["POST"])
def prof_reserver():
    user = utilisateur_avec_role("enseignant")
    if not user:
        return redirect(url_for("login"))
    ok, message = ProfController(db, user).demander_reservation(
        request.form.get("groupe_id"),
        request.form.get("salle_id"),
        request.form.get("date"),
        request.form.get("creneau"),
        request.form.get("motif"),
    )
    return retour_dashboard(ok, message)


@app.route("/prof/indisponibilite", methods=["POST"])
def prof_indispo():
    user = utilisateur_avec_role("enseignant")
    if not user:
        return redirect(url_for("login"))
    ok, message = ProfController(db, user).signaler_indisponibilite_et_reajuster(
        request.form.get("jour"),
        request.form.get("creneau"),
        request.form.get("motif"),
    )
    return retour_dashboard(ok, message)


def start_server():
    app.run(host="127.0.0.1", port=5000, use_reloader=False)


if __name__ == "__main__":
    from main import lancer_application

    lancer_application()
