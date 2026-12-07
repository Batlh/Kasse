# Kasse – synthetischer Abnahmetest

Stand: 05.12.2026, Basis `fb9f8c5873570281423c6c2fed03cc81d084ec42`, Version 1.5.0. Keine Änderung am Produktivcode, kein Push/Commit, keine Release-Erstellung. Die Testdaten sind vollständig künstlich; nur in separater Testinstanz verwenden. **Eine importierte Sicherung ersetzt den aktuellen Stand. Niemals in einer echten Veranstaltung probieren.**

## Automatisierte Prüfung

- `node tests/core.test.js`: bestehende Tests, bestanden.
- `node tests/event_acceptance.test.js`: neuer deterministischer Kern-Regressionslauf inklusive zweier JSON-Transfers, Cent-Bilanz, Bestand, CSV, Korrektur/Storno, bestanden.
- `python3 tools/bundle.py`: unverändertes HTML-Paket gebaut (191 KB).
- `python3 tests/event_acceptance.py --chromium /pfad/zu/chromium --output /neuer/testordner`: vollständige GUI-Abnahme der gebündelten gemeinsamen Oberfläche. Python Playwright und Chromium erforderlich. Offline, frische separate Browser-Kontexte (393×740 Touch, dunkel; 1280×800 Desktop, hell). Reale UI-Klicks, reale Dateiauswahl und Downloads, lokale Speicherung und Reload, keine Buchungen per JavaScript-Injection. JavaScript liest ausschließlich Testzustände für Vergleich. Im finalen Lauf alle Schritte bestanden, keine Page Errors. Datenaustausch in beide Richtungen, Abbruch und ungültige JSON-Datei bei bereits gefüllter Kasse erhalten den ursprünglichen Stand.

Testbrowser: portables Chromium 158.0.0 aus dem npm-Paket @sparticuz/chromium (temporäre Cloud-QA-Installation). Der vorinstallierte Chromium-Wrapper hatte keine ausführbare Browserdatei und der offizielle Playwright-Download gab 403 zurück. Browserpaket gehört nicht zur Kasse und ist nicht Teil des Patches.

**Grenze:** Die zwei Profile sind eine mobile und Desktop-Browser-Simulation der gemeinsamen UI, nicht native Android- oder Windows-Geräte. Android-WebView, systemeigene Dateiauswahl, App-Speicher, Windows-Go-Server und Shutdown/Persistenz müssen nativ geprüft werden. Die Tests greifen nicht auf reale Benutzerdaten zu. Native Builds auf Work/Testgeräten separat unter einer isolierten Testdatendatei; nicht automatisch auf main pushen, denn dort erfolgt die Release-Aktualisierung.

## Manueller Geräte-Parcours

1. Neues, ausschließlich für QA genutztes Ereignis anlegen: **SYNTHETISCH – Cortana Kasse QA**. Startgeld: 2×20 €, 3×10 €, 4×5 €, 10×2 €, 10×1 €, 10×50 ct = **125 €**.
2. Artikel anlegen: Marke 2 € Verkauf und 2 € Rückgabe, Anfangsbestand 100, 5er/10er-Packs; Abendkasse 15 €, ohne Rückgabe und Bestandslimit.
3. 20 Marken (2×10er) und 2 Tickets für 70 € verkaufen. 100 € annehmen, Rückgeld 20 € + 10 €; Kasse **195 €**. Zwölf eingelöste Marken buchen, acht bleiben im Umlauf.
4. Vier Marken für 8 € zurücknehmen (vier 2-€-Münzen); Kasse **187 €**, vier Marken im Umlauf. In Bericht → Sicherung speichern. Datei auf eine leere, getrennte Testinstanz der anderen Plattform übertragen. Zunächst Import abbrechen, danach bestätigen. Gleicher Name, 3 Buchungen, Artikelbestand 84, vier offene Marken, 187 €; App neu starten und erneut prüfen. In keinem Fall produktive Daten ersetzen.
5. Drei Marken als Trinkgeld behalten, ohne Bargeld zurückzugeben: 6 € Trinkgeld, eine Marke offen, Kasse 187 €.
6. Getränkeausgabe 13,40 € eintragen, tatsächlich mit 10 € + 2×2 € bezahlen, Differenz bestätigen. Kasse 173 €, −0,60 € Differenz.
7. 50 € einlegen (50-€-Schein), 20 € entnehmen (20-€-Schein), danach einen 10-€-Schein annehmen und zwei 5-€-Scheine herausgeben. Kassenstand 203 €; Wechsel selbst neutral.
8. Ticket für 15 € verkaufen, 10 € + 5 € + 1 € annehmen, Rest als Trinkgeld buchen. Kasse 219 €.
9. Im Bericht die nicht bar bezahlte Location 40 € hinzufügen; Kasse unverändert. Kasse zählen, eine 2-€-Münze fehlt (3 statt 4). Abweichung −2 € bestätigen.
10. Bericht und CSV prüfen:
   - Verkäufe 85 €, Rückgaben 8 €, als Trinkgeld zurückgegebene Marken 6 €, Einnahmen 71 €, Kosten 53,40 €, Kassendifferenzen −2,60 €, Ergebnis **+15 €**.
   - Noch 1 Marke im Umlauf (2 €), Ergebnis bei deren Rückgabe +13 €. Trinkgeld insgesamt 7 € (1 € bar + 6 € Marken).
   - Kasse **217 €**; Marke Bestand 84; drei Tickets verkauft.
   - Stückelung: 1×100, 1×50, 3×10, 3×5, 3×2, 11×1, 10×50 ct; alles andere 0.
11. Sicherung (JSON) und Abrechnung (CSV) exportieren. In erster Testinstanz Versuch, belegten Stand zu ersetzen, abbrechen; danach kaputte synthetische Datei laden und Fehlermeldung bestätigen, ursprünglicher Stand unverändert. Gültige letzte Sicherung laden, bestätigen, Neustart. Alle Buchungen und Summen jetzt identisch. Natives Dateihandling und Persistenz sind hierbei die offenen Prüfziele.
12. Optional separater Korrektur-/Stornotest nach finalem Export: zwei Marken verkaufen, 4×1 € annehmen (221 €). Verlauf öffnen, diese Buchung korrigieren auf eine Marke; zwei 1-€-Münzen zurückgeben (219 €). Alte Fassung 4 € muss im Verlauf sichtbar sein. Stornieren: physisch 2 € herausgeben; App wieder 217 € / Ergebnis 15 € / Bestand 84. Audit-Historie bleibt sichtbar, nicht die Kassenwerte löschen.

### Nicht blockierend

Im Bericht lautet der Text mit einer einzigen offenen Marke „1 Marken sind noch im Umlauf“. Der Wert ist korrekt; Singular/Plural kann separat redaktionell korrigiert werden. Das lange, absichtlich synthetische Ereignislabel wird auf schmaler Ansicht gekürzt; Zahlen sind sichtbar. Keine produktive Änderung vorgenommen.
