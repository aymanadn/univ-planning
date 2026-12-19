# UNIV Planning

Application de gestion des emplois du temps universitaires. Elle permet de planifier les séances (CM, TD, TP), de détecter les conflits de salles, d'enseignants et de groupes, de gérer les rattrapages et d'exporter les plannings.

L'interface est une application web Flask affichée dans une fenêtre de bureau grâce à pywebview. Les données sont stockées dans des fichiers JSON (dossier `database/`).

## Fonctionnalités

**Administrateur**
- Génération automatique de l'emploi du temps d'une filière, sans chevauchement
- Ajout manuel d'une séance avec vérification des conflits (salle, enseignant, groupe, capacité, salle bloquée, indisponibilité de l'enseignant)
- Modification d'une séance (jour, créneau, salle) avec la même vérification des conflits
- Ajout de salles avec capacité et équipements
- Ajout de filières, de groupes et de matières
- Création et suppression des comptes étudiants et enseignants
- Validation ou refus des demandes de rattrapage
- Statistiques d'occupation et sauvegarde de la base

**Enseignant**
- Consultation de son emploi du temps
- Recherche d'une salle libre selon la capacité et les équipements
- Demande de réservation pour un rattrapage
- Déclaration d'une indisponibilité : les séances concernées sont déplacées vers un créneau libre

**Étudiant**
- Consultation de l'emploi du temps de son groupe
- Recherche d'une salle libre pour réviser

**Tous les profils** : export de l'emploi du temps en PDF, Excel ou PNG, filtres par groupe, salle et type de séance, vue grille ou liste, mode sombre.

## Installation

Python 3.10 ou plus récent est nécessaire.

```bash
git clone https://github.com/aitouslimanehiba/univ-planning.git
cd univ-planning
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate     # Linux / macOS
pip install -r requirements.txt
```

## Lancement

Application de bureau :

```bash
python main.py
```

Sous Windows, un double-clic sur `Lancer_App.pyw` lance l'application sans ouvrir de console.

`python app.py` ouvre aussi la fenêtre de l'application.

Une connexion internet est nécessaire pour charger les styles et les icônes de l'interface.

## Comptes de démonstration

| Rôle | Email | Mot de passe |
|------|-------|--------------|
| Administrateur | y.elidrissi@moncampus.edu | admin123 |
| Enseignant | s.khali@moncampus.edu | prof123 |
| Étudiant | salma.amrani@etu.moncampus.edu | etu123 |

Les mots de passe sont enregistrés sous forme hachée dans `database/utilisateurs.json`.

## Structure du projet

```
univ-planning/
├── app.py                  Routes Flask
├── main.py                 Lancement en mode bureau (pywebview)
├── Lancer_App.pyw          Raccourci de lancement Windows
├── config/
│   ├── database_manager.py Lecture et écriture des fichiers JSON
│   └── settings.py         Jours, créneaux et chemins
├── controllers/            Logique par profil (admin, enseignant, étudiant, authentification)
├── services/
│   ├── scheduler_service.py   Génération automatique
│   ├── conflict_detector.py   Détection des conflits
│   ├── room_finder.py         Recherche de salles libres
│   ├── stats_service.py       Statistiques d'occupation
│   └── export_service.py      Export PDF, Excel et PNG
├── models/                 Classes métier (Utilisateur, Salle, Seance...)
├── utils/                  Hachage des mots de passe, conversion de dates
├── templates/              Pages HTML (connexion, tableau de bord)
└── database/               Données au format JSON
```

## Génération automatique

Pour chaque matière d'une filière, le générateur place `heures / 2` séances de 2 heures par type (CM, TD, TP). Il choisit la plus petite salle libre assez grande et équipée, en respectant :

- les séances déjà planifiées de la salle, de l'enseignant et du groupe ;
- les indisponibilités déclarées par l'enseignant ;
- les plages bloquées des salles ;
- les équipements requis (par exemple des PC pour les TP d'informatique).

Une matière doit avoir un `enseignant_id` et des volumes horaires (`heures_cm`, `heures_td`, `heures_tp`) dans `database/matieres.json`. Un groupe sans `type` suit le CM, les TD et les TP de sa filière.

## Configuration

La variable d'environnement `FLASK_SECRET_KEY` permet de fixer la clé de session. Sans elle, une clé aléatoire est générée à chaque lancement et il faut se reconnecter après un redémarrage.
