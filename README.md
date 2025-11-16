# Bibliomatic 📚

Bibliomatic è uno script Python che consente di prenotare automaticamente la biblioteca dell'Università Statale di Milano

Inserendo le proprie credenziali permette di
- Effettua login Unimi
- controlla schedule per la data corrente e prova le fasce in ordine
- compone payload esattamente come fornito e invia POST /entry/store
- conferma con POST /entry/confirm/{entry} la prenotazione

È possibile scegliere ogni quanto lo script riprova a prenotare e fino a quando riprova

## Utilizzo

1) Importare il file `bibliomatic.py`
2) Creare nella stessa directory un file `config.py` che dovrà essere così popolato:

```python
USERNAME = "*inserire mail univeristaria*" # es. "mario.rossi@studenti.unimi.it"
PASSWORD = "*inserire password*" # es. "PasswordDiMario123"

USER_CF = "*inserire codice fiscale*" # es. "RSSMRA00A01F205F"
USER_NAME = "*inserire nome e cognome*" # es. "Rossi Mario"

REA_ID = 25       # Inserire codice della Biblioteca voluta. BICF = 25
SERVICE_ID = 50    # Inserire codice del tipo di prenotazione voluto. 1° Piano, Last Minute = 50, Aula Studio = 90

PREFERRED_SLOTS = [ # Inserire le fasce orarie preferite in ordine di priorità
    "10:00-11:00",
    "20:00-21:00",
    "10:00-12:00"
]

# Tempo tra un tentativo e l’altro (secondi)
RETRY_INTERVAL = 10  

# Durata massima dei tentativi (secondi)
MAX_RETRY_TIME = 300  

# Modalità TESTING: Se True, non invia le richieste di prenotazione (per testing)
TESTING = False
```
3) Eseguire lo script con

```bash
python3 ./bibliomatic.py
```

Francesco Corrado 2025
