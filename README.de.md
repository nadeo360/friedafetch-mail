<p align="center">
  <img src="https://raw.githubusercontent.com/nadeo360/friedafetch-mail/main/assets/logo@2x.png" alt="Frieda Postfach" width="720">
</p>

<p align="center">
  <a href="https://github.com/nadeo360/friedafetch-mail/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/nadeo360/friedafetch-mail/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/nadeo360/friedafetch-mail/actions/workflows/validate.yml"><img alt="hassfest & HACS" src="https://github.com/nadeo360/friedafetch-mail/actions/workflows/validate.yml/badge.svg"></a>
  <a href="https://github.com/nadeo360/friedafetch-mail/actions/workflows/security.yml"><img alt="Sicherheitsprüfungen" src="https://github.com/nadeo360/friedafetch-mail/actions/workflows/security.yml/badge.svg"></a>
  <a href="https://github.com/nadeo360/friedafetch-mail/releases"><img alt="Release" src="https://img.shields.io/github/v/release/nadeo360/friedafetch-mail?display_name=tag"></a>
  <a href="https://github.com/nadeo360/friedafetch-mail/blob/main/LICENSE"><img alt="MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
</p>

<p align="center"><a href="https://github.com/nadeo360/friedafetch-mail/blob/main/README.md">English</a> · <b>Deutsch</b></p>

# Frieda Postfach – Posteingangs-Automatik für Frieda

**Frieda Postfach** (technischer Name `friedafetch_mail`) ist die Begleit-Integration zu
[**Frieda**](https://github.com/nadeo360/friedafetch), dem MCP-Connector für iCloud und viele weitere Mail-Anbieter
(Gmail, Telekom, GMX, WEB.DE, Posteo, mailbox.org oder jeder IMAP-Server). Frieda gibt KI-Assistenten kontrollierten
Zugriff auf Mails, Kalender, Kontakte und Notizen und handelt nur, wenn sie gefragt wird.
Frieda Postfach ist der Teil, der **selbstständig handelt**:

- **Posteingangsregeln** mit Bedingungen und Aktionen, angewendet auf neue Mails – per **Push** (IMAP IDLE) innerhalb
  von Sekunden oder im Takt – und auf Abruf auf ein ganzes Postfach, mit Probelauf, Verlauf und Verwaltungs-Panel.
- **Belege:** eine Regel-Aktion, die Anhänge (z. B. Rechnungen) in einem Ordner ablegt.
- **Tagesüberblick:** morgens eine Zusammenfassung mit ungelesenen Mails, Regelaktivität, heutigen Terminen und
  Geburtstagen aufs Handy, auf Wunsch von einer KI-Aufgabe in Home Assistant formuliert.
- **KI-Sortierung (optional, standardmäßig aus):** Eine KI deiner Wahl bewertet neue Mails – Kategorie, Wichtigkeit
  1–5 und eine kurze Begründung – und sortiert sie, wenn du es erlaubst, in Ordner. Siehe [KI-Sortierung](#ki-sortierung).
- **Sensoren und Ereignisse** für Automationen: ungelesene Mails, Regeltreffer, Push-Status, wichtige Mails und KI-Nutzung; Ereignisse für jeden Regeltreffer und jede KI-Bewertung. Dazu ein Geburtstags-Sensor.
- **KI-Tools** für die Regeln (`mail_list_rules`, `mail_create_rule`, …), `mail_daily_overview` und den Tab
  *Für dich* (`mail_for_you`, `calendar_add_proposed_event`) und die Kategorien der KI-Sortierung
  (`mail_list_categories`, `mail_correct_category`); sie erscheinen bei den Frieda-Tools des Kontos,
  also in jedem MCP-Client und Sprachassistenten, der Frieda nutzt – frag Assist oder Claude „Was ist heute in meiner
  Mail wichtig?“ oder „Wer schuldet mir noch eine Antwort?“.

Durch die Trennung bleibt Frieda selbst ein reiner Connector: ohne Hintergrundverbindungen, ohne zeitgesteuerte
Aufgaben und ohne Dateizugriffe – solange Frieda Postfach nicht installiert ist.

## Die Frieda-Familie

| Modul | Wofür |
|---|---|
| [**Frieda**](https://github.com/nadeo360/friedafetch) (`friedafetch`) | MCP-Connector: gibt KI-Assistenten kontrollierten Zugriff auf Mail, Kalender, Kontakte und Notizen – bei iCloud, Gmail, Telekom, GMX, WEB.DE, Posteo, mailbox.org oder jedem IMAP-Anbieter. Grundlage der Erweiterungen. |
| [**Frieda Postfach**](https://github.com/nadeo360/friedafetch-mail) (`friedafetch_mail`) | Posteingangs-Automatik: Regeln mit Push, Belege, Pakete, Tagesüberblick, optionale KI-Sortierung. |
| [**Frieda Drop It!**](https://github.com/nadeo360/friedafetch-dropit) (`friedafetch_dropit`) | Löschanträge nach der DSGVO an Datenhändler: Versand in Runden, Fristen, Erinnerungen, Beschwerde-Entwürfe. |

Alle drei installierst du über den Marketplace (HACS). Die Erweiterungen hängen sich an ein Konto, das du in Frieda eingerichtet
hast, nutzen dessen Verbindung und zeigen im Panel dieselbe Kontoauswahl mit den Namen aus Frieda.

## Voraussetzungen

- Home Assistant 2026.10 oder neuer
- **Frieda 3.1 oder neuer** (`friedafetch`; bei älteren Versionen bittet eine Reparatur ums Update) mit mindestens
  einem Konto bei einem Anbieter, den Frieda kennt. Frieda Postfach nutzt dessen Verbindung (Server, TLS und Passwort)
  und fragt selbst nie nach Login oder Passwort. Konten in Frieda ohne Frieda Postfach erscheinen in der Kontoauswahl
  des Panels mit *Einrichten*; das öffnet den Dialog von Home Assistant zum Hinzufügen.

## Installation

1. Home Assistant 2026.11 oder neuer: [Dieses Repository im Marketplace öffnen](https://my.home-assistant.io/redirect/hacs_repository/?owner=nadeo360&repository=friedafetch-mail&category=integration) oder Einstellungen → Marketplace → **Add from link** und `nadeo360/friedafetch-mail` eingeben. Vor 2026.11: HACS → ⋮ → Benutzerdefinierte Repositories → `https://github.com/nadeo360/friedafetch-mail`, Typ *Integration*.
2. **Frieda Postfach** herunterladen und Home Assistant neu starten.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → **Frieda Postfach**, Frieda-Konto auswählen.

**Umstieg von Frieda 1.x:** Regeln, Trefferzähler und Verlauf bleiben, wo sie sind
(`.storage/friedafetch.rules.<konto>`), und werden automatisch übernommen – ebenso die Automatik-Einstellungen
(Intervall, Push, Tagesüberblick). Solange Frieda Postfach fehlt, zeigt Frieda 2.0 für Konten mit gespeicherten
Regeln eine Reparaturmeldung, und es laufen keine Regeln.

## Optionen

Die Optionen haben drei Bereiche: **Automatik und Tagesüberblick** (unten), **KI-Sortierung** (siehe
[KI-Sortierung](#ki-sortierung)) und **Für dich** (siehe [Für dich](#für-dich)).

| Option | Wirkung |
|--------|---------|
| Regeln automatisch anwenden | Regeln auf neue Mails anwenden (Standard: an) |
| Intervall | Minuten zwischen den Takt-Läufen (Standard 5, 1–240); der Takt ist Rückfallebene und deckt andere Postfächer als den Posteingang ab |
| Push | IMAP IDLE: Regeln wenige Sekunden nach Eingang einer Mail im Posteingang anwenden (Standard: an) |
| Tagesüberblick um | `HH:MM`, leer = aus |
| Überblick senden mit | ein `notify`-Dienst wie die Companion-App; leer = Benachrichtigung in Home Assistant |
| KI-Aufgabe für den Überblick | optionale `ai_task`-Entität |
| Geburtstags-Sensor | `sensor.frieda_postfach_<konto>_nachster_geburtstag` anlegen |

Auf Konten, die Frieda im Nur-Lesen-Modus betreibt, läuft nichts automatisch; Probeläufe gehen dort trotzdem.

## Posteingangsregeln

- **Bedingungen** auf `from`, `to`, `cc`, `subject` oder `any` mit `contains`, `equals`, `starts_with`, `ends_with`,
  `domain` (Absender-Domain inkl. Subdomains) oder `regex`; Verknüpfung `all` (Standard) oder `any`.
- **Aktionen:** `move_to` (Ordner), `mark_seen`, `flag`, `delete` (Papierkorb), `save_attachments` (mit optionalem
  `attachments_folder`, z. B. `Belege`) und `stop` (Standard: weitere Regeln für diese Mail überspringen). Löschen
  braucht Friedas Option „Löschen erlauben“; Anhänge werden vor dem Verschieben oder Löschen gespeichert und brauchen
  Friedas Anhang-Ordner (Frieda → Konfigurieren → Tools und Konto).
- **Weiterleiten:** `forward_to` (bis zu 5 Adressen; im Panel „Weiterleiten an“) schickt jede passende Mail als
  Anhang an diese Adressen, mit dem Regelnamen im Text, und zwar jede Mail nur einmal (Frieda merkt sich ihre
  Message-ID). Verlauf und Aktivität zeigen, ob und an wen weitergeleitet wurde. Es gelten Friedas Sende-Regeln:
  „Senden von E-Mails erlauben“ (nicht im Nur-Lesen-Modus), Empfänger-Richtlinie und Stundenkontingent für gesendete
  Mails. Schutz vor Schleifen und Massenversand:
  - Weitergeleitet wird bei neu eingehenden Mails und wenn du im Panel „Jetzt ausführen“ klickst. Automatische und
    von einer KI gestartete Läufe über das ganze Postfach leiten nicht weiter und lassen solche Mails unverändert,
    damit eine Weiterleitung nicht verloren geht.
  - Scheitert eine Weiterleitung oder ist Senden ausgeschaltet, bleibt die Mail ebenfalls unverändert im Ordner: Sie
    wird weder gelöscht noch verschoben oder markiert. Postfach versucht es nicht von selbst erneut; „Jetzt ausführen“
    im Panel holt die Weiterleitung nach.
  - Mails von einer Weiterleitungsadresse, vom Konto selbst und Mails, die Frieda schon weitergeleitet hat
    (Kopfzeile `X-Frieda-Forwarded`), werden nicht weitergeleitet.
  - Höchstens 20 Weiterleitungen pro Lauf; der Rest folgt im nächsten Lauf.
  - Ein Assistent kann eine Weiterleitungsregel nur mit deiner Freigabe anlegen oder ändern. Sind Friedas Freigaben
    aus, geht das nur im Panel.
- **Nur neue Mails** seit dem letzten Lauf werden automatisch verarbeitet. Der allererste Lauf setzt nur die
  Ausgangsbasis. Für Bestandsmails gibt es das Panel oder `mail_run_rules` mit `scope: "all"` (neueste 2000 Mails)
  und `dry_run: true`.
- **Gebündelte Ausführung:** Treffer werden pro Aktion gesammelt und in wenigen IMAP-Befehlen erledigt.
- Friedas Leitplanken gelten: Kontingente, geschützte und verborgene Postfächer; jeder Lauf mit Treffern oder Fehlern
  landet in Friedas Änderungsprotokoll (markiert als manuell, automatisch oder Push).

Beispiel (als Tool-Aufruf):

```json
{
  "name": "Newsletter archivieren",
  "conditions": [{"field": "from", "op": "domain", "value": "newsletter.example.com"}],
  "actions": {"move_to": "Archive", "mark_seen": true}
}
```

**Grenzen.** Unbeaufsichtigte Läufe (Takt, Push) und von einer KI gestartete Läufe ändern höchstens 100 Mails, davon
50 Löschungen, pro Lauf und zählen gegen Friedas Stundenkontingent für Mail-Änderungen; der Rest folgt im nächsten
Lauf. Legt eine KI eine Regel an oder schaltet sie ein, die löscht oder verschiebt, oder wendet sie die Regeln auf das
ganze Postfach an, gelten Friedas Freigaben („Löschen freigeben“, Massenschwelle) und Friedas Injection-Sperre.
Regex-Bedingungen, die Home Assistant bei ungünstigen Betreffzeilen blockieren könnten – verschachtelte Wiederholung
wie `(a+)+` oder Ketten wie `a+a+a+` –, werden beim Speichern abgelehnt; Regex-Bedingungen sehen die ersten
300 Zeichen einer Kopfzeile.

## Panel

**Frieda Postfach** in der Seitenleiste (nur Admins, Deutsch/Englisch). Es nutzt die Design-Bibliothek von Frieda und
sieht daher aus wie Friedas eigenes Panel. Fünf Tabs halten es übersichtlich: **Aktivität**, **Für dich**, **Regeln**,
**KI-Sortierung** und **KI-Protokoll**; jede Tabelle hat Suche, Filter und ein Menü **Spalten** (gespeichert pro
Home-Assistant-Benutzer).

**Aktivität** sieht aus wie ein Mailprogramm: links Ansichten und Ordner, in der Mitte die geprüften Mails, rechts
die gewählte Mail (auf dem Handy öffnet sich die Mail in einem Blatt über der Liste, das du nach unten wegwischst).

- **Eine Zeile pro Mail**, die Frieda Postfach geprüft hat: Absender, Uhrzeit, Betreff und in leisem Grau, was
  passiert ist – die Regel, Kategorie und Wichtigkeit der KI, ein Killswitch-Stopp oder „keine Aktion“; ein Ordner
  nur, wenn die Mail verschoben wurde. Die Tage sind gruppiert (und lassen sich einklappen), die Liste lädt beim
  Scrollen je 50 Mails nach, die Suche umfasst alle. Sie reicht 30 Tage zurück (höchstens 3.000 Mails).
- **Unterhaltungen**: Mails einer Unterhaltung teilen sich eine Zeile – die neueste – mit der Zahl ihrer Mails neben
  dem Absender (*Jede Mail einzeln zeigen* im Menü der Liste schaltet das ab). Eine Antwort gehört zu der Mail, auf die
  sie antwortet (In-Reply-To); fehlt dieser Bezug, schließt sich eine „Re:“-/„AW:“-Mail einer früheren Mail mit
  demselben Betreff aus den letzten 30 Tagen an. Die geöffnete Mail zeigt ihre Unterhaltung, älteste zuerst, mit
  deinen eigenen Antworten aus „Gesendet“.
- **Gelesen und markiert** so, wie es das Postfach gerade hat: ungelesene Mails fallen mit einem Punkt auf, markierte
  tragen eine Fahne – liest oder markierst du eine Mail am iPhone, zeigt die Aktivität das. Verlässt eine Mail ihren
  Ordner (am iPhone archiviert, von einer Regel oder der KI verschoben, gelöscht), findet Frieda sie über ihre
  Message-ID wieder und verfolgt sie dort weiter. Änderungen im Posteingang sieht Frieda mit Push binnen Sekunden;
  alle 10 Minuten schaut sie in alle Ordner mit verfolgten Mails. Unterstützt der IMAP-Server CONDSTORE (RFC 7162) –
  iCloud und die meisten Anbieter tun das –, fragt Frieda nur, ob sich in einem Ordner etwas geändert hat und welche Markierungen seit dem
  letzten Blick anders sind; ohne CONDSTORE liest sie die Markierungen der neuesten 500 Mails mit einer Anfrage je
  Ordner.
- **Ansichten:** alle Mails, nach Ergebnis (KI, Regel, Killswitch, keine Aktion) und nach dem Ordner, in den Frieda
  sie abgelegt hat. Das ist, was Frieda getan hat – beim Öffnen einer Mail sieht Frieda nach, wo sie wirklich liegt
  (eine Suche über ihre Message-ID): noch dort, inzwischen verschoben oder nicht mehr gefunden.
- **Die Mail** zeigt ihren ganzen Weg als Zeitleiste – eingegangen, Regeln geprüft, an die KI übermittelt oder vom
  Killswitch zurückgehalten, Bewertung, Aktion, jede Korrektur. Die Kategorie lässt sich direkt dort korrigieren.
  Jede Mail der Aktivität hält ihre Schritte fest, sobald sie passieren – so bleibt die Zeitleiste vollständig, auch
  wenn der Laufverlauf schon weiter ist; bei älteren Mails werden die Schritte über die Message-ID (sie bleibt beim
  Verschieben erhalten) oder über Betreff und Absender zugeordnet. Auch das Änderungsprotokoll von Frieda verlinkt
  dorthin.
- **Mit Mails arbeiten** wie im Mailprogramm: in der geöffneten Mail (oder für die ausgewählten) *gelesen /
  ungelesen*, *markieren*, *archivieren* (zurück *in den Posteingang*) und *Papierkorb* – mit Friedas Leitplanken:
  nichts im Nur-Lesen-Modus, geschützte und verborgene Ordner bleiben unberührt, das Stundenlimit für
  Mail-Änderungen gilt, der Papierkorb nur, wenn Löschen erlaubt ist, und endgültig gelöscht wird nie. Jede Aktion
  steht in Friedas Änderungsprotokoll und im Verlauf der Mail. **Text anzeigen** lädt den Text der Mail (bereinigt,
  ohne sie als gelesen zu markieren). **Regel erstellen** öffnet den Regel-Editor mit dem Absender als Bedingung.
  Mit Tastatur: j/k nächste/vorige Mail, u gelesen, s markieren, e archivieren, # Papierkorb, z rückgängig,
  / suchen, 1–5 die Tabs; **?** zeigt alle. Auf einem Touchscreen wischst du eine Mail der Liste nach rechts, um sie
  als gelesen (oder ungelesen) zu markieren, und nach links, um sie zu archivieren (oder zurück in den Posteingang zu
  legen). Wie sicher sich die KI war, zeigt eine kleine dreistufige Anzeige neben der Kategorie (sicher, ziemlich
  sicher, unsicher).
- **Lesen:** Der Text zeigt, was neu ist; der zitierte Verlauf einer Antwort („Am … schrieb …:“, Outlook-Köpfe,
  Zeilen mit `>`) und die Signatur klappen weg unter *Zitierten Text anzeigen* und *Signatur*. Weblinks erscheinen als
  kleine Chips mit ihrem echten Ziel (der Host fett), bevor du sie öffnest; alles außer http/https bleibt reiner Text.
  Eine Unterhaltung liest sich wie Nachrichten – deine Antworten rechts, die der anderen links. Jede KI-Kategorie hat
  eine Farbe, gleich in Liste, Lesebereich, Kategorien und Diagrammen.
- **⌘K / Strg+K** öffnet die Befehlspalette: eine Suche für Tabs, Aktionen (neue Regel, *Für dich* neu nachsehen,
  neue KI-Kategorie, die Tasten), Regeln, Kategorien und Mails (auf dem Server gesucht, die ganze Aktivität).
  Pfeiltasten, Enter, Esc.
- **Auf dem Handy** liegen die Tabs unten in Daumennähe, die geöffnete Mail füllt den Bildschirm und schließt mit der
  Zurück-Geste (oder einem Wischen vom linken Rand oder nach unten), langes Drücken auf eine Mail beginnt das Auswählen,
  und die Liste lädt neu, wenn du sie nach unten ziehst. Niedrige Handys (etwa der Außenbildschirm eines Falt-Handys)
  bekommen eine schmalere Titelzeile, Tab-Leiste und Listenkopf; Ansichtsmenü und Suche teilen sich eine Zeile.
- **Falt-Handys** (etwa das iPhone Duo): Aufgeklappt stehen Liste und Mail ab einem Rahmen von 560 px nebeneinander;
  aufgeklappt und gedreht teilen sich die Tabs die Titelzeile. Beim Auf- und Zuklappen bleibt die geöffnete Mail offen
  – sie wechselt zwischen eigener Seite und Lesebereich.
- **Ansichten** *Ungelesen* und *Markiert* (unter *Im Postfach*) zeigen, was das Postfach gerade so hat.
- **Auswählen** (oder ⌘/Strg-Klick, ⇧-Klick für einen Bereich) wählt Mails für **Neu bewerten**: alle einer Ansicht,
  einen ganzen Tag (Heute, Gestern, …) oder einzelne; Mails, die eine Regel erledigt hat, sind nicht für die KI.
  Während des Laufs zeigt jede Mail, ob sie wartet, gerade bewertet wird oder fertig ist.
- **Durchgänge** (unter *Technik*) ist die technische Sicht: ein Eintrag pro Durchgang von Regeln und KI-Sortierung
  (automatische Durchgänge ohne neue Mails werden zusammengefasst); ein Push-Durchgang erscheint sofort als
  „Neue Mail – wird bewertet …“.
- Kleine Statushinweise sagen, wie neue Mails verarbeitet werden (Push, Takt, KI-Modus), und führen dorthin, wo man
  es einstellt.

**Regeln** enthält die Regeln und alles, um sie auszuführen:

- **Eine Statuszeile** sagt, wie neue Mails verarbeitet werden: *sofort per Push* (der Takt läuft als Sicherheitsnetz
  mit), *Prüfung alle N Min.* (Push aus), *Push gestört* (der Takt läuft weiter) oder *Automatik aus*.
- Eine Regeltabelle (Position, Schalter, Name, Bedingungen, Aktionen, Treffer) zum Aufklappen, **+** für eine neue
  Regel und ein ⋮-Menü pro Regel für Bearbeiten, Probelauf nur mit dieser Regel, Reihenfolge, Kopieren und Löschen.
  Eine Regel lässt sich am Griff an ihren Platz ziehen (Hoch/Runter im Menü bleibt für die Tastatur).
- **Vorlagen** für eine neue Regel (Newsletter ins Archiv, Rechnungen ablegen, Benachrichtigungen gelesen,
  Versandinfos ablegen) füllen Name, Bedingungen und Aktionen; die Live-Vorschau zeigt gleich, was sie träfen.
- **Die Wirkung einer Regel:** Eine kleine Linie neben den Treffern zeigt ihre Treffer pro Tag der letzten 30 Tage
  („30 Tage ohne Treffer“ bei einer stillen). Frieda Postfach zählt sie seit 1.0.40 pro Tag und beginnt mit den Läufen,
  die es schon gespeichert hatte.
- **Der Editor** sagt die Regel in einem Satz („Wenn Betreff enthält „Rechnung“, dann: Archiv.“) und zeigt beim Tippen
  eine **Live-Vorschau**: auf wie viele der letzten 300 Mails der Aktivität sie zuträfe, mit den ersten davon. Die
  Aktivität kennt Absender und Betreff; Bedingungen auf An/Cc werden als nicht geprüft genannt.
- **Ausführen** öffnet ein Menü: Probelauf oder echter Lauf über das ganze Postfach oder nur neue Mails; der Bericht
  pro Mail erscheint über den Regeln.

**KI-Sortierung** enthält den Modus, einen **Überblick** (die Kategorien der letzten Bewertungen als Ring mit den
Korrekturen je Kategorie und die Treffsicherheit je Woche) und die Kategorien; **KI-Protokoll** alles, was an eine KI
ging. Bei mehreren Konten
erscheint oben eine Kontoauswahl. Freigaben und Änderungsprotokoll bleiben im Panel von Frieda, dessen Überblick
auch zeigt, ob Frieda Postfach läuft.

**Rückgängig statt Nachfragen:** Was sich zurücknehmen lässt, passiert sofort, und eine ruhige Leiste unten sagt, was
geschehen ist, mit **Rückgängig** daneben (oder Taste z) – bei gelesen/ungelesen, markieren, archivieren, zurück in
den Posteingang und Papierkorb (jede Mail kommt zurück in den Ordner, aus dem sie kam; schon gelesene Mails bleiben
gelesen), beim Löschen einer Regel (sie kommt mit ihren Treffern an ihren Platz zurück) oder einer KI-Kategorie und
beim Ausblenden oder Korrigieren in *Für dich*. Die Leiste bleibt etwa acht Sekunden und wartet, solange Zeiger oder
Fokus auf ihr sind. Nur was sich nicht zurücknehmen lässt, fragt weiter vorher: Listen leeren, Abmelden, Neu bewerten
(es kostet KI-Anfragen) und Läufe über das ganze Postfach.

**Schnell prüfen:** War sich die KI bei Mails unsicher, zeigt *Unsichere prüfen* (oder Taste q) sie als Karten
nacheinander: die Kategorien als Knöpfe mit den Tasten 1–9, Enter für „passt“, → zum Überspringen; auf dem Touchscreen
wischt man die Karte nach rechts (passt) oder links (überspringen). Jede Antwort ist eine Korrektur oder Bestätigung,
aus der die KI als Beispiel lernt; eine bestätigte Mail gilt nicht mehr als unsicher.

**Absenderprofil:** Der Name des Absenders in der geöffneten Mail öffnet alles zu dieser Adresse: ihre Mails der
letzten 30 Tage, wie viele gelesen, ungelesen oder markiert sind, die KI-Kategorien und Regeln, die sie trafen, ihren
Newsletter (mit Abmelden), ihre Pakete und ihre letzten fünf Mails – unten mit *Regel erstellen* und *Alle Mails
zeigen*.

**Heute getan:** Das Uhr-Symbol oben hält die Aktionen von heute auf diesem Gerät fest (auch wenn die
Rückgängig-Leiste schon weg ist), jede mit *Rückgängig*, solange sie sich zurücknehmen lässt. Der Browser hält dabei nur eine Textzeile und ein Token;
was ein Rückgängig zurückbringt, bleibt in Home Assistant, jeder Schritt läuft nur einmal (Leiste oder Liste), und
Kategorien kommen nur zurück, solange sie seitdem niemand geändert hat. **Kompakte Darstellung**
(Befehlspalette) macht Listen und Verlauf dichter, ebenfalls je Gerät. Auf Tablets und Handys stehen die Ansichten der
Aktivität als Chips über der Liste, und leere Listen zeigen einen ruhigen Hinweis mit Frieda statt einer leeren
Fläche.

## Dashboard-Karte

Eine Karte für jedes Dashboard zeigt die Pakete unterwegs (die heute kommen zuerst, mit Zeitfenster und
Verfolgungslink), die wichtigen Mails von heute (ein Tippen öffnet sie im Panel) und ob Frieda Postfach funktioniert
(die Gründe des Sensors *Problem*, sonst *Alles läuft*), unten die Zahl der ungelesenen Mails. Hinzufügen über
*Dashboard bearbeiten → Karte hinzufügen → Frieda Postfach* oder in YAML:

```yaml
type: custom:friedafetch-mail-card
# alles optional:
device_id: 0123456789abcdef   # das Frieda-Postfach-Gerät eines Kontos (Standard: das erste)
parcels: true                 # Pakete unterwegs
important: true               # wichtige Mails von heute
title: Post
compact: true                 # nur eine Zeile: „1 heute · 1 abholen (bis Fr) · 3 unterwegs“
```

Oben in der Paketliste steht dieselbe Zeile; ein Tippen darauf öffnet die Pakete im Panel. Als kleine Kachel gibt es
*Frieda Postfach – Pakete* (`type: custom:friedafetch-mail-parcels-card`): nur diese eine Zeile, ein Tippen öffnet die
Paketliste.

Sie liest nur die Sensoren des Kontos und funktioniert deshalb auch für Benutzer ohne Admin-Rechte (eine Mail im
Panel öffnen braucht einen Admin).

## KI-Sortierung

Die KI-Sortierung ist **aus** und analysiert nichts, bis du sie bewusst einschaltest: *Einstellungen → Geräte &
Dienste → Frieda Postfach → Konfigurieren → KI-Sortierung*, dort **KI-Sortierung verwenden** einschalten und eine
**KI-Entität** wählen (eine `ai_task`-Entität, z. B. von Google Generative AI, OpenAI oder einem lokalen
Ollama-Modell). Fehlt eines von beiden, geht keine Mail an eine KI.

So funktioniert es:

1. Neue Mails im Posteingang laufen zuerst durch deine Regeln. Bewertet wird nur, was danach noch im Posteingang
   liegt, per Push oder im Takt (bei ausgeschalteter Automatik nur über **Neueste bewerten** im Panel). Der erste
   Lauf setzt nur einen Startpunkt; ältere Mails werden nie automatisch bewertet.
2. Die KI erhält Absender, Empfänger und Betreff – die ersten 1.000 Zeichen des Textes nur, wenn du es erlaubst.
3. **Killswitch:** Mails von gesperrten Absendern oder Domains (z. B. Bank, Arzt) und Mails mit einem Sperrbegriff
   (z. B. Diagnose, Gehalt, Passwort) in Betreff, Absender oder Text erreichen nie eine KI – auch nicht bei
   eingeschalteter KI-Sortierung. Die Prüfung läuft lokal in Home Assistant, bevor etwas gesendet wird, und gilt auch
   für den KI-Tagesüberblick.
4. Sie antwortet mit einer deiner **Kategorien**, einer **Wichtigkeit** von 1 (unwichtig) bis 5 (braucht heute
   Aufmerksamkeit) und einer kurzen Begründung. Kategorien sind Beschreibungen in Alltagssprache, die du im Panel
   bearbeitest.
5. Im Modus **Nur bewerten** (Standard) wird nichts verändert; die Bewertungen erscheinen im Panel. Im Modus
   **Aktionen der Kategorie ausführen** kann jede Kategorie die Mail in einen Ordner verschieben, als gelesen und als
   markiert setzen; ab einer gewählten Wichtigkeit wird sie markiert und gemeldet (über den `notify`-Dienst des
   Tagesüberblicks, sonst als Benachrichtigung in Home Assistant). Löschen oder Senden kann die KI nie.

Im Panel korrigierst du eine Bewertung, indem du die richtige Kategorie wählst; bis zu 30 Korrekturen gehen als
Beispiele an die KI. Ein Stundenlimit (Standard 30) begrenzt die KI-Aufrufe; jede Mail wird automatisch höchstens
einmal bewertet. Eine KI-Antwort darf bis zu 5 Minuten dauern; eine Mail ohne Antwort wird im nächsten Durchgang
bewertet.

**Bekannte Absender ohne KI** (Option, standardmäßig an): Hat die KI die Mails eines Absenders dreimal in Folge gleich
und jedes Mal sicher eingeordnet, sortiert Frieda seine nächsten Mails selbst – in dieselbe Kategorie mit derselben
Wichtigkeit, ohne etwas zu senden und ohne das Stundenlimit zu belasten. Die Aktivität zeigt sie mit einem
Personen-Symbol, der Verlauf sagt *Als bekannter Absender eingeordnet*, das KI-Protokoll zählt sie. Jedes zehnte Mal
schaut die KI wieder hin; nach einer Korrektur, bei einem Betreff, der die Bewertung beeinflussen will, und bei *Neu
bewerten* entscheidet immer die KI.

**Korrigieren mit Aktion:** Verschiebt, markiert oder kennzeichnet die gewählte Kategorie Mails, fragt die Mail,
ob das jetzt passieren soll; von selbst macht Frieda das nur bei neuen Mails.

**Knöpfe in Benachrichtigungen:** Ist die Companion-App der Benachrichtigungsdienst, trägt die Benachrichtigung
einer wichtigen Mail *Gelesen* und *Archivieren*; ein Tippen erledigt das wie im Panel.

**Neu bewerten:** Nach geänderten Kategorien wählst du unter *Aktivität* Mails aus (einzelne, einen ganzen Tag
oder alles, was eine Ansicht zeigt) oder öffnest eine einzelne Mail und wählst **Neu bewerten**. Die Mails gehen mit
den aktuellen Kategorien erneut an die KI – Killswitch und Stundenlimit gelten wie immer –, und inzwischen verschobene
Mails werden über ihre Message-ID im neuen Ordner gefunden. Auf Wunsch laufen danach die Aktionen der neuen
Kategorie. Die Neubewertung läuft im Hintergrund mit Fortschritt und lässt sich sofort abbrechen – auch während die KI
noch antwortet oder die Neubewertung darauf wartet, dass neue Mail einsortiert ist; ist das Stundenlimit
aufgebraucht, wartet sie auf die nächste Stunde und macht dann von selbst weiter. Die frühere Bewertung bleibt im
Verlauf der Mail sichtbar. Aktionen, die Mails verändert haben, stehen in Friedas Änderungsprotokoll.

**Unsichere Bewertungen:** Zu jeder Bewertung sagt die KI, wie sicher sie ist. Bewertungen, bei denen sie unsicher war,
sind in der Liste markiert und haben unter *Aktivität* eine eigene Ansicht, *Unsicher* – dort lohnt der erste Blick.
Korrigierst du eine, verschwindet sie aus der Ansicht.

**Treffsicherheit:** Unter *KI-Sortierung* schickt *Treffsicherheit prüfen* deine zuletzt korrigierten Mails (bis zu
20) mit den aktuellen Kategorien noch einmal an die KI – jede ohne ihre eigene Korrektur unter den Beispielen – und
zeigt, wie viele dort landen, wo du sie hingelegt hast, und welche noch daneben liegen. Für den Vergleich von Modellen
lässt sich eine andere KI-Entität wählen. Nichts wird gespeichert oder verändert; die Prüfung zählt aufs Stundenlimit,
der Killswitch gilt.

**Für deinen Assistenten:** Solange die KI-Sortierung an ist, zeigen Friedas `mail_search`, `mail_get` und
`mail_daily_overview` (und die wichtigen Mails von `mail_for_you`) die Kategorie jeder Mail: Name, wie sie zustande kam
(`ai`, `known_sender`, `rule` für eine Regel, die sie in den Ordner der Kategorie verschoben hat, `correction`) und wie
sicher die KI war. `mail_search` nimmt `category` (zusammen mit `since`, `before` und den anderen Filtern) und sucht
dann in allen Ordnern, in denen Mails dieser Kategorie liegen – für Fragen wie „Was wurde seit gestern verschickt?“.
`mail_list_categories` listet die Kategorien mit Beschreibung, Aktionen und bisheriger Treffsicherheit, damit dir ein
Assistent ein paar Tage beim Prüfen der Sortierung hilft, bevor du die Aktionen einschaltest; `mail_correct_category`
meldet eine falsche Kategorie (oder bestätigt eine richtige) und zählt wie eine Korrektur im Panel, ohne die Mail zu
verschieben. Die Kategorie in `mail_search` und `mail_get` braucht Frieda 3.2.

**Mit Frieda beschreiben:** Neben **+** für eine neue Kategorie öffnet *Mit Frieda beschreiben* ein kurzes Gespräch:
Du sagst in eigenen Worten, welche Mails dazugehören und was mit ihnen passieren soll, und die gewählte KI-Entität
macht daraus einen Vorschlag – Name, Beschreibung für die sortierende KI, Ordner, Markieren, Als gelesen markieren –,
den du von Hand ändern und in bis zu fünf Runden verfeinern kannst. Sie weist auf eine ähnliche bestehende Kategorie
hin und fasst die Beschreibung so, dass beide getrennt bleiben. An die KI gehen nur deine Nachrichten sowie Namen und
Beschreibungen deiner Kategorien und die Ordnernamen, keine Mails; jede Runde steht als *Kategorie-Assistent* im
KI-Protokoll und zählt aufs Stundenlimit. Ein optionaler **Probelauf** bewertet deine letzten 20 bewerteten Mails mit
der vorgeschlagenen Kategorie erneut (Limit und Killswitch gelten, nichts wird gespeichert oder verschoben). Gespeichert
wird erst mit **Übernehmen**.

Die Panel-Karte **An KI übermittelt** zeigt, was an eine KI ging: Aufrufe und Zeichen heute, in 7 und 30 Tagen,
wie viele davon mit Mailtext, je KI-Entität und Zweck (Sortierung, Tagesüberblick), und ein Protokoll jeder
Übermittlung mit den gesendeten Feldern – dazu jede Mail, die der Killswitch zurückgehalten hat, mit Grund. Das
Protokoll bleibt lokal.

| Option | Wirkung |
|--------|---------|
| KI-Sortierung verwenden | Hauptschalter, standardmäßig aus |
| KI-Entität | die bewertende `ai_task`-Entität; Pflicht |
| Was die KI darf | *Nur bewerten* (Standard) oder *Aktionen der Kategorie ausführen* |
| Auch den Text senden | die ersten 1.000 Zeichen (Standard: aus – nur Absender, Empfänger und Betreff) |
| Höchstens so viele Bewertungen pro Stunde | 1–200, Standard 30 |
| Bei wichtigen Mails benachrichtigen | aus, ab Wichtigkeit 3, 4 oder nur 5 (nur im Aktionsmodus) |
| Killswitch: Absender/Domains | Mails von ihnen nie an eine KI senden, eine pro Zeile |
| Killswitch: Begriffe | Mails mit einem dieser Begriffe nie an eine KI senden, einer pro Zeile |

## Sensoren und Ereignisse

Neben dem Geburtstags-Sensor bekommt jedes Konto diese Sensoren (wenn Mail in Frieda aktiviert ist):

| Sensor | Wert |
|---|---|
| Ungelesen im Posteingang | ungelesene Mails im Posteingang (alle 5 Minuten und nach jedem Regellauf geprüft) |
| Regeltreffer heute | Mails, auf die Regeln heute angewendet wurden; Attribute: Läufe heute, letzter und nächster Lauf |
| Push | `listening`, `connecting`, `error`, `unsupported`, `stopped` oder `off` (Diagnose); die Attribute `state_*` zeigen den Blick auf gelesen/markiert (CONDSTORE, Modus, letzter Blick, Fehler) |
| Wichtige Mails heute | nur mit KI-Sortierung: Mails ab der Benachrichtigungsschwelle (sonst ab 4), die letzten fünf als Attribute |
| KI-Bewertungen diese Stunde | nur mit KI-Sortierung: Bewertungen in der laufenden Stunde, Limit und Modus als Attribute (Diagnose) |
| Pakete unterwegs | noch nicht zugestellte Pakete; Attribute: wie viele heute kommen, und die Liste mit Versanddienst, Nummer, Shop, Status, voraussichtlichem Tag (oder Schätzung), Zeitfenster, Tagen Verspätung, Ort (ohne Code) und Verfolgungslink |
| Pakete (Kalender) | erwartete Pakete und der letzte Abholtag (abschaltbar unter *Optionen → Pakete*) |

Dazu ein binärer Sensor **Problem** (Diagnose), der an ist, solange etwas nicht funktioniert, mit den Gründen im
Attribut `problems` – jeweils Art, seit wann und ein Detail:

| Art | Wann |
|---|---|
| `push` | Push lauscht seit mehr als 15 Minuten nicht (Neuverbindungen beim Neustart von Router oder Server sind in Ordnung) |
| `look` | der Blick auf gelesen/markiert ist fehlgeschlagen |
| `ai` | die KI-Sortierung ist an und ihre letzte Bewertung schlug fehl (KI-Aufgabe nicht erreichbar, Zeitüberschreitung) |
| `pass_slow` | ein Durchlauf neuer Mails läuft seit mehr als 10 Minuten |
| `throttled` | der Anbieter bittet ums Bremsen; das Attribut `throttle` zeigt, bis wann die Hintergrundarbeit pausiert |
| `for_you` | die letzte Aktualisierung von *Für dich* schlug fehl |

Ein Problem, das eine Stunde anhält, erscheint auch unter *Einstellungen → Reparaturen*, mit Konto und Gründen; die
Reparatur verschwindet von selbst, sobald wieder alles funktioniert. Antwortet der Anbieter mit `[THROTTLED]`, `[LIMIT]` oder
„too many connections“, pausieren Timer, Push-Durchläufe und Blick 5 Minuten (mit jeder weiteren gedrosselten Antwort
verdoppelt, bis zu einer Stunde), statt sich sofort neu anzumelden; was in der Zwischenzeit kam, holt der nächste
Durchlauf ab.

Automationen können auf diese Ereignisse reagieren (die Daten bleiben auf dem Ereignisbus von Home Assistant):

| Ereignis | Wann | Daten |
|---|---|---|
| `friedafetch_mail_rule_matched` | eine Regel wurde auf eine Mail angewendet (nur echte Läufe, höchstens 25 pro Lauf) | `account`, `rule`, `rule_id`, `trigger`, `mailbox`, `uid`, `subject`, `from`, `move_to`, `delete`, `mark_seen`, `flag`, `forward_to` |
| `friedafetch_mail_rated` | die KI hat eine Mail bewertet | `account`, `uid`, `subject`, `from`, `from_domain`, `category`, `importance`, `reason`, `mode`, `applied` |
| `friedafetch_mail_important` | wie `rated`, ab der Wichtigkeits-Schwelle | wie bei `rated` |
| `friedafetch_mail_package` | ein Paket hat seinen Status geändert (aus einer Versandmail oder dem Live-Status von DHL), oder eine Erinnerung (`reminder`: `pickup_due`, `late`) | `account`, `status`, `previous`, `kind` (`parcel`/`return`), `carrier`, `number`, `url`, `shop`, `order`, `eta`, `window`, `late`, `live`, `subject`, `updated`, `reminder` |

```yaml
triggers:
  - trigger: event
    event_type: friedafetch_mail_important
actions:
  - action: notify.mobile_app_iphone
    data:
      title: "{{ trigger.event.data.from }}"
      message: "{{ trigger.event.data.subject }} ({{ trigger.event.data.reason }})"
```

## Tagesüberblick

Zur eingestellten Uhrzeit sammelt Frieda Postfach ungelesene Mails seit gestern (ohne Newsletter), die
Regelaktivität der letzten 24 Stunden, die heutigen Termine und Geburtstage der nächsten 7 Tage und schickt sie über
den gewählten `notify`-Dienst. Mit einer `ai_task`-Entität wird daraus ein kurzer Text; Betreffzeilen gehen dabei als
Daten mit der Anweisung hinein, darin enthaltenen Aufforderungen nicht zu folgen. Die Aktion
`friedafetch_mail.send_digest` sendet den Überblick auf Abruf (optional für ein `account`) und liefert den Text zurück.
Nur Administratoren dürfen sie aufrufen, denn der Text nennt Absender und Betreffzeilen ungelesener Mails.

## Für dich

Der Tab **Für dich** im Panel sammelt, was Frieda dir abnimmt. Alles wird in Home Assistant aus dem Postfach, der
Aktivität und den Kontakten ermittelt; davon geht nichts an eine KI, und ohne deinen Klick passiert nichts.

- **Heute** – als Erstes im Tab: ein Zeitstrahl des Tages mit den Paketen, die heute kommen (mit Zeitfenster), den
  Terminen von heute, wichtigen Mails und Mails wichtiger Absender, einer Markierung „jetzt“ und darunter den offenen
  Antworten *Ohne Uhrzeit*. Jeder Eintrag führt zu seiner Mail oder Karte.
- **Pakete nach Tagen:** Die Paketliste ist geordnet nach *Heute* (auch Überfälliges und Probleme), *Abholen*,
  *Morgen*, *Diese Woche*, *Später*, *Noch ohne Termin*, *Rücksendungen* und *Angekommen*. Jedes Paket hat eine ruhige
  Zeile: was drin ist (sonst der Shop), darunter wann und von wem – etwa *10:00–14:00 · Beispielshop · Paket 2 von 3
  (1 schon da)*, wenn eine Bestellung in mehreren Paketen kommt. Wo du etwas tun kannst, steht genau eine Frage oder
  ein Knopf darunter; bei einem Abholpaket zeigt **Code** den Abholcode groß zum Vorzeigen am Schalter. Ein Tippen auf
  das Paket öffnet die Details: Fortschritt, Zeitfenster, Live-Status, Sendungsnummer (zum Kopieren), *Verfolgen*, Inhalt
  und *Woher?*.
- **Deine Woche** – was angekommen ist (im Vergleich zur Woche davor), was Regeln erledigt haben, wie oft die KI richtig
  lag (bewertet minus korrigiert), was noch ungelesen ist. Kleine Linien zeigen die letzten acht Wochen für Mails,
  Regeln und Trefferquote (Frieda Postfach behält eine Zusammenfassung jeder abgeschlossenen Woche; die Aktivität
  selbst behält 30 Tage). *Ohne dich erledigt* zählt, was Regeln und KI sortiert haben (mit einer groben Zeit bei
  10 Sekunden je Mail). Mit *Wochenrückblick am* kommt das an dem Tag auch als Benachrichtigung.
- **Termine aus Mails** – braucht die KI-Sortierung: Die KI nennt einen Termin oder eine Frist, die sie in einer Mail
  liest, die sie ohnehin bewertet (dieselben Daten, keine zusätzliche Anfrage). Du prüfst Titel und Zeit und trägst
  ihn mit einem Klick in einen Kalender ein; die Benachrichtigung zu einer wichtigen Mail bekommt den Knopf *In
  Kalender* (der Kalender aus den Optionen). Kalender, die Frieda schützt, werden nie angeboten.
- **Wartet auf Antwort** – Mails von dir an Menschen (nicht an No-Reply-Adressen oder dich selbst), auf die nach
  *Wartet auf Antwort nach* Tagen keine Antwort kam (Standard 3, 0 = aus). Als Antwort zählt eine Mail, die sich auf
  deine bezieht (In-Reply-To / References) oder seitdem von dieser Person kam – im Posteingang, im Archiv oder in einem
  Ordner deiner Regeln und Kategorien.
- **Regelvorschläge** – ein Absender, dessen Mails du mindestens dreimal und in 80 % der Fälle innerhalb von 30 Tagen
  in denselben Ordner verschoben (oder gelöscht) hast und den noch keine Regel erledigt. *Regel anlegen* öffnet den
  Editor damit ausgefüllt.
- **Abos** – Newsletter der letzten 30 Tage, die am seltensten gelesenen zuerst. *Abmelden* arbeitet wie Friedas
  `mail_unsubscribe`: Ein-Klick-Link, sonst die Abmelde-Mail (braucht *E-Mails senden erlauben*), sonst öffnet sich
  die Seite für dich – und Frieda fragt danach, ob es dort geklappt hat. Ein Eintrag pro Absender-Website (shop@ und
  support@ eines Shops sind ein Newsletter). Zwei Tabs trennen sie: *Abonniert* und *Abgemeldet*; einer, der drei Tage nach der
  Abmeldung noch schreibt, kommt mit Hinweis und *Erneut abmelden* zurück. Ausblenden (das Auge) nimmt ihn sofort von
  der Liste.
- **Pakete** – ohne KI aus Versandmails erkannt: Versanddienst (DHL, DPD, Hermes, GLS, UPS, FedEx, TNT, GO! Express,
  Österreichische Post, Schweizerische Post, Liefery, Amazon Logistics),
  Sendungsnummer, Status (unterwegs, kommt heute mit Zeitfenster, liegt zur Abholung bereit, zugestellt, Problem) und
  der voraussichtliche Tag. Eine Versandmail wird einmal gelesen, gleich nach ihrem Eingang; Sendungsnummern zählen nur
  neben einem Wort wie „Sendungsnummer“, in einem Verfolgungslink des Versanddienstes oder in einer unverwechselbaren
  Form, damit Bestellnummern nicht für Pakete gehalten werden. Updates ohne Nummer gehören zu ihrem Paket (gleicher
  Absender innerhalb einer Woche), und eine Mail des Versanddienstes, die den Shop nennt („von APPLE“), zur Bestellung
  des Shops. *Verfolgen* öffnet die Seite des Versanddienstes, *Bestellung* die Bestellseite des Shops (Amazon, eBay,
  Apple), wenn kein Versanddienst bekannt ist – nie einen Link aus der Mail. Zugestellte Pakete bleiben einen Tag stehen. Der Sensor *Pakete unterwegs* und das Ereignis
  `friedafetch_mail_package` machen Automationen möglich.
  **Was drin ist:** Auch Bestellbestätigungen zählen (Schritt *Bestellt*), mit ihren Artikeln – in den üblichen Formen
  „1 x Name“, Amazons „Name / Menge: 1“, eBays „Name / Artikelnr.“, Apples „Name / Preis / Anzahl“, sonst der Name im
  Betreff („Bestellt: „…“ und 1 weiterer Artikel“); Versandkosten, Summen und Gebühren sind keine Artikel. Die
  Bestellnummer verbindet die Bestellung mit ihren Versandmails. Eine Versandmail mit eigener Liste zeigt diese; eine
  ohne (Apple, viele Shops) bekommt die bestellten Artikel, die sie nennt – so zeigt ein Paket, was in *ihm* ist, auch
  wenn eine Bestellung in mehreren Paketen kommt (eine andere Sendungsnummer ergibt ein eigenes Paket). Bis dahin zeigt
  die Zeile die Artikel der Bestellung mit einem Einkaufswagen („laut Bestellung“). Eine Bestellung ohne Artikel (ein
  Download) und eine Mail mit nur einem Wort wie „versendet“ (eine verschickte Anfrage) sind keine Pakete; nur
  bestellte zählen nicht als unterwegs.
  **Woher?** (in den Details eines Pakets) zeigt die Mails, aus denen es zusammengesetzt ist, neueste zuerst, mit dem,
  was Frieda in jeder erkannt hat (Nummer, Bestellung, voraussichtlicher Tag, genannter Shop). Ist etwas schiefgegangen,
  korrigierst du es dort: *Als eigenes Paket* nimmt eine Mail heraus, *Gehört zu* + *Zusammenführen* vereint zwei
  Pakete, *Kein Paket* blendet es aus, und *Nie Pakete von …* übergeht die Domain des Absenders ab dann
  (*Zurücknehmen* neben *Keine Pakete von* in der Karte). Frieda merkt sich diese Korrekturen (und deine Antworten
  *Angekommen* / *Fehlt noch*) an den Mails, um die es geht – sie gelten also weiter, wenn ein Update neue Muster
  bringt und die Versandmails neu gelesen werden.
  **Länger keine Neuigkeit:** Manche Shops schreiben, wenn ein Paket losgeht, aber nie, wenn es ankommt. Ein Paket
  unterwegs ohne Neuigkeit seit 4 Tagen (2 Tage nach seinem voraussichtlichen Tag oder am Tag nach „kommt heute“) fragt
  *Seit 6 Tagen keine Neuigkeit – angekommen?* mit **Angekommen** und **Fehlt noch** (dann fragt Frieda in drei Tagen
  wieder). Markierst du ein solches Paket als angekommen, lernt Frieda, dass sein Shop keine Zustellung meldet: Das
  nächste stille Paket dieses Shops gilt von selbst als *wohl zugestellt*, mit *Fehlt noch* zum Zurückholen;
  *Wieder nachfragen* neben *Ohne Zustellmeldung* in der Karte vergisst es. Paketdienste lernt Frieda so nie.
  *Ist angekommen* unter *Woher?* geht bei jedem Paket.
  Jedes Paket zeigt, wie weit es ist – unterwegs → heute → zugestellt (oder abholbereit → abgeholt) –, und eines, das
  heute mit Zeitfenster kommt, zeigt das Fenster auf dem Tag mit einer Marke für jetzt.
  **Wo es ist:** *zugestellt am Ablageort*, *im Briefkasten* oder *beim Nachbarn*; ein Paket, das in einer Filiale,
  Packstation oder einem Paketshop wartet, zeigt den Ort, seine Adresse, den Code für den Schalter (antippen zum
  Kopieren) und den letzten Abholtag. Eine Sendungsnummer, die ein Versanddienst an einen anderen übergibt (Post AT →
  DHL), bleibt ein Paket.
  **Überfällig:** Ein Paket nach seinem voraussichtlichen Tag zeigt *3 Tage überfällig* mit *Angekommen* und *Shop
  fragen* – das öffnet einen Entwurf in deinem Mailprogramm (Bestellung, Sendungsnummer, erwarteter Tag); Frieda sendet
  ihn nie. **Schätzung:** Frieda lernt, wie viele Tage Pakete pro Versanddienst und pro Shop brauchen; ein Paket ohne Tag
  zeigt dann *ca. Di* (geschätzt).
  **Welcher Shop:** Ein Paket eines Versanddienstes ohne Shop nimmt den Shop aus dessen Betreff („Ihre Beispiel Sendung
  …“) oder schlägt die eine offene Bestellung der Tage davor vor (*Zusammenführen*); unter *Woher?* kannst du den Shop
  selbst benennen.
  **Rücksendungen:** „Rücksendung erhalten“, „Erstattung veranlasst“ und Ähnliches (am Betreff) ergeben eine eigene
  Rücksendung: angemeldet → beim Shop → erstattet; zwei Wochen, nachdem der Shop sie erhalten hat, fragt Frieda, ob das
  Geld da ist.
  **Kalender, Erinnerungen, Live-Status:** Der Kalender *Pakete* zeigt erwartete Pakete (mit Zeitfenster) und den letzten
  Abholtag; das Ereignis `friedafetch_mail_package` kommt auch mit `reminder: pickup_due` (am Abend vor dem letzten Tag)
  und `reminder: late` (einmal). Unter *Optionen → Pakete* kannst du einen eigenen, kostenlosen DHL-API-Schlüssel
  eintragen (developer.dhl.com, „Shipment Tracking – Unified“): Frieda fragt dann etwa alle 30 Minuten bei DHL nach dem
  Status offener DHL-Pakete – nur deren Sendungsnummern gehen an DHL. Assistenten bekommen das Werkzeug
  `mail_parcels` („Wann kommt mein Paket?“, „Wo hole ich es ab?“). Gibt es offene DHL-Pakete und noch keinen
  Schlüssel, bietet die Paketliste den Live-Status an (*Einrichten* mit Link zum Schlüssel oder *Nicht nötig*). Beim
  Speichern fragt Frieda DHL einmal, ob es den Schlüssel annimmt: Ein abgelehnter wird gleich dort genannt und nicht
  behalten; das Konto läuft weiter (kein Neustart), und das Panel bleibt, wo es ist. Unter der Liste sagt dann eine
  Zeile *DHL-Live-Status an · zuletzt abgefragt 19:52* – oder was nicht klappt – mit *Schlüssel ändern*.
  **Hinweise aufs Handy:** Mit einem Benachrichtigungsdienst unter *Optionen → Automatik* (etwa die Companion-App)
  meldet Frieda, wenn ein Paket angekommen ist und wo es liegt, wenn es zum Abholen bereitliegt (mit Ort, Code und
  Frist, Knopf *Abgeholt*), bei Problemen und wenn es überfällig ist (Knopf *Ist angekommen*). Morgens kommt eine
  Nachricht mit allem, was heute kommt oder abgeholt werden muss (*Optionen → Pakete*, Standard 7:30; leer = aus); ein
  Paket, das sie schon nennt, meldet sich nicht noch einmal mit „Kommt heute“. Mit einer *Person* erinnert Frieda beim
  Heimkommen einmal an Pakete beim Nachbarn oder zum Abholen. Ein Tippen auf die Benachrichtigung öffnet die Paketliste.
  Ohne Benachrichtigungsdienst gibt es keine Paketmeldungen (auch keine in Home Assistant).
  **Paket von Hand:** *+ Paket* nimmt eine Sendungsnummer ohne Mail auf (von privat, aus Kleinanzeigen); der
  Versanddienst wird aus der Nummer erkannt oder gewählt. Kommt später eine Mail mit dieser Nummer, gehört sie zu
  diesem Paket; mit DHL-Schlüssel folgt ihm der Live-Status. *Rückgängig* nimmt es zurück.
  **Ausnahmen:** Unter der Liste, eingeklappt unter einer Zeile, stehen die Shops, bei denen Frieda nicht mehr
  nachfragt (sie melden nie eine Zustellung), und die Absender, die keine Pakete schicken – mit Namen, jeder mit eigenem
  ×, um ihn zurückzunehmen. Eine Relay-Adresse wie Apples „E-Mail-Adresse verbergen“ wird nie als stiller Shop gelernt.
- **Wichtige Absender** – Kontaktgruppen (oder alle Kontakte) und Adressen oder Domains, die du nennst. Ihre Mails gehen
  nie unter: Die KI stuft sie mindestens als wichtig ein, und sie werden sofort gemeldet, auch ohne KI-Sortierung.
  In der Aktivität tragen sie einen Stern.

Verschiebst du eine von der KI einsortierte Mail in den Ordner einer anderen Kategorie, lernt die KI auch daraus:
Frieda nimmt das als Korrektur (in der Zeitleiste der Mail als *Von dir korrigiert (verschoben)*), genau wie eine
Korrektur im Panel.

| Option (Für dich) | Wirkung |
|-------------------|---------|
| Wichtige Absender: Kontaktgruppen | Gruppen der Kontakte des Kontos (wo der Anbieter Kontakte hat), oder *Alle Kontakte* |
| Wichtige Absender: Adressen und Domains | eine pro Zeile |
| Ihre Mails sofort melden | mit dem Benachrichtigungsdienst des Tagesüberblicks (Standard: an) |
| Kalendereinträge aus Mails vorschlagen | die KI nennt Daten, die sie liest (Standard: an; braucht die KI-Sortierung) |
| Kalender für Einträge aus der Benachrichtigung | leer = der erste Kalender, in den Frieda schreiben darf |
| Wartet auf Antwort nach (Tagen) | Standard 3, 0 = aus |
| Wochenrückblick am | ein Wochentag oder aus, zur Uhrzeit des Tagesüberblicks (sonst 18:00) |

## Sicherheit

Frieda Postfach bringt keine eigenen Zugangsdaten und keine eigenen Netzwerk-Endpunkte mit. Es nutzt Friedas
Verbindung, Leitplanken und Änderungsprotokoll; die Push-Verbindung ist eine zweite IMAP-Sitzung, die nur auf neue
Mails wartet. Die Tools von Frieda Postfach folgen Friedas Optionen: Schreibende Regel-Tools verschwinden im
Nur-Lesen-Modus, und Freigaben gelten wie für jedes andere Frieda-Tool. Siehe [SECURITY.md](https://github.com/nadeo360/friedafetch-mail/blob/main/SECURITY.md).

**Mails bleiben Text.** Betreffs, Absender, Inhalte und KI-Antworten erscheinen in Panel und Karte nur als Text; Links
öffnen nur für http(s), und Links, deren Host in Punycode geschrieben ist (`xn--…`, Buchstaben, die anderen
gleichen), sind als Doppelgänger markiert. Rückgängig-Tokens sind 256-Bit-Zufallswerte. Jedes Release-Zip enthält
`integrity.json`; weicht eine Datei vom Release ab, nennt eine Reparatur sie. `scripts/verify_release.sh vX.Y.Z`
prüft ein heruntergeladenes Release (Prüfsumme und signierte Herkunft).

**Diagnose** (Einstellungen → Geräte & Dienste → Frieda Postfach → ⋮ → Diagnose herunterladen) enthält Versionen,
Optionen, den Aufbau der Regeln, Automatik- und Push-Status, Läufe und KI-Nutzung als Zahlen sowie die Größe der
Aktivität und ob der Server CONDSTORE anbietet – keine Betreffs, Absender, Namen, Message-IDs, Regelwerte, von
Regeln genutzten Ordner, Killswitch-Begriffe, wichtigen Absender und Kontaktgruppen, den Kalender für Vorschläge
oder den Benachrichtigungsdienst.
Ist Frieda älter, als diese Version braucht, weist eine Reparatur unter Einstellungen → Reparaturen darauf hin, bis
Frieda aktualisiert ist.

## Entwicklung

Wie du Fehler meldest, Ideen einbringst und Pull Requests schickst: [CONTRIBUTING.md](https://github.com/nadeo360/friedafetch-mail/blob/main/CONTRIBUTING.md).

Die Architektur von Frieda und Frieda Postfach beschreibt das arc42-Dokument im Repository von Frieda: [docs/architecture.de.md](https://github.com/nadeo360/friedafetch/blob/main/docs/architecture.de.md).

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_dev.txt
git clone --depth 1 https://github.com/nadeo360/friedafetch /tmp/frieda
ln -s /tmp/frieda/custom_components/friedafetch custom_components/friedafetch
pytest && ruff check . && ruff format --check .
```

`tests_imap/` prüft Friedas IMAP-Client und den Blick auf gelesen/markiert gegen einen echten IMAP-Server: Dovecot
als Prozess deines Benutzers (`brew install dovecot` oder `apt install dovecot-imapd`; ohne ihn übersprungen, die CI
hat einen eigenen Job). Seine Zufallsläufe (`test_random.py`) lassen ein anderes Mailprogramm zufällig lesen,
markieren, verschieben und löschen, während Frieda hinschaut und handelt, und vergleichen jede Zeile der Aktivität mit
dem, was der Server wirklich hat; `RANDOM_WALKS=25 RANDOM_STEPS=120` macht sie zahlreicher und länger vor einem Release,
das den Blick berührt, und ein Fehler nennt den Seed, der ihn wiederholt. Die Typprüfung ist `basedpyright`
(requirements/types.txt); Befunde von vor ihrer Einführung stehen in `.basedpyright/baseline.json`.

### Releases

`scripts/release.py VERSION --notes NOTES.md` veröffentlicht aus einem sauberen `dev`: Es hält an, wenn `origin/main`
Commits hat, die `dev` fehlen, setzt die Version im Manifest, führt ruff und die Tests aus, schiebt `main` per
Fast-Forward nach und pusht, wartet, bis jeder CI-Lauf dieses Commits bestanden hat, legt das GitHub-Release mit den
Notizen an (Deutsch, `---`, Englisch) und prüft danach das Zip, das der Release-Workflow anhängt – Prüfsumme, Version
und jede Datei gegen den getaggten Quellstand. `--dry-run` prüft und testet nur; `--draft` gibt ein Gerüst für die
Notizen aus den Commits seit dem letzten Release aus. Ein CI-Lauf, den GitHub fünf Minuten nach dem Ende seines letzten
Jobs noch als laufend zeigt, zählt nach seinen Jobs (GitHub schließt einen Lauf manchmal nie ab). Bricht das Skript beim
Warten trotzdem ab, setzt `--resume` dieselbe Version später fort: Es prüft, dass es den Tag noch nicht gibt und `main`
der gepushte Commit ist, wartet erneut auf die CI, legt das Release an und prüft das Zip.

## Hinweis zum Einsatz von KI

Diese Integration wurde mit erheblicher Unterstützung eines KI-Programmierassistenten (Claude von Anthropic)
entwickelt, auf Grundlage der Anforderungen und Entscheidungen des Maintainers. Jede Änderung ist durch die
automatisierten Tests und Sicherheitsprüfungen abgedeckt, und Releases testet der Maintainer gegen ein echtes
iCloud-Konto, seit 1.1 auch gegen echte Gmail- und Telekom-Konten. Fehler und Ideen bitte als GitHub-Issue melden – sie werden von einem Menschen gelesen.

## Rechtliche Hinweise

Apple und iCloud sind Marken der Apple Inc.; Gmail ist eine Marke der Google LLC; Telekom ist eine Marke der
Deutschen Telekom AG; GMX und WEB.DE sind Marken der 1&1 Mail & Media GmbH; Home Assistant ist eine Marke der Open Home Foundation. **Dies ist ein
unabhängiges Community-Projekt und steht in keiner Verbindung zu Apple, Google, der Deutschen Telekom, 1&1, der Open Home
Foundation, Nabu Casa, Anthropic oder HACS.** Die Nutzung deines Mail-Kontos unterliegt den Bedingungen deines Anbieters. Die Software kommt ohne Gewähr und
verändert dein Postfach in deinem Auftrag. Details: [NOTICE.md](https://github.com/nadeo360/friedafetch-mail/blob/main/NOTICE.md).

## Lizenz

MIT – siehe [LICENSE](https://github.com/nadeo360/friedafetch-mail/blob/main/LICENSE).
