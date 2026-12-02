# WS1 spot check: Amtliches Bulletin 1891–1999 against the printed scans

44 random scanned pages (seed 20261202, 4 per decade 1890s–1990s) of the parsed layer
(`scripts/ab_historical_spotcheck.py`). For each page the stored printed page (the
number a cite is built from) was checked against the running head printed on the scan,
and the stored text (the Bundesarchiv's OCR layer) against an independent Tesseract
pass over the same scan.

- **Printed page: 44 / 44 correct.** 16 confirmed by the independent OCR of the running head,
  the other 28 read off the scan image by eye (column "by eye"); none wrong. The independent
  head reader failed on post-1950 heads (number inside a line with date and title) and
  misread three old-style figures ("770" as 1, "629" as 69, "397" as 897); the scans
  themselves show the stored number in every case.
- **Text:** the stored text is the page's own text in all 44 (first lines compared by eye on
  the low-agreement pages). Word agreement with the independent OCR: median 0.99,
  minimum 0.62 (1899, two columns read in a different order by the
  second pass, not different words). The text is uncorrected OCR and is served flagged as
  such (`ocr: true`, `ocr_source`), with the PDF link.

| # | unit | year | council | printed page (stored) | head, independent OCR | by eye | text agreement |
|---|---|---|---|---|---|---|---|
| 1 | 20026596 p18 | 1894 | N | 482 | [482] |  | 0.99 |
| 2 | 20027530 p46 | 1906 | S | 770 | [1] | 770 | 0.98 |
| 3 | 20027913 p26 | 1910 | N | 200 | [200] |  | 0.97 |
| 4 | 20030334 p8 | 1927 | S | 253 | [253] |  | 0.99 |
| 5 | 20031214 p8 | 1932 | S | 236 | [236] |  | 0.99 |
| 6 | 20034128 p2 | 1947 | N | 480 | [480] |  | 0.99 |
| 7 | 20035287 p1 | 1952 | N | 439 | — | 439 | 0.98 |
| 8 | 20038076 p27 | 1964 | N | 731 | — | 731 | 1.00 |
| 9 | 20000060 p9 | 1971 | N | 198 | — | 198 | 0.99 |
| 10 | 20013437 p6 | 1985 | N | 926 | — | 926 | 1.00 |
| 11 | 20039766 p8 | 1995 | S | 1144 | — | 1144 | 0.99 |
| 12 | 20026865 p11 | 1898 | N | 199 | — | 199 | 0.98 |
| 13 | 20027049 p3 | 1900 | S | 629 | [69] | 629 | 0.99 |
| 14 | 20028490 p21 | 1917 | N | 200 | [200] |  | 1.00 |
| 15 | 20030185 p2 | 1927 | N | 114 | [114] |  | 0.98 |
| 16 | 20031278 p10 | 1932 | N | 688 | [688] |  | 0.99 |
| 17 | 20033340 p4 | 1942 | N | 397 | — | 397 | 0.99 |
| 18 | 20034911 p5 | 1950 | N | 696 | [696] |  | 0.99 |
| 19 | 20037223 p4 | 1961 | N | 59 | — | 59 | 1.00 |
| 20 | 20004800 p7 | 1976 | N | 574 | — | 574 | 1.00 |
| 21 | 20013612 p3 | 1985 | S | 301 | — | 301 | 1.00 |
| 22 | 20042484 p1 | 1997 | S | 569 | — | 569 | 0.97 |
| 23 | 20026952 p7 | 1899 | N | 587 | — | 587 | 0.62 |
| 24 | 20027632 p1 | 1907 | S | 360 | — | 360 | 0.95 |
| 25 | 20028817 p2 | 1919 | S | 382 | [382] |  | 0.99 |
| 26 | 20029708 p13 | 1924 | N | 484 | [484] |  | 0.99 |
| 27 | 20031568 p2 | 1933 | N | 833 | [833] |  | 0.99 |
| 28 | 20033993 p14 | 1946 | S | 346 | [346] |  | 0.98 |
| 29 | 20036437 p2 | 1957 | N | 975 | — | 975 | 0.98 |
| 30 | 20038318 p3 | 1965 | S | 208 | — | 208 | 0.99 |
| 31 | 20006268 p1 | 1977 | N | 1742 | — | 1742 | 0.99 |
| 32 | 20010187 p1 | 1981 | N | 1794 | — | 1794 | 0.99 |
| 33 | 20025098 p5 | 1994 | S | 1121 | — | 1121 | 0.98 |
| 34 | 20026855 p6 | 1897 | N | 1356 | — | 1356 | 0.99 |
| 35 | 20027224 p17 | 1903 | N | 397 | [897] | 397 | 0.96 |
| 36 | 20028570 p1 | 1918 | S | 1 | — | 1 | 0.96 |
| 37 | 20029831 p18 | 1925 | N | 104 | [104] |  | 0.99 |
| 38 | 20031377 p10 | 1932 | S | 645 | [645] |  | 0.98 |
| 39 | 20033812 p1 | 1946 | N | 23 | [23] |  | 0.98 |
| 40 | 20035208 p27 | 1952 | N | 58 | — | 58 | 1.00 |
| 41 | 20038243 p25 | 1965 | N | 574 | — | 574 | 1.00 |
| 42 | 20006988 p2 | 1978 | N | 1448 | — | 1448 | 1.00 |
| 43 | 20016565 p1 | 1988 | S | 210 | — | 210 | 0.99 |
| 44 | 20021852 p4 | 1992 | S | 760 | — | 760 | 0.99 |
