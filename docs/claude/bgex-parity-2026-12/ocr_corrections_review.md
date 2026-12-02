# Review sheet: 126 OCR corrections to the bge_historical shard

What the shard edit in `runbooks/bge_ocr_corrections_2026-12.md` would change, for review
before it runs. Source: `bge_ocr_corrections.jsonl` (per excerpt: our served text, the
proofread printed text, scan URL and PDF pages). Method and error rates: `README.md` §3.

* 126 rows of 14,966; in each, one passage of about 150 words is replaced by the text
  printed on the scan; nothing else in the row changes except a new `ocr_correction` stamp.
* 2,275 word corrections in all; 132,324 characters replaced by 131,214.
* Rehearsed on a byte-exact copy of the production shard (SHA-256 `852d92c0…`, 2 Dec 01:01):
  126 located, 14,840 other rows byte-identical, the text before and after each span
  unchanged, a second run changes nothing, and `--restore` from the undo file gives back
  the original file byte for byte.

## Four examples

**BGE 73 III 165** (a citation the OCR broke, so the citation graph missed it):
ours "aus (BGE 54 TII 41)", printed "aus (BGE 54 III 41)".

**BGE 40 III 22** (German, line joins and a misread):
ours "Wird der Anspruch. von demjenigen … in die Masse. . … Kurz vor de:rn 13. Mai 1913",
printed "Wird der Anspruch von demjenigen … in die Masse. … Kurz vor dem 13. Mai 1913".

**BGE 13 I 429** (French, accents and misreads):
ours "le droit federal ades matieres qu'H regit … la force derogatoire d~ droit föderal …
Gehrig contre Brnhin, Recueil XII, D47 s. S.",
printed "le droit fédéral à des matières qu'il régit … la force dérogatoire du droit fédéral …
Gehrig contre Bruhin, Recueil XII, 547 s. s.".

**BGE 11 I 476** (Fraktur read as Antiqua, the worst excerpt):
ours "lid)feit beß @isent~umB. :l)erfelbe \)erbiete \.lofiftänbig bie »on ben .\Bier\Vid~en",
printed "lichkeit des Eigenthums. Derselbe verbiete vollständig die von den Bierwirthen".

## All 126

| Excerpt | Ruling | Lang | Words | Words corrected | Scan | First corrections |
|---|---|---|---:|---:|---|---|
| v01_1 | BGE 1 I 179 | de | 143 | 5 | [c1001179.pdf](https://www.fallrecht.ch/c1001179.pdf) | Sachverhalt → ∅; 1 → ∅; 2 → ∅ |
| v01_2 | BGE 1 I 159 | fr | 151 | 35 | [c1001159.pdf](https://www.fallrecht.ch/c1001159.pdf) | plusienrs → plusieurs; n'babitent → n'habitent; neuchätelois → neuchâtelois |
| v02_2 | BGE 2 I 332 | de | 147 | 1 | [c1002332.pdf](https://www.fallrecht.ch/c1002332.pdf) | bes → des |
| v03_1 | BGE 3 I 634 | fr | 154 | 44 | [c1003634.pdf](https://www.fallrecht.ch/c1003634.pdf) | meme → même; matiere → matière; reclamation → réclamation |
| v03_2 | BGE 3 I 467 | de | 146 | 5 | [c1003467.pdf](https://www.fallrecht.ch/c1003467.pdf) | ∅ → erforderlich; ∅ → sei; erforund → und |
| v04_2 | BGE 4 I 122 | de | 148 | 118 | [c1004122.pdf](https://www.fallrecht.ch/c1004122.pdf) | cherischen → ∅; Gesetzes → ∅; von → ∅ |
| v05_1 | BGE 5 I 22 | de | 154 | 2 | [c1005022.pdf](https://www.fallrecht.ch/c1005022.pdf) | ∅ → erforderlich; erforderlich,sondern → sondern |
| v06_1 | BGE 6 I 339 | de | 145 | 6 | [c1006339.pdf](https://www.fallrecht.ch/c1006339.pdf) | ist → ∅; dieses → ∅; Prinzip → ∅ |
| v07_2 | BGE 7 I 502 | de | 153 | 4 | [c1007502.pdf](https://www.fallrecht.ch/c1007502.pdf) | 7 → ∅; zuweißt → zuweist; 8 → ∅ |
| v09_1 | BGE 9 I 175 | de | 142 | 1 | [c1009175.pdf](https://www.fallrecht.ch/c1009175.pdf) | ∅ → Zu |
| v11_1 | BGE 11 I 476 | fr | 146 | 134 | [c1011476.pdf](https://www.fallrecht.ch/c1011476.pdf) | lid)feit → lichkeit; beß → des; isent~umB → Eigenthums |
| v13_1 | BGE 13 I 338 | de | 147 | 3 | [c1013338.pdf](https://www.fallrecht.ch/c1013338.pdf) | eitirte → citirte; ∅ → 342; 342 → ∅ |
| v13_2 | BGE 13 I 429 | de | 159 | 49 | [c1013429.pdf](https://www.fallrecht.ch/c1013429.pdf) | decisions → décisions; ∅ → fédéral; federal → à |
| v15_2 | BGE 15 I 452 | fr | 156 | 28 | [c1015452.pdf](https://www.fallrecht.ch/c1015452.pdf) | resulte → résulte; moitie → moitié; ∅ → y |
| v16_2 | BGE 16 I 567 | fr | 153 | 36 | [c1016567.pdf](https://www.fallrecht.ch/c1016567.pdf) | I'un → l'un; qne → que; I'autre → l'autre |
| v17_1 | BGE 17 I 737 | de | 148 | 1 | [c1017737.pdf](https://www.fallrecht.ch/c1017737.pdf) | Mär → März |
| v17_2 | BGE 17 I 160 | de | 147 | 1 | [c1017160.pdf](https://www.fallrecht.ch/c1017160.pdf) | anf → auf |
| v18_2 | BGE 18 I 783 | fr | 152 | 21 | [c1018783.pdf](https://www.fallrecht.ch/c1018783.pdf) | donne → donné; liberation → libération; entraine → entraîne |
| v19_1 | BGE 19 I 905 | de | 156 | 2 | [c1019905.pdf](https://www.fallrecht.ch/c1019905.pdf) | jahresentschädigung → Jahresentschädigung; Vertragsbestimwung → Vertragsbestimmung |
| v19_2 | BGE 19 I 114 | de | 148 | 2 | [c1019114.pdf](https://www.fallrecht.ch/c1019114.pdf) | Anderungen → Änderungen; Anderung → Änderung |
| v20_1 | BGE 20 I 402 | fr | 156 | 33 | [c1020402.pdf](https://www.fallrecht.ch/c1020402.pdf) | deces → décès; a → à; Bahler → Bähler |
| v20_2 | BGE 20 I 299 | de | 154 | 1 | [c1020299.pdf](https://www.fallrecht.ch/c1020299.pdf) | Außerung → Äußerung |
| v21_1 | BGE 21 I 22 | de | 147 | 3 | [c1021022.pdf](https://www.fallrecht.ch/c1021022.pdf) | ir → für; konkrahierenden → kontrahierenden; eivilrechtlicher → civilrechtlicher |
| v21_2 | BGE 21 I 227 | de | 154 | 1 | [c1021227.pdf](https://www.fallrecht.ch/c1021227.pdf) | semaligen → ehemaligen |
| v23_1 | BGE 23 I 769 | de | 150 | 1 | [c1023769.pdf](https://www.fallrecht.ch/c1023769.pdf) | ∅ → sich |
| v23_2 | BGE 23 I 619 | fr | 151 | 41 | [c1023619.pdf](https://www.fallrecht.ch/c1023619.pdf) | appreciation → appréciation; exageree → exagérée; degre → degré |
| v24_1 | BGE 24 I 7 | de | 154 | 2 | [c1024007.pdf](https://www.fallrecht.ch/c1024007.pdf) | ∅ → zu; ∅ → zu |
| v25_1 | BGE 25 I 252 | de | 146 | 1 | [c1025252.pdf](https://www.fallrecht.ch/c1025252.pdf) | ftel → fiel |
| v25_2 | BGE 25 I 527 | it | 153 | 49 | [c1025527.pdf](https://www.fallrecht.ch/c1025527.pdf) | 30 → 3; E → È; eontro → contro |
| v26_1 | BGE 26 II 108 | de | 149 | 1 | [c2026108.pdf](https://www.fallrecht.ch/c2026108.pdf) | O.=R → O.-R |
| v27_2 | BGE 27 I 238 | de | 151 | 1 | [c1027238.pdf](https://www.fallrecht.ch/c1027238.pdf) | Ber → Bern |
| v28_1 | BGE 28 I 372 | de | 144 | 1 | [c1028372.pdf](https://www.fallrecht.ch/c1028372.pdf) | fei → sei |
| v29_1 | BGE 29 II 169 | fr | 151 | 35 | [c2029169.pdf](https://www.fallrecht.ch/c2029169.pdf) | ∅ → rale; appreciation → appréciation; Ia → la |
| v29_2 | BGE 29 I 163 | de | 139 | 37 | [c1029163.pdf](https://www.fallrecht.ch/c1029163.pdf) | etranger → étranger; a → à; Ia → la |
| v30_1 | BGE 30 II 381 | de | 147 | 5 | [c2030381.pdf](https://www.fallrecht.ch/c2030381.pdf) | ∅ → 1; ∅ → Ist; 1 → ∅ |
| v30_2 | BGE 30 I 71 | de | 148 | 1 | [c1030071.pdf](https://www.fallrecht.ch/c1030071.pdf) | Saften → Safien |
| v31_1 | BGE 31 I 418 | fr | 148 | 21 | [c1031418.pdf](https://www.fallrecht.ch/c1031418.pdf) | moment-la → moment-là; constatee → constatée; facta → facto |
| v31_2 | BGE 31 I 275 | fr | 155 | 39 | [c1031275.pdf](https://www.fallrecht.ch/c1031275.pdf) | ∅ → ditions; moralite → moralité; dignite → dignité |
| v32_1 | BGE 32 II 71 | fr | 149 | 41 | [c2032071.pdf](https://www.fallrecht.ch/c2032071.pdf) | ∅ → goriquement; avise → avisé; proprietaire → propriétaire |
| v32_2 | BGE 32 I 58 | de | 152 | 4 | [c1032058.pdf](https://www.fallrecht.ch/c1032058.pdf) | 1 → 1/10; ¾0 → 9/10; 38 → 3/5 |
| v33_2 | BGE 33 I 461 | de | 153 | 1 | [c1033461.pdf](https://www.fallrecht.ch/c1033461.pdf) | 182 → 152 |
| v35_1 | BGE 35 I 827 | de | 152 | 4 | [c1035827.pdf](https://www.fallrecht.ch/c1035827.pdf) | Vart → l'art; pourzsuite → poursuite; 0u → ou |
| v36_1 | BGE 36 I 391 | fr | 152 | 9 | [c1036391.pdf](https://www.fallrecht.ch/c1036391.pdf) | gur → sur; yaudoise → vaudoise; défenderess0 → défenderesse |
| v36_2 | BGE 36 II 283 | fr | 155 | 36 | [c2036283.pdf](https://www.fallrecht.ch/c2036283.pdf) | a → ∅; l → à; Asile → l'Asile |
| v37_1 | BGE 37 II 221 | fr | 145 | 44 | [c2037221.pdf](https://www.fallrecht.ch/c2037221.pdf) | a → à; Ia → la; Ia → la |
| v37_2 | BGE 37 I 231 | de | 156 | 11 | [c1037231.pdf](https://www.fallrecht.ch/c1037231.pdf) | is → ist; feiner → keiner; niht → nicht |
| v38_1 | BGE 38 II 21 | de | 156 | 1 | [c2038021.pdf](https://www.fallrecht.ch/c2038021.pdf) | e → c |
| v39_1 | BGE 39 II 729 | it | 146 | 52 | [c2039729.pdf](https://www.fallrecht.ch/c2039729.pdf) | be → des; tanton~geridjtß → Kantonsgerichts; I>on → von |
| v40_1 | BGE 40 III 22 | de | 147 | 1 | [c3040022.pdf](https://www.fallrecht.ch/c3040022.pdf) | de:rn → dem |
| v40_2 | BGE 40 II 400 | de | 136 | 8 | [c2040400.pdf](https://www.fallrecht.ch/c2040400.pdf) | S → ∅; ch~l → ∅; d → ∅ |
| v41_1 | BGE 41 II 37 | de | 155 | 4 | [c2041037.pdf](https://www.fallrecht.ch/c2041037.pdf) | uf → auf; amellpapiere → Namenpapiere; BOTSCHAFT → Botschaft |
| v41_2 | BGE 41 I 316 | de | 138 | 13 | [c1041316.pdf](https://www.fallrecht.ch/c1041316.pdf) | ∅ → Abs; Abs.2 → 2; I → ∅ |
| v42_1 | BGE 42 III 496 | de | 147 | 2 | [c3042496.pdf](https://www.fallrecht.ch/c3042496.pdf) | Erwagullg → Erwägung; weitem → weitern |
| v42_2 | BGE 42 III 399 | de | 145 | 14 | [c3042399.pdf](https://www.fallrecht.ch/c3042399.pdf) | kudes → kurses; unpiöglich → unmöglich; deI → der |
| v43_1 | BGE 43 I 23 | de | 153 | 32 | [c1043023.pdf](https://www.fallrecht.ch/c1043023.pdf) | employee → employée; 2 → ∅; lA → ∅ |
| v43_2 | BGE 43 I 303 | de | 149 | 19 | [c1043303.pdf](https://www.fallrecht.ch/c1043303.pdf) | Scha1fhausen → Schaffhausen; ihlen → ihren; BlunO → Bruno |
| v44_1 | BGE 44 III 179 | de | 143 | 5 | [c3044179.pdf](https://www.fallrecht.ch/c3044179.pdf) | Betreibung~amt → Betreibungsamt; Konkunkamm → Konkurskammer; Ne → N |
| v44_2 | BGE 44 II 107 | de | 154 | 4 | [c2044107.pdf](https://www.fallrecht.ch/c2044107.pdf) | Indern → Indem; Willensvolls → ∅; treckers → Willensvollstreckers |
| v45_1 | BGE 45 I 148 | de | 151 | 13 | [c1045148.pdf](https://www.fallrecht.ch/c1045148.pdf) | ∅ → sönlich; ∅ → 45; 4fi → I |
| v45_2 | BGE 45 II 63 | de | 157 | 2 | [c2045063.pdf](https://www.fallrecht.ch/c2045063.pdf) | biosse → blosse; nacll → nach |
| v46_1 | BGE 46 I 68 | de | 147 | 15 | [c1046068.pdf](https://www.fallrecht.ch/c1046068.pdf) | werde → werden; biossen → blossen; I → ∅ |
| v46_2 | BGE 46 I 369 | de | 153 | 46 | [c1046369.pdf](https://www.fallrecht.ch/c1046369.pdf) | sequestre → séquestre; opere → opéré; Fran~ais → Français |
| v47_1 | BGE 47 I 394 | de | 145 | 4 | [c1047394.pdf](https://www.fallrecht.ch/c1047394.pdf) | ∅ → lich; In → in; mcht → nicht |
| v47_2 | BGE 47 III 85 | fr | 153 | 42 | [c3047085.pdf](https://www.fallrecht.ch/c3047085.pdf) | prejudice → préjudice; debiteur → débiteur; Ia → la |
| v48_1 | BGE 48 III 27 | de | 145 | 9 | [c3048027.pdf](https://www.fallrecht.ch/c3048027.pdf) | Vechsel → Wechsel; Vorlnstanz → Vorinstanz; wePden → werden |
| v48_2 | BGE 48 III 208 | de | 154 | 4 | [c3048208.pdf](https://www.fallrecht.ch/c3048208.pdf) | ∅ → wendung; di → die; Separatkonokatio~plan → Separatkollokationsplan |
| v49_1 | BGE 49 I 451 | fr | 157 | 38 | [c1049451.pdf](https://www.fallrecht.ch/c1049451.pdf) | Ia → la; a → à; mobilieres → mobilières |
| v49_2 | BGE 49 I 461 | de | 154 | 5 | [c1049461.pdf](https://www.fallrecht.ch/c1049461.pdf) | andeI11 → andern; RekursgfÜnde → Rekursgründe; eidgenössisch~r → eidgenössischer |
| v50_1 | BGE 50 III 129 | de | 157 | 10 | [c3050129.pdf](https://www.fallrecht.ch/c3050129.pdf) | finitiv → definitiv; fur → für; wel~hen → welchen |
| v50_2 | BGE 50 III 134 | de | 153 | 6 | [c3050134.pdf](https://www.fallrecht.ch/c3050134.pdf) | Bewei~last → Beweislast; nachtTägliche → nachträgliche; Sebuldbetrelbungsund → Schuldbetreibungsund |
| v51_1 | BGE 51 II 103 | de | 152 | 3 | [c2051103.pdf](https://www.fallrecht.ch/c2051103.pdf) | n → in; FamilienreeI:tt → Familienrecht; Ne → N |
| v51_2 | BGE 51 II 237 | de | 148 | 3 | [c2051237.pdf](https://www.fallrecht.ch/c2051237.pdf) | 1903 → 1905; 94.'-l → 943; statutengernässen → statutengemässen |
| v52_1 | BGE 52 I 222 | de | 158 | 2 | [c1052222.pdf](https://www.fallrecht.ch/c1052222.pdf) | ∅ → in; indem → dem |
| v52_2 | BGE 52 I 87 | de | 151 | 2 | [c1052087.pdf](https://www.fallrecht.ch/c1052087.pdf) | ∅ → ordentlichen; N0 → No |
| v53_1 | BGE 53 I 55 | fr | 153 | 48 | [c1053055.pdf](https://www.fallrecht.ch/c1053055.pdf) | Neuchatel → Neuchâtel; modifie → modifié; Ia → la |
| v53_2 | BGE 53 I 472 | de | 138 | 14 | [c1053472.pdf](https://www.fallrecht.ch/c1053472.pdf) | ∅ → 3; G → ∅; e → ∅ |
| v54_1 | BGE 54 I 293 | de | 156 | 9 | [c1054293.pdf](https://www.fallrecht.ch/c1054293.pdf) | vgI → vgl; heiden → beiden; ∅ → Herbei |
| v54_2 | BGE 54 II 213 | de | 159 | 17 | [c2054213.pdf](https://www.fallrecht.ch/c2054213.pdf) | ∅ → eigentümers; 0 → N; BerufungskIägerin → Berufungsklägerin |
| v55_1 | BGE 55 II 80 | fr | 144 | 32 | [c2055080.pdf](https://www.fallrecht.ch/c2055080.pdf) | a → à; l'interieur → l'intérieur; propriete → propriété |
| v55_2 | BGE 55 III 165 | de | 152 | 5 | [c3055165.pdf](https://www.fallrecht.ch/c3055165.pdf) | ∅ → andern; andernBetreibungskreis → Betreibungskreis; ltltl → ∅ |
| v56_1 | BGE 56 I 256 | de | 161 | 45 | [c1056256.pdf](https://www.fallrecht.ch/c1056256.pdf) | ∅ → Taxe; ∅ → d'exemption; ∅ → du |
| v57_1 | BGE 57 I 79 | it | 140 | 22 | [c1057079.pdf](https://www.fallrecht.ch/c1057079.pdf) | Ge → ∅; wer → ∅; bebetriebes → Gewerbebetriebes |
| v57_2 | BGE 57 I 409 | de | 147 | 46 | [c1057409.pdf](https://www.fallrecht.ch/c1057409.pdf) | PRocEDURE → PROCÉDURE; ∅ → 409; PENAL → PÉNAL |
| v58_1 | BGE 58 II 313 | de | 153 | 5 | [c2058313.pdf](https://www.fallrecht.ch/c2058313.pdf) | huf → auf; Grtmd → Grund; werjen → werden |
| v58_2 | BGE 58 II 444 | fr | 149 | 28 | [c2058444.pdf](https://www.fallrecht.ch/c2058444.pdf) | ∅ → truction; kilometres → kilomètres; executif → exécutif |
| v59_1 | BGE 59 I 197 | de | 155 | 3 | [c1059197.pdf](https://www.fallrecht.ch/c1059197.pdf) | Gesetzgeblmg → Gesetzgebung; auszuschlies8,en → auszuschliessen; kantonalbernisehen → kantonalbernischen |
| v59_2 | BGE 59 I 8 | fr | 158 | 32 | [c1059008.pdf](https://www.fallrecht.ch/c1059008.pdf) | situes → situés; evalues → évalués; a → à |
| v60_1 | BGE 60 II 205 | de | 141 | 25 | [c2060205.pdf](https://www.fallrecht.ch/c2060205.pdf) | 9 → 29; Kai → Mai; Bogenmoser → Rogenmoser |
| v60_2 | BGE 60 I 179 | de | 139 | 4 | [c1060179.pdf](https://www.fallrecht.ch/c1060179.pdf) | Tom → vom; Gek'ilrzter → Gekürzter; Tatbe8tand → Tatbestand |
| v61_1 | BGE 61 II 274 | fr | 157 | 37 | [c2061274.pdf](https://www.fallrecht.ch/c2061274.pdf) | contracMes → contractées; wte → tête; resultat → résultat |
| v61_2 | BGE 61 I 310 | de | 154 | 4 | [c1061310.pdf](https://www.fallrecht.ch/c1061310.pdf) | zU → zu; Komession → Konzession; ∅ → Zuschlagsge |
| v62_1 | BGE 62 I 189 | de | 154 | 29 | [c1062189.pdf](https://www.fallrecht.ch/c1062189.pdf) | ∅ → tion; precitoo → précitée; repression → répression |
| v62_2 | BGE 62 II 307 | de | 148 | 21 | [c2062307.pdf](https://www.fallrecht.ch/c2062307.pdf) | k → ∅; a → ∅; n → ∅ |
| v63_1 | BGE 63 II 40 | fr | 150 | 40 | [c2063040.pdf](https://www.fallrecht.ch/c2063040.pdf) | La → Le; federal → fédéral; suissa → suisse |
| v63_2 | BGE 63 II 79 | de | 155 | 4 | [c2063079.pdf](https://www.fallrecht.ch/c2063079.pdf) | OSER-SenÖNENBERGER → OSER-SCHÖNENBERGER; ∅ → 3; 3'zu → zu |
| v64_1 | BGE 64 III 143 | de | 153 | 3 | [c3064143.pdf](https://www.fallrecht.ch/c3064143.pdf) | Konlrnrsrecht → Konkursrecht; No → N; Verfügungsgewalt → Ver |
| v64_2 | BGE 64 I 16 | fr | 149 | 12 | [c1064016.pdf](https://www.fallrecht.ch/c1064016.pdf) | ∅ → werbe; behörd1iche → behördliche; l → ∅ |
| v65_1 | BGE 65 II 202 | de | 143 | 14 | [c2065202.pdf](https://www.fallrecht.ch/c2065202.pdf) | V → ∅; ioZazione → Violazione; deZ → del |
| v65_2 | BGE 65 I 65 | de | 155 | 27 | [c1065065.pdf](https://www.fallrecht.ch/c1065065.pdf) | pretend → prétend; delegation → délégation; a → à |
| v66_1 | BGE 66 I 193 | de | 148 | 27 | [c1066193.pdf](https://www.fallrecht.ch/c1066193.pdf) | federale → fédérale; j → ∅; uin → juin |
| v66_2 | BGE 66 II 12 | de | 157 | 4 | [c2066012.pdf](https://www.fallrecht.ch/c2066012.pdf) | Verheiratung → Verbeiratung; ∅ → 14; F.nnilienrecht → Familienrecht |
| v67_1 | BGE 67 III 144 | fr | 152 | 28 | [c3067144.pdf](https://www.fallrecht.ch/c3067144.pdf) | 111 → la; revendiquee → revendiquée; 111 → la |
| v67_2 | BGE 67 III 49 | it | 155 | 33 | [c3067049.pdf](https://www.fallrecht.ch/c3067049.pdf) | allegations → allégations; du_ → du; creance → créance |
| v68_1 | BGE 68 II 155 | de | 151 | 12 | [c2068155.pdf](https://www.fallrecht.ch/c2068155.pdf) | Heftehen → Heftchen; SaCl'e → Sacré; Creur → Cœur |
| v68_2 | BGE 68 III 168 | de | 158 | 12 | [c3068168.pdf](https://www.fallrecht.ch/c3068168.pdf) | ∅ → gung; 8chuldbetr → Schuldbetr; Konkurakwmmer → Konkurskammer |
| v69_1 | BGE 69 II 53 | de | 153 | 13 | [c2069053.pdf](https://www.fallrecht.ch/c2069053.pdf) | Rechenbuohkommission → Rechenbuchkommission; Mögliohkeit → Möglichkeit; berüoksichtigen → berücksichtigen |
| v69_2 | BGE 69 II 373 | de | 152 | 12 | [c2069373.pdf](https://www.fallrecht.ch/c2069373.pdf) | ∅ → meint; sohuldenfrei → schuldenfrei; Darlehenssohuld → Darlehensschuld |
| v70_1 | BGE 70 IV 33 | de | 156 | 4 | [c4070033.pdf](https://www.fallrecht.ch/c4070033.pdf) | ∅ → 2; Erfindungspa.tente → Erfindungspatente; No → N |
| v70_2 | BGE 70 I 250 | de | 149 | 21 | [c1070250.pdf](https://www.fallrecht.ch/c1070250.pdf) | eontrari → contrari; poIizia → polizia; eni → cui |
| v71_1 | BGE 71 I 485 | fr | 148 | 6 | [c1071485.pdf](https://www.fallrecht.ch/c1071485.pdf) | lIEss → HESS; 1 → l; 1887 → ∅ |
| v71_2 | BGE 71 II 61 | de | 153 | 5 | [c2071061.pdf](https://www.fallrecht.ch/c2071061.pdf) | u,nterliegt → unterliegt; ∅ → 41; 41ff → ff |
| v72_1 | BGE 72 I 138 | it | 153 | 46 | [c1072138.pdf](https://www.fallrecht.ch/c1072138.pdf) | ehe → che; efr → cfr; CO → CC |
| v72_2 | BGE 72 II 311 | de | 155 | 9 | [c2072311.pdf](https://www.fallrecht.ch/c2072311.pdf) | Kranken → ∅; und → Krankenund; N → No |
| v73_1 | BGE 73 III 165 | de | 152 | 1 | [c3073165.pdf](https://www.fallrecht.ch/c3073165.pdf) | TII → III |
| v73_2 | BGE 73 I 47 | de | 154 | 40 | [c1073047.pdf](https://www.fallrecht.ch/c1073047.pdf) | reMM → réalité; l'alloeation → l'allocation; liee → liée |
| v74_1 | BGE 74 I 451 | de | 149 | 53 | [c1074451.pdf](https://www.fallrecht.ch/c1074451.pdf) | i'exploitation → l'exploitation; societes → sociétés; Las → Les |
| v74_2 | BGE 74 I 241 | fr | 158 | 32 | [c1074241.pdf](https://www.fallrecht.ch/c1074241.pdf) | d'hygiene → d'hygiène; etre → être; discrete → discrète |
| v75_1 | BGE 75 I 186 | de | 149 | 7 | [c1075186.pdf](https://www.fallrecht.ch/c1075186.pdf) | spätem → spätern; über → ∅; lassen → überlassen |
| v75_2 | BGE 75 IV 181 | de | 145 | 6 | [c4075181.pdf](https://www.fallrecht.ch/c4075181.pdf) | ∅ → auf; aufund → und; Steckhorn → Steckborn |
| v76_1 | BGE 76 II 77 | de | 155 | 21 | [c2076077.pdf](https://www.fallrecht.ch/c2076077.pdf) | exercee → exercée; meme → même; federal → fédéral |
| v76_2 | BGE 76 I 293 | de | 152 | 3 | [c1076293.pdf](https://www.fallrecht.ch/c1076293.pdf) | ∅ → 2; jl → ∅; N0 → No |
| v77_1 | BGE 77 I 183 | fr | 147 | 2 | [c1077183.pdf](https://www.fallrecht.ch/c1077183.pdf) | Todesrallen → Todesfällen; Rechtsunileichheit → Rechtsungleichheit |
| v77_2 | BGE 77 II 216 | de | 156 | 2 | [c2077216.pdf](https://www.fallrecht.ch/c2077216.pdf) | Erbreoht → Erbrecht; N → No |
| v78_2 | BGE 78 I 39 | fr | 139 | 41 | [c1078039.pdf](https://www.fallrecht.ch/c1078039.pdf) | ∅ → um; um.den → den; welterf:::1 → weiterzuführen |
| v79_1 | BGE 79 II 277 | de | 153 | 4 | [c2079277.pdf](https://www.fallrecht.ch/c2079277.pdf) | ∅ → visorische; Da8 → Das; Bunde8gericht → Bundesgericht |
| v79_2 | BGE 79 III 155 | de | 149 | 25 | [c3079155.pdf](https://www.fallrecht.ch/c3079155.pdf) | etre → être; evalues → évalués; a → à |
