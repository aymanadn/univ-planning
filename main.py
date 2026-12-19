import threading

import webview

import app


def lancer_application():
    """Démarre le serveur Flask en arrière-plan puis ouvre la fenêtre de l'application."""
    serveur = threading.Thread(target=app.start_server, daemon=True)
    serveur.start()
    app.main_window = webview.create_window(
        "UNIV Mon Campus", "http://127.0.0.1:5000", width=1380, height=860
    )
    webview.start()


if __name__ == "__main__":
    lancer_application()
