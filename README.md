# Bibliomatic 📚

Bibliomatic è uno script Python che consente di prenotare automaticamente la biblioteca dell'Università Statale di Milano

![Bibliomatic](./Assets/Bibliomatic.png)

Inserendo le proprie credenziali permette di
- Effettua login Unimi
- controlla schedule per la data corrente e prova le fasce in ordine
- compone payload esattamente come fornito e invia POST /entry/store
- conferma con POST /entry/confirm/{entry} la prenotazione

È possibile scegliere ogni quanto lo script riprova a prenotare e fino a quando riprova

## Utilizzo

Lo script può essere utilizzato automaticamente tramite Github Workflow

1) Impostare le variabli d'ambiente con i dati forniti nel file come Github Secrets
2) Modificare il file biblio.yml per eseguire lo script all'orario voluto (in UTC)
3) Commit dello yaml sulla repository
4) Lo script verrà eseguito all'orario corrispondente

Per utilizzare lo script manualmente, occorre modificare `bibliomatic.py` inserendo i propri dati anzichè importare i secrets da Github

Francesco Corrado 2025
