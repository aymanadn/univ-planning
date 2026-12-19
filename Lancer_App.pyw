# Double-clic sous Windows : lance app.py sans ouvrir de console
import os
import subprocess
import sys

dossier = os.path.dirname(os.path.abspath(__file__))
# Un fichier .pyw est exécuté par pythonw, qui ne montre pas de console
subprocess.Popen([sys.executable, os.path.join(dossier, "app.py")], cwd=dossier)
