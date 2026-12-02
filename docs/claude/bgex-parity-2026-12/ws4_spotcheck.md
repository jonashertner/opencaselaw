# WS4 spot check — 30 random records against their source (2 Dec 2026)

Each record was drawn at random from the new shards (seed 20261202 for the
catalogues, LORY and UniDistance; seed 7 for e-rara) and re-fetched live with
`scripts/scholarship_ws4_spotcheck.py`: the catalogue by MMS id over SRU, the
repositories by OAI `GetRecord`. Title (normalised), year and ISBN were
compared and the record's link fetched.

**Result: 30/30 agree on title, year and ISBN; 30/30 links answer 200.**

Caveats:
- swisscovery's discovery page answers 200 for any docid, so for swisscovery
  the SRU re-query by MMS id is the check that counts, not the link.
- Agreement says the record is faithful to its source, not that the work is
  legal. Relevance is measured separately: every catalogue record sampled here
  (20/20) is a legal work, as is every LORY / UniDistance record (4/4); in the
  e-rara sample #25 (Oecolampadius on the Lord's Supper, 1590) is a theology
  print: "Melanchthonis iudicium" in an alternative title passed as legal.
  Bare *iudicium* is no longer a legal word, and the print is out of the
  final shard (5,577 records). A random 50 from the final shard were all
  legal (`ws4_sources.md`).
- Two link defects found in the first pass and fixed before this run: SONAR
  records pointed at a dead n2t.net ARK, Zenodo records had no link
  (`tests/test_oai_identifier_links.py`).

| # | Source | Year | Title | Title | Year | ISBN | URL |
|---|---|---|---|---|---|---|---|
| 1 | helveticat_law | 2000 | Ort der Lieferung von Gegenständen : gültig mit Einführung des Mehrwertsteuergesetzes MWST | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991005579139703976) |
| 2 | helveticat_law | 2011 | Zur rechtlichen Tragweite eines Einbezugs der Schweiz in den unionsrechtlichen Besitzstand | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991016286289703976) |
| 3 | helveticat_law | 2004 | Informatikrecht : Einführung in Softwareschutz, Projektverträge und Haftung | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991005591959703976) |
| 4 | helveticat_law | 1914 | [Diverses, Vereinigung zur Aufrechterhaltung des Völkerrechts] | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991019521879403976) |
| 5 | helveticat_law | 2013 | La protection des secrets d'affaires : actes de la Journée de droit de la propriété intell | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991014363959703976) |
| 6 | helveticat_law | 2000 | Housing rights in Latvia : COHRE mission report | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991002931949703976) |
| 7 | helveticat_law | 2009 | KMU und das SchKG, oder, "Recht haben heisst nicht Geld bekommen" | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991010147959703976) |
| 8 | helveticat_law | 2002 | Zweckstörungen im schweizerischen Vertragsrecht | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991009835219703976) |
| 9 | helveticat_law | 2010 | Recht und Praxis | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991015155949703976) |
| 10 | helveticat_law | 2002 | Zusammenspiel von Aktien- und Börsenrecht : eine Auslege- und Problemordnung | ok | ok | ok | [200](https://permalink.snl.ch/bib/sz991008030439703976) |
| 11 | swisscovery_law | 1698 | Francisci Mariae Pecchii, I.V.D., archidiaconi ecclesiae cathedralis Papiae ... Tractatus  | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991171583196805501&vid=41SLSP_NETWORK:VU1_UNION) |
| 12 | swisscovery_law | 1930 | <<Die>> Sonderstellung der Frau im französischen Lehnrecht | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991090706839705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 13 | swisscovery_law | 1940 | <<Die>> rechtliche Stellung der privaten Polizei in der Schweiz ("Securitas" A.G.) : mit b | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991042477889705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 14 | swisscovery_law | 1868 | Bericht über die Grundlagen einer einheitlichen Civilgesetzgebung für den Kanton Bern | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991160007329705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 15 | swisscovery_law | 1908 | Welche Anforderungen stellt die soziale Gesetzgebung an die Statistik? | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991074985019705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 16 | swisscovery_law | 1840 | Versuch einer urkundlich geschichtlichen Entwickelung der Gemeinde- und Burgerrechtsverhäl | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991106565889705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 17 | swisscovery_law | 1893 | <<Die>> Wirkungen der Ehe : = Les effets du mariage | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991001579319705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 18 | swisscovery_law | 1875 | Geschichte der Rechtsquellen und des Privatrechts | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991060800519705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 19 | swisscovery_law | 1791 | Erneuert- und verstaerkte Kaminfeger-Ordnung fuer die Stadt Bern : gegeben den 19. May 179 | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991015580619705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 20 | swisscovery_law | 1920 | Wesen und Wirkungen der Rechtshängigkeit nach zürcher. Zivilprozessrecht | ok | ok | ok | [200](https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma991090159589705501&vid=41SLSP_NETWORK:VU1_UNION) |
| 21 | lory_unilu_law | 2022 | Approaches to Digital Trade and Data Flow Regulation across Jurisdictions: Implications fo | ok | ok | ok | [200](https://doi.org/10.5281/zenodo.11093486) |
| 22 | lory_unilu_law | 2021 | Governing 'European values' Inside Data Flows: Interdisciplinary Perspectives | ok | ok | ok | [200](https://doi.org/10.5281/zenodo.11065917) |
| 23 | fernuni_law | 2015 | Le droit international de la démocratie et l’avenir des droits politiques : Le droit de pr | ok | ok | ok | [200](https://sonar.unidistance.ch/fernuni/documents/320765) |
| 24 | fernuni_law | 2022 | Guiding Principles on Business and Human Rights : Elgar Encyclopedia of Human Rights (Elga | ok | ok | ok | [200](https://sonar.unidistance.ch/fernuni/documents/320764) |
| 25 | erara_law | 1590 | Ioh. Oecolampadii dialogus, quo Patrum sententiam de Coena Domini bona fide explanat : ; H | ok | ok | ok | [200](https://www.e-rara.ch/doi/10.3931/e-rara-72606) |
| 26 | erara_law | 1667 | ... Dissertatio iuridica continens materias ex iure civili et canonico depromptas | ok | ok | ok | [200](https://www.e-rara.ch/doi/10.3931/e-rara-20339) |
| 27 | erara_law | 1698 | [Weinordnung] | ok | ok | ok | [200](https://www.e-rara.ch/doi/10.3931/e-rara-86117) |
| 28 | erara_law | 1766 | Unterricht von dem Eide, an diejenigen, welche ihren Rechtshandel durch denselben zum Ende | ok | ok | ok | [200](https://www.e-rara.ch/doi/10.3931/e-rara-143469) |
| 29 | erara_law | 1590 | De iure emphyteutico adsertiones | ok | ok | ok | [200](https://www.e-rara.ch/doi/10.3931/e-rara-7642) |
| 30 | erara_law | 1592 | ... Conclusiones de testamentis et ultimis voluntatibus : materia Reipublicae necessaria,  | ok | ok | ok | [200](https://www.e-rara.ch/doi/10.3931/e-rara-8534) |
