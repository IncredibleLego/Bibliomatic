# Bibliomatic 📚

Bibliomatic è uno script Python che consente di prenotare automaticamente la biblioteca dell'Università Statale di Milano

![Bibliomatic](./Assets/Bibliomatic.png)

Inserendo le proprie credenziali permette di
- Effettuare login sul sito della biblioteca
- Prenotare negli orari selezionati precedentemente
- Inviare tramite API la richiesta della prenotazione e confermare

È possibile scegliere ogni quanto lo script riprova a prenotare e fino a quando riprova

## Utilizzo

Lo script può essere utilizzato automaticamente tramite Github Workflow

1) Impostare le variabli d'ambiente: i dati riservati (es. username e password) vanno passati tramite Github Secrets, mentre i dati in chiaro (es. Fasce di prenotazione, Luogo di prenotazione) vanno impostati tramite Github Variabiles. I nomi dei secrets/variabiles devono essere gli stessi di quelli dichiarati nel programma
2) Modificare il file biblio.yml per eseguire lo script all'orario voluto (in UTC) tramite cron. La sintassi è la seguente: "45 5 * 1-6,9-12 1-5" significa "Esegui lo script alle 5:45 UTC (Londra), da Gennaio a Giugno e da Settembre a Dicembre, dal lunedì al venerdì. I primi due valori sono l'orario, poi il giorno del mese, mese dell'anno, giorno della settimana.
3) Commit dello yaml sulla repository
4) Lo script verrà eseguito all'orario corrispondente. Lo script può anche essere avviato manualmente sempre tramite Github Workflow

Per avviare lo script in modalità Testing (effettua tutto ma non manda la richiesta al server finale) impostare la variabile di testing a True. Per impedire l'esecuzione dello script imposta la variabile Enable a False (oppure modifica il cron dello yml)

Francesco Corrado 2025
