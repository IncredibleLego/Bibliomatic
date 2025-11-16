# --- Configurazioni sensibili e preferenze utente ---
import os

USERNAME = os.getenv("BIBLIO_USERNAME")
PASSWORD = os.getenv("BIBLIO_PASSWORD")

USER_CF = os.getenv("BIBLIO_CF")
USER_NAME = os.getenv("BIBLIO_NAME")

AREA_ID = int(os.getenv("BIBLIO_AREA", "25"))
SERVICE_ID = int(os.getenv("BIBLIO_SERVICE", "50"))

# PREFERRED_SLOTS: da secret, separati da virgole
slots_raw = os.getenv("BIBLIO_SLOTS", "")
PREFERRED_SLOTS = [s.strip() for s in slots_raw.split(",") if s.strip()]

# Tempo tra un tentativo e l’altro (secondi)
RETRY_INTERVAL = int(os.getenv("BIBLIO_RETRY_INTERVAL", "10"))

# Durata massima dei tentativi (secondi)
MAX_RETRY_TIME = int(os.getenv("BIBLIO_MAX_RETRY_TIME", "300"))

# Modalità TESTING: Se True, non invia le richieste di prenotazione (per testing)
TESTING = os.getenv("BIBLIO_TESTING", "False") == "True"

# Flag generale per spegnere tutto
ENABLE = os.getenv("BIBLIO_ENABLE", "True") == "True"
