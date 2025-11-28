#!/usr/bin/env python3
"""
Bibliomatic
di IncredibleLego, 2025

Script automatico per prenotazione Biblioteca Unimi via portalePlanningAPI che:
- Attende siano passate le 7:00 (orario a cui aprono le prenotazioni)
- Effettua login Unimi
- Controlla schedule i posti disponibili per la data odierna nelle fasce orarie prescelte
- Compone il payload esattamente come fornito e lo invia tramite API al server
- Effettuta con successo la prenotazione
"""

import os
import requests
import time
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import unquote

USERNAME = os.getenv("BIBLIO_USERNAME") # Email Unimi es. mario.rossi@studenti.unimi.it
PASSWORD = os.getenv("BIBLIO_PASSWORD") # Password Unimi
USER_CF = os.getenv("BIBLIO_CF") # Codice Fiscale es. RSSMRA85M01H501U
USER_NAME = os.getenv("BIBLIO_NAME") # Nome utente es. Mario Rossi

AREA_ID = int(os.getenv("BIBLIO_AREA", "25")) # BICF = 25
SERVICE_ID = int(os.getenv("BIBLIO_SERVICE", "50")) # 1° Piano Last Minute = 50, Ground Floor = 92, Aula Studio = 90

slots_raw = os.getenv("BIBLIO_SLOTS", "10:00-13:00") # Lista di fasce orarie preferite, separate da virgola es. "09:00-11:00,11:00-13:00,13:00-15:00"
PREFERRED_SLOTS = [s.strip() for s in slots_raw.split(",") if s.strip()]

RETRY_INTERVAL = int(os.getenv("BIBLIO_RETRY_INTERVAL", "30")) # Secondi tra un tentativo e l'altro. Default 30s
MAX_RETRY_TIME = int(os.getenv("BIBLIO_MAX_RETRY_TIME", "900")) # Tempo massimo di tentativi effettuati. Default 900s (15 minuti)

# Interpreter booleani
def str_to_bool(val):
    return str(val).strip().lower() in ("1", "true", "yes")

TESTING = str_to_bool(os.getenv("BIBLIO_TESTING", "false")) # Se True, completa tutto ma non invia la richieste di prenotazione finale (per testing)
ENABLE  = str_to_bool(os.getenv("BIBLIO_ENABLE", "true")) # Se False, disabilita l'esecuzione dello script

print("=== BIBLIOMATIC START ===")
print("ENABLE =", ENABLE)
print("TESTING =", TESTING)
print("SLOTS =", PREFERRED_SLOTS)
print("AREA =", AREA_ID)
print("SERVICE_ID =", SERVICE_ID)
print("RETRY_INTERVAL =", RETRY_INTERVAL)
print("MAX RETRY TIME (minuti) =", MAX_RETRY_TIME // 60)
print("==========================")

if not ENABLE:
    print("BIBLIO_ENABLE=False. Lo script è disattivato, esco.")
    exit()

# Endpoints: CAS login, portalePlanningAPI
CAS_LOGIN_URL = (
    "https://cas.unimi.it/login?service="
    "https%3A%2F%2Fprenotabiblio.sba.unimi.it%2Fauth%2Fauth_planning.php"
)
BASE_API = "https://prenotabiblio.sba.unimi.it/portalePlanningAPI/api"
PORTALE_BIBLIO_URL = "https://prenotabiblio.sba.unimi.it/portalePlanning/biblio"

TZ = ZoneInfo("Europe/Rome")
s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0 (auto-book-ready)", "Accept": "application/json, text/javascript, */*; q=0.01"})

# Effettua login CAS e ottiene cookie per portalePlanningAPI
def login_cas_and_auth():
    print("[1/8] GET pagina login Biblioteca...")
    r = s.get(CAS_LOGIN_URL)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    hidden = {i.get("name"): i.get("value", "") for i in soup.find_all("input", type="hidden") if i.get("name")}
    hidden["username"] = USERNAME
    hidden["password"] = PASSWORD
    print("  SUCCESSO! Pagina login caricata.")

    print("[2/8] Passaggio in POST delle credenziali CAS...")
    r2 = s.post(CAS_LOGIN_URL, data=hidden, allow_redirects=False)
    if r2.status_code >= 400:
        raise SystemExit(f"Errore login CAS (status {r2.status_code})")
    if "Location" not in r2.headers:
        raise SystemExit("Nessun redirect con ticket CAS trovato nella risposta")
    print("  SUCCESSO! Credenziali CAS inviate. Login eseguito.")

    redirect_url = unquote(r2.headers["Location"])
    print("[3/8] Seguo il redirect auth_planning verso portalePlanningAPI...")
    r3 = s.get(redirect_url, allow_redirects=True)
    if r3.status_code >= 400:
        raise SystemExit(f"Errore accesso auth_planning (status {r3.status_code})")
    print("  SUCCESSO! Accesso auth_planning completato.")

    print("[4/8] Apro la pagina principale del portale per popolare i cookie interni...")
    r4 = s.get(PORTALE_BIBLIO_URL)
    print("  Status pagina principale:", r4.status_code)
    print("  SUCCESSO! Cookie interni popolati.")

# Richiesta schedule per data, service_id, area_id, durata
def schedule_query(date_str, service_id, area_id, duration_seconds):
    url = f"{BASE_API}/entry/{service_id}/schedule/{date_str}/{area_id}/{duration_seconds}"
    params = {"user_primary": USER_CF}
    r = s.get(url, params=params)
    if r.status_code != 200:
        print("    schedule status:", r.status_code)
        return None
    try:
        return r.json()
    except Exception:
        print("    schedule: risposta non JSON")
        return None

def find_slot_for_today():
    today = datetime.now(TZ).date().isoformat()
    print(f"[5/8] Data corrente: {today}. Orari selezionati: {PREFERRED_SLOTS}")
    for slot in PREFERRED_SLOTS:
        start_s, end_s = slot.split("-")
        start_dt = datetime.fromisoformat(f"{today}T{start_s}")
        end_dt = datetime.fromisoformat(f"{today}T{end_s}")
        duration = int((end_dt - start_dt).total_seconds())
        if duration <= 0:
            print("   Skip di slot con durata non valida:", slot)
            continue

        # TODO: aggiungere ulteriori controlli sugli orari non validi es. formati sbagliati o incorretti

        # Itera sulla data odierna gli orari selezionati e ritorna il primo disponibile
        print(f"  Provo slot {slot} (durata {duration//3600} ore)...")
        sched = schedule_query(today, SERVICE_ID, AREA_ID, duration)
        if not sched:
            print("   Nessuno schedule restituito per questa durata.")
            continue
        # Estraggo day block
        schedule_block = sched.get("schedule") if isinstance(sched, dict) else None
        if schedule_block is None:
            # fallback: situazione in cui sched è già mapping date->...
            schedule_block = sched
        day_block = None
        if isinstance(schedule_block, dict):
            day_block = schedule_block.get(today)
            if not day_block:
                # cerca una chiave che contenga la data
                for k, v in schedule_block.items():
                    if k.startswith(today[:7]):
                        day_block = v
                        break
        if not day_block:
            print("   Nessuna fascia per la data nel JSON.")
            continue
        # Controllo esatto match della fascia richiesta
        info = day_block.get(slot)
        # Controlla che sia libera e con posti disponibili
        if info and (not info.get("reserved", True)) and int(info.get("disponibili", 0)) > 0:
            print(f"   -> Trovata fascia libera esatta: {slot} (posti disponibili = {info.get('disponibili')})")
            return today, slot, duration
        print("   -> Nessun match esatto per questa durata.")
    return None, None, None

# Converte data+ora in epoch timestamp
def to_epoch(date_str, time_hm):
    # date_str YYYY-MM-DD, time_hm "HH:MM"
    dt = datetime.fromisoformat(f"{date_str}T{time_hm}")
    dt = dt.replace(tzinfo=TZ)
    return int(dt.timestamp())

# Esegue salvataggio e conferma della prenotazione
def do_store_and_confirm(date_str, chosen_range, duration_seconds):
    start_h, _ = chosen_range.split("-")
    start_epoch = to_epoch(date_str, start_h)
    end_epoch = start_epoch + duration_seconds

    payload = {
        "reservation_number": 0,
        "cliente": "biblio",
        "start_time": start_epoch,
        "end_time": end_epoch,
        "durata": duration_seconds,
        "entry_type": SERVICE_ID,
        "area": AREA_ID,
        "public_primary": USER_CF,
        "utente": {
            "codice_fiscale": USER_CF,
            "cognome_nome": USER_NAME,
            "email": USERNAME
        },
        "servizio": {},
        "backoffice": {},
        "risorsa": None,
        "recaptchaToken": None,
        "timezone": "Europe/Rome"
    }
    print(" SUCCESSO! Payload di prenotazione composto.")

    print("[7/8] Payload pronto per essere inviato ad /entry/store")
    # print(payload) # Uncomment per debug completo del payload
    if TESTING:
        print("TESTING=True. Il programma è stato avviato in modalita testing quindi non invio la richiesta.")
        print("Simulo una prenotazione avvenuta correttamente per terminare.")
        return "TEST_ENTRY"

    r = s.post(f"{BASE_API}/entry/store", json=payload)
    # print("   /entry/store status:", r.status_code) # Uncomment per debug completo dello status
    try:
        j = r.json()
    except Exception:
        print("   Risposta non JSON (primi 400 char):")
        print(r.text[:400])
        return None
    # print("   /entry/store response keys:", list(j.keys())[:10]) # Uncomment per debug completo delle keys
    entry_id = j.get("entry")
    if not entry_id:
        print("   ERRORE: nessun 'entry' nel JSON di risposta. JSON completo:")
        print(j)
        return None
    print("   SUCCESSO! Prenotazione salvata con entry id:", entry_id)

    print(f"[8/8] Confermo la prenotazione con entry {entry_id}...")
    r2 = s.post(f"{BASE_API}/entry/confirm/{entry_id}")
    # print("   /entry/confirm status:", r2.status_code) # Uncomment per debug completo dello status
    try:
        j2 = r2.json()
        # print("   /entry/confirm response snippet:", {k: j2.get(k) for k in ("codice_prenotazione", "entry") if k in j2})
    except Exception:
        print("   /entry/confirm risposta non JSON (primi 400 char):")
        print(r2.text[:400])
    return entry_id

# Controlla disponibilità di uno slot specifico
def check_slot_availability(date_str, slot):
    start_s, end_s = slot.split("-")
    start_dt = datetime.fromisoformat(f"{date_str}T{start_s}")
    end_dt = datetime.fromisoformat(f"{date_str}T{end_s}")
    duration = int((end_dt - start_dt).total_seconds())

    if duration <= 0:
        print(f"   Slot non valido, skip: {slot}")
        return None

    sched = schedule_query(date_str, SERVICE_ID, AREA_ID, duration)
    if not sched:
        return None

    schedule_block = sched.get("schedule", sched)
    day_block = schedule_block.get(date_str)
    if not day_block:
        return None

    info = day_block.get(slot)
    if info and (not info.get("reserved", True)) and int(info.get("disponibili", 0)) > 0:
        return duration

    return None


def main():
    now = datetime.now(TZ)
    target = now.replace(hour=7, minute=0, second=0, microsecond=0)
    if now < target:
        delta = (target - now).total_seconds()
        print(f"[0/8] Attendo le 07:00 ({int(delta)} secondi)")
        time.sleep(delta)

    login_cas_and_auth()

    pending_slots = set(PREFERRED_SLOTS)
    today = datetime.now(TZ).date().isoformat()

    start_time = time.time()
    attempt = 1

    while pending_slots:
        now = datetime.now(TZ)
        print(f"\n--- Tentativo #{attempt} ({now.strftime('%H:%M:%S')}) ---")
        print("Slot ancora da prenotare:", sorted(pending_slots))

        booked_this_round = set()

        for slot in list(pending_slots):
            print(f"[6/8] Controllo slot {slot}...")
            duration = check_slot_availability(today, slot)

            if duration:
                print(f" -> Slot disponibile! Prenoto {slot}")
                entry = do_store_and_confirm(today, slot, duration)

                if entry:
                    print(f" -> Prenotazione OK: {slot}")
                    booked_this_round.add(slot)
                else:
                    print(f" -> Errore prenotazione per {slot}")

        pending_slots -= booked_this_round

        if not pending_slots:
            print("TUTTI GLI SLOT PRENOTATI CON SUCCESSO")
            return

        elapsed = time.time() - start_time
        if elapsed > MAX_RETRY_TIME:
            print("Tempo massimo superato.")
            print("Slot NON prenotati:", sorted(pending_slots))
            return

        print(f"Riprovo tra {RETRY_INTERVAL} secondi...")
        time.sleep(RETRY_INTERVAL)
        attempt += 1


if __name__ == "__main__":
    main()
