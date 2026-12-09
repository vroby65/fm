# Manutenzione di fm

Mantenere gli aggiornamenti funzionali su `main` e `italiano`. I merge precedenti hanno allineato i sorgenti e i test di entrambi alla versione inglese; le nuove istruzioni di installazione e la guida editor di `italiano` sono in italiano. Per modifiche specifiche al branch `italiano`, commit e push vanno su `italiano`.

File manager TUI a uno o due pannelli per Linux. Il sorgente e punto di ingresso è `fm`, uno script Bash 4+ che usa stty, comandi GNU e /dev/tty. Non richiede librerie TUI.

`fm.kui` avvia lo stesso gestore con KittyUI. Le funzioni di disegno di `fm`
passano testo, coordinate e stile a `fm.kui.bash`, che invia documenti OpenUI
`CellGrid`. Le superfici OpenUI disegnano pannelli, selezione, pulsanti e
dialoghi. Mantieni i contorni allineati alle coordinate in celle del mouse.
Il programma condivide input, hitbox, `fm.conf`, profili e
preferiti. Il renderer conferma la rimozione dell'immagine prima di cedere il
terminale a editor, eseguibili, pager o sudo. I campi password inviano al
renderer il solo testo mascherato.

Preferenza di vroby (14 novembre 2026): gli aggiornamenti di fm comprendono installazione locale e pubblicazione su GitHub. Dopo le verifiche, fare commit e push su origin/main senza chiedere una conferma aggiuntiva, preservando eventuali modifiche estranee.

Lo script gestisce input tastiera e mouse, stato della selezione, rendering e operazioni sui file. Ripristina il terminale alla chiusura. Conservare la conferma per la cancellazione permanente e il divieto di sovrascrivere destinazioni esistenti. F5/F6 riportano il primo motivo di errore nella riga di stato, prima dei conteggi; gli errori di cp/mv passano da `safe`. Le variabili pubbliche ABFM_NO_ALT_SCREEN, ABFM_NO_COLOR e ABFM_ASCII sono documentate nel README.

`default_config` contiene la palette e le scorciatoie predefinite dei pannelli.
`load_config` crea `fm.conf` al primo avvio interattivo nella cartella XDG e lo
legge come dati. `read_pane_key` associa i tasti fisici alle azioni dei pannelli.
I dialoghi chiamano direttamente `input_key`. Le aree cliccabili della barra
restano associate alle azioni. L'aiuto mostra le scorciatoie attive. I test PTY
usano cartelle di configurazione temporanee.

F1 apre `user_menu`, leggendo `${XDG_CONFIG_HOME:-$HOME/.config}/mc/menu` e, in fallback, `/etc/mc/mc.menu`. `load_user_menu` legge voci/script e condizioni MC (+, =, =+), `menu_condition` valuta da sinistra a destra senza eval, `expand_user_command` espande macro con quoting Bash, richieste e direttiva view. Le maiuscole usano lo stato del pannello opposto; %u/%U smarcano. Gli script sono codice esplicito del menu personale, eseguito via `run_program` nella cwd; %view usa PAGER/less. Conservare le personalizzazioni MC senza modificare il file originale. Testare con menu temporanei, mai eseguire le voci reali di installazione, posta o comandi remoti nelle verifiche. La barra F1–F10 usa tre larghezze e hitbox derivate dalle etichette. F2 apre `rename_dialog`: nome preselezionato, digitazione sostitutiva, frecce/Home/End/Backspace/Canc e Ctrl+U per editare; Tab e mouse fra campo e Rinomina/Annulla, Invio conferma ed Esc annulla. Un nome invariato è un no-op. F3 seleziona, F4 apre `$EDITOR` (fallback nano), F5 copia e F6 sposta nel pannello opposto (con un solo pannello chiedono la cartella di destinazione), F7 crea cartelle, F8 cancella dopo conferma, F10 esce; q/Q non chiudono, neppure con terminale troppo piccolo. Le modali hanno palette MC modarin256-thin (`CLR_DIALOG*`), titolo centrato e pulsanti Imposta/Annulla con focus e mouse. `modal_frame` calcola le coordinate condivise da `modal_buttons` e `modal_button_at`; `modal_cancel` prepara il messaggio e il ridisegno senza decidere il codice di ritorno del chiamante. Ctrl+X C apre `attributes_items`, una sola finestra per chmod e chown: griglia rwx e ottale, liste getent utenti/gruppi, Tab fra le cinque aree (griglia, utenti, gruppi, Imposta, Annulla). Nei terminali bassi griglia e liste alternano lo stesso spazio. Solo i campi modificati vengono applicati, prima chown poi chmod per preservare i bit speciali richiesti; chmod salta i link. `file_command` è comune a rinomina, copia, spostamento, mkdir, eliminazione, link, chmod e chown; riprova con `sudo --` solo gli errori C-locale di autorizzazione; `run_program` passa il terminale originale a sudo e restituisce il suo codice. `file_command` e `run_program` sono raggruppati accanto alle operazioni sui file; copia e spostamento condividono conteggi e gestione degli errori tramite `transfer_command`. La password rimane gestita da sudo, mai da fm; Ctrl+C ripristina la TUI. Testare sudo con stub PTY, senza privilegi reali. Resize ridisegna prima lo sfondo. Ctrl+X O è rimossa; Ctrl+X S e Ctrl+S creano un link assoluto `<nome>.lnk`. Durante la TUI `ixon` è disabilitato per ricevere Ctrl+S; editor e programmi figli ricevono il terminale originale.

Da 100 colonne vengono mostrati due pannelli. Tab o mouse cambia lato; `save_pane`/`load_pane` conservano cartella, cursore, scorrimento, filtro e marcature. La visibilità dei nascosti è condivisa. Le righe hanno colonne Nome, Dimensione (byte, IEC oltre dieci cifre) e Ultima modifica (data locale `gg/mm/aaaa hh:mm`), con intestazioni alla riga 3 e dati dalla riga 4; `entry_columns` mantiene larghezze e separatori anche in ASCII e sulle righe senza elementi, fino al fondo del pannello. Il tema usa grigio scuro, giallo tenue e selezione petrolio; le intestazioni delle colonne usano il giallo ANSI in grassetto di MC (`CLR_HEADER`). Senza colori, `>` indica la riga corrente nello spazio prima della marcatura. `draw_panel` usa stato locale Bash per disegnare anche il lato inattivo senza alterare quello attivo. Ctrl+F apre `filter_items`, dialog con campi locali nome/testo e pulsanti Cerca/Annulla. Invio applica insieme `filter` e `content_filter`; Esc/F10 annullano senza modificare i criteri esistenti. Ricerca letterale case-insensitive solo nella cwd, nessuna ricorsione: nome anche per directory, contenuto tramite GNU grep -iIFq solo nei file regolari (link simbolici, binari e file non leggibili esclusi). Tab/mouse cambiano focus, frecce/Home/End/Backspace/Canc/Ctrl+U editano. `pane_contents` affianca `pane_filters`; `search_cache`/`search_counts` conservano per pannello i risultati del filtro. `load_pane` chiama `reload cached "$id"` per evitare nuove letture dei contenuti durante ridisegno/cambio focus; l'applicazione del filtro e r chiamano reload senza cache. Il cambio di visibilità dei nascosti, file_command e il ritorno da run_program invalidano le cache di entrambi i pannelli. Le variabili locali di draw_panel/menu_other_panel/add_shortcut includono content_filter per non alterare lo stato attivo. Esc nel pannello chiama clear_filter per entrambi i campi; Invio/Destra senza risultati non navigano. `change_directory` conserva in memoria di sessione `directory_focus`/`directory_scroll` per pannello+cwd e `directory_marks` per pannello+path (valore cwd), quindi ricarica la destinazione e ripristina solo le voci ancora visibili. Il cursore è ricordato per percorso, così inserimenti e cancellazioni non lo spostano su un altro file. La fotografia viene aggiornata a ogni uscita: marcature azzerate dalle operazioni non devono ricomparire. `selection_sources` ricorda per pannello la directory dell’ultima selezione F3; solo F5/F6 chiamano `collect transfer`, che a pannello unico recupera quelle sorgenti assolute da `directory_marks` anche navigando altrove. Se la sorgente è altrove, Invio vuoto nel prompt destinazione usa la cwd. Dopo il tentativo sono rimossi i record dei target trasferiti e il riferimento alla selezione. F8 e attributi restano locali alla cartella corrente. Sorgenti scomparse non devono causare fallback al file della destinazione. `go_parent` usa questa transizione ma evidenzia sempre la cartella appena lasciata, adattando lo scorrimento. Destra apre come prima. Clic su una riga, F3, apertura e comandi operativi azzerano il filtro tramite `clear_filter`, conservando elemento evidenziato e marcature; la posizione sullo schermo resta stabile per il doppio clic. Su/Giù continuano a scorrere i risultati filtrati. Ctrl+h e Alt+. cambiano la visibilità dei file e delle cartelle con nome che inizia per punto in entrambi i pannelli. Queste voci sono visibili all’avvio. L'azione azzera la selezione del pannello attivo e conserva i filtri. Ctrl+h usa il byte 0x08, Alt+. usa Esc seguito da un punto e Backspace usa 0x7f. Il resize conserva lo stato dei due pannelli e la visibilità condivisa.

`selection_status` mostra la destinazione grezza di `readlink` (sanificata da safe) nella riga dell’aiuto per il pannello attivo, anche per link interrotti. `draw` conserva `painted_status` separato da notice e ridisegna la riga solo quando cambia; i messaggi non vengono sovrascritti.

`is_archive_file` riconosce le estensioni supportate; `open_archive` riusa l’helper Python di `remote_mount` con protocollo archive. L’URI di montaggio quota l’URI file, mentre il backend pubblica una radice con una seconda quotatura: usare quella per find_enclosing_mount. `archive_sources` associa ogni radice FUSE al file originale, display_path compone ricorsivamente i percorsi `!/`, go_parent torna alla cartella del file e lo evidenzia. Gli archivi annidati/remoti devono essere copiati come file compressi in una directory mktemp privata: il backend non legge direttamente gli altri mount GVfs. `archive_cache` registra solo questi mount privati; cleanup li smonta prima di rimuovere le copie, senza smontare i mount degli archivi originali condivisi. Non estrarre tutto l’archivio su disco.

`perform_key` blocca le operazioni di modifica negli archivi, `transfer_items` rifiuta destinazioni archivio e F6 da sorgenti archivio ricordate fuori dalla cwd; file_command non deve proporre sudo per percorsi archivio. F5 resta disponibile. Non eseguire file dentro gli archivi e non seguire link che escono dalla radice FUSE. La suite separata `/usr/bin/python3 tests/archive_integration.py` usa soltanto fixture e un bus/runtime temporaneo; copre navigazione/copia/ritorno/annidamento, due pannelli, sola lettura, link esterni e errori, con 7Z opzionale.

Il valore virtuale `connections_root` (`@connections`) rappresenta il menu sopra `/`: reload genera local/ssh/ftp e chiama `load_saved_connections`, paint_entry mostra Questo PC/SSH/FTP e i nomi salvati. perform_key instrada F2/F8 alle operazioni sulle voci salvate e blocca gli altri comandi sui file. `change_directory` gestisce anche questo valore; go_parent entra nel menu dalla root locale e dalle radici in `remote_labels`. `remote_protocols` distingue FTP/SFTP per trasferimenti e permessi. display_path sostituisce i percorsi FUSE con etichette leggibili. Le viste mantengono lo stato virtuale come le directory normali.

`save_connection` scrive atomicamente tre righe (protocollo, indirizzo, nome) in `fm/connections/<sha256(protocollo + NUL + indirizzo)>`, permessi 0600. Il nome è solo un’etichetta; non usarlo come percorso. Lo stesso endpoint conserva l’alias senza duplicarsi. `load_saved_connections` importa last-ssh/last-ftp solo se la directory connections non esiste: conservarla dopo F8 evita di resuscitare le voci eliminate. F2 riusa rename_dialog; F8 elimina solo il file del profilo dopo conferma. Aprire `profile:<id>` passa protocollo/indirizzo a connect_remote, che mostra sempre il dialog con password vuota.

`connection_dialog` chiede indirizzo/password in variabili locali di `connect_remote`; `remote_mount` contiene il solo helper Python/GIO opzionale. La password passa con process substitution su FD, mai argv/env/file; il file temporaneo di risultato contiene solo percorso o errore. GIO imposta PasswordSave.PERMANENTLY: GVfs salva le password riuscite nel portachiavi di sistema e le recupera alle successive connessioni prima di ask-password. La verifica dell’identità SSH richiede conferma nel terminale. Dopo il mount attendere brevemente l’esportazione FUSE: il recupero dal portachiavi può terminare prima che il percorso nativo sia disponibile. Nei file di fm ricordare soltanto indirizzo/profilo dopo connessione riuscita, con scrittura atomica 0600. Nessun fallback di salvataggio in chiaro se il portachiavi non è disponibile. Il campo password rimane vuoto, con indicazione di riuso dal portachiavi; F8 continua a eliminare solo il profilo. Non smontare automaticamente i mount GVfs condivisi all’uscita e non tentare sudo locale per permessi remoti. Le copie con endpoint FTP non preservano attributi Unix; F6 tra mount diversi fa copia, poi rimozione solo se la copia riesce.

Verifica remota facoltativa: `/usr/bin/python3 tests/remote_integration.py`, con paramiko/pyftpdlib e stack GVfs. I server usano solo loopback; chiavi, configurazioni SSH, bus D-Bus e servizi del portachiavi sono isolati in directory temporanee. Con `--keyring` avvia gnome-keyring-daemon su questo stesso bus privato, con HOME/XDG/control-directory temporanei e una password di fixture: verifica il segreto con libsecret, riavvia il daemon e smonta prima della riconnessione, controlla che il file keyring non contenga il segreto in chiaro. Il daemon viene terminato al termine; i test senza --keyring continuano a coprire la connessione senza servizio segreti. Mai provare credenziali o modifiche su dispositivi reali per i test automatici.

Modificare `fm` per il comportamento, `README.md` per uso e installazione, `tests/smoke.py` per verifiche PTY. `.github/workflows/test.yml` esegue i controlli su GitHub. Installazione utente: `install -Dm755 fm "$HOME/.local/bin/fm"`.

Prima di completare una modifica eseguire dalla radice:

```bash
bash -n fm
python3 tests/smoke.py
```

Con una build di KittyUI che supporta `--grid-stream`, verifica anche `fm.kui`.

```bash
bash -n fm.kui
bash -n fm.kui.bash
python3 tests/kittyui_integration.py ../kittyui/build/kittyui
```

When available, also run `shellcheck -S warning fm`. For manual verification run
`./fm` interactively and quit with F10. Review the diff and update README/this guide
when structure, public options, invariants or verification commands change.
Tests use standard Python and temporary directories.

Optional remote verification: `/usr/bin/python3 tests/remote_integration.py`, with
paramiko/pyftpdlib and GVfs. Servers are loopback only; SSH keys/config, D-Bus and
keyring services are isolated in temporary directories. With `--keyring`, start
gnome-keyring-daemon on that private bus, with temporary HOME/XDG/control-directory
and a fixture password. Verify the secret with libsecret, restart the daemon,
unmount before reconnection and check that keyring files do not contain plaintext
secrets. Terminate the daemon afterward. Without --keyring, cover connections
without secret services. Never test credentials or changes on real devices.

Optional archives: `/usr/bin/python3 tests/archive_integration.py`, using only
fixtures and an isolated bus/runtime. Do not touch personal mounts.

## fmedit incluso

`fmedit` e `tests/test_editor.py` fanno parte di questo repository. Comandi e
limiti sono in [FMEDIT.md](../FMEDIT.md); le invarianti di manutenzione sono in
[fmedit.md](fmedit.md). F4 usa ancora EDITOR, con fallback nano. Oltre a fm,
installare l'editor con `install -Dm755 fmedit "$HOME/.local/bin/fmedit"`.
Eseguire `bash -n fmedit` e
`python3 -m unittest discover -s tests -p test_editor.py -v` oltre ai controlli fm;
GitHub Actions esegue entrambe le suite. Mantenere qui aggiornamenti e test editor.
I sorgenti importati dai branch remoti sono attualmente in inglese in entrambi
i branch, a seguito dei merge precedenti; conservare coerenza fra prompt e test.
