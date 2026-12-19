from werkzeug.security import check_password_hash, generate_password_hash


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    """Retourne le hash du mot de passe, c'est lui qui est stocké dans la base."""
    return generate_password_hash(mot_de_passe)


def verifier_mot_de_passe(hash_stocke: str, mot_de_passe: str) -> bool:
    if not hash_stocke or not mot_de_passe:
        return False
    try:
        return check_password_hash(hash_stocke, mot_de_passe)
    except ValueError:
        # Valeur stockée qui n'est pas un hash reconnu
        return False
