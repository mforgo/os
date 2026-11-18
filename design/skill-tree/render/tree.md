# Math skill tree — all branches

```mermaid
flowchart TD
  classDef mastered fill:#2e7d32,color:#fff,stroke:#1b5e20
  classDef available fill:#f9a825,color:#000,stroke:#f57f17
  classDef locked fill:#9e9e9e,color:#fff,stroke:#616161
  N0["ma-m000<br/>Limity posloupností podle definice"]:::locked
  N1["ma-m005<br/>Aritmetika limit"]:::locked
  N2["ma-m010<br/>Dva policajti (sendvičová věta)"]:::locked
  N3["ma-m015<br/>Rozdíly odmocnin a vybrané posloupnosti"]:::locked
  N4["ma-m020<br/>Rekurentně zadané posloupnosti"]:::locked
  N5["ma-m030<br/>Limes superior a limes inferior"]:::locked
  N6["ma-m025<br/>Těžší limity a hromadné body"]:::locked
  N7["ma-m035<br/>První zápočtová písemka (checkpoint)"]:::locked
  N8["ma-f000<br/>Limity funkcí: definice a jednostranné limity"]:::locked
  N9["ma-f005<br/>Limity funkcí: standardní limity a algebra"]:::locked
  N10["ma-f010<br/>Limity typu 1^∞ a exponenciální trik"]:::locked
  N11["ma-f015<br/>Těžší limity funkcí a substituce"]:::locked
  N12["ma-d000<br/>Derivace: pravidla a problémové body"]:::locked
  N13["ma-d005<br/>l'Hospitalovo pravidlo"]:::locked
  N14["ma-d010<br/>Druhá zápočtová písemka (checkpoint)"]:::locked
  N15["ma-g005<br/>Průběh funkce a důkazy nerovností"]:::locked
  N16["ma-T010<br/>Taylorův polynom 1"]:::locked
  N17["ma-T015<br/>Taylorův polynom 2"]:::locked
  N18["ma-x005<br/>Zkouškové písemky"]:::locked
  N19["comp-A<br/>Soutěžní algebra a diskrétní struktury"]:::locked
  N20["comp-M<br/>Soutěžní analýza a nerovnosti"]:::locked
  N21["comp-C<br/>Soutěžní kombinatorika a pravděpodobnost"]:::locked
  N22["comp-N<br/>Soutěžní teorie čísel"]:::locked
  N23["comp-G<br/>Soutěžní geometrie"]:::locked
  N24["comp-90<br/>90minutový soutěžní formát"]:::locked
  N25["dm-l000<br/>Výroková logika, množiny a základní důkazové triky"]:::locked
  N26["dm-n000<br/>Dělitelnost, kongruence a diofantické úlohy"]:::locked
  N27["dm-i000<br/>Invarianty, indukce a rekurentní úlohy"]:::locked
  N28["dm-c005<br/>Počítání, binomická čísla a inkluze–exkluze"]:::locked
  N29["dm-p000<br/>Uspořádání, permutace a multimomické koeficienty"]:::locked
  N30["dm-e000<br/>Úvod do pravděpodobnosti"]:::locked
  N31["dm-g100<br/>Grafy: stupně, regularita, souvislost a mosty"]:::locked
  N32["dm-g200<br/>Stromy, eulerovské grafy a orientace"]:::locked
  N33["dm-x000<br/>Zápočet NMIN105"]:::locked
  N34["t000-school-algebra<br/>Školská algebra: nerovnice, odmocniny, absolutní hodnota, inverze"]:::available
  N35["t000-logic<br/>Výroky, kvantifikátory a negace"]:::locked
  N36["t000-induction<br/>Matematická indukce"]:::locked
  N37["t000-proof-techniques<br/>Metody důkazů: přímý, protipříklad, množiny a vzory"]:::locked
  N38["t000-trig-sums<br/>Součty goniometrických řad (Moivre)"]:::locked
  N39["t000-supremum<br/>Supremum a infimum"]:::locked
  N40["t000-cardinality<br/>Mohutnosti množin (volitelná hloubka)"]:::locked
  N41["la-g000<br/>Analytická geometrie: přímky, roviny a soustavy"]:::locked
  N42["la-z000<br/>Zobrazení: vlastnosti a skládání"]:::locked
  N43["la-s005<br/>Soustavy lineárních rovnic a Gaussova eliminace"]:::locked
  N44["la-f000<br/>Tělesa a matice"]:::locked
  N45["la-m005<br/>Matice soustavy a zobrazení daná maticí"]:::locked
  N46["la-r005<br/>Regulární matice a jednostranné inverze"]:::locked
  N47["la-v005<br/>Vektorové prostory, podprostory a lineární obal"]:::locked
  N48["la-v007<br/>Lineární (ne)závislost"]:::locked
  N49["la-v010<br/>Báze a dimenze"]:::locked
  N50["la-v015<br/>Souřadnice vzhledem k bázi a matice přechodu"]:::locked
  N51["la-l000<br/>Lineární zobrazení a jejich matice"]:::locked
  N52["la-l005<br/>Typy lineárních zobrazení, jádro a obraz"]:::locked
  N53["la-d000<br/>Permutace a determinanty"]:::locked
  N54["la-x001<br/>1. midterm (kapitoly 2–4)"]:::locked
  N55["la-x002<br/>2. midterm (kapitoly 2–5)"]:::locked
  N56["la-x003<br/>Zápočtový test / zkoušková písemka"]:::locked
  N37 --> N0
  N39 --> N0
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N3 --> N5
  N4 --> N6
  N5 --> N6
  N4 --> N7
  N6 --> N7
  N5 --> N7
  N7 --> N8
  N8 --> N9
  N9 --> N10
  N10 --> N11
  N9 --> N11
  N11 --> N12
  N12 --> N13
  N13 --> N14
  N13 --> N15
  N12 --> N15
  N12 --> N16
  N16 --> N17
  N15 --> N17
  N15 --> N18
  N17 --> N18
  N14 --> N18
  N41 --> N19
  N42 --> N19
  N0 --> N20
  N1 --> N20
  N28 --> N21
  N37 --> N22
  N36 --> N23
  N19 --> N24
  N20 --> N24
  N21 --> N24
  N35 --> N25
  N37 --> N25
  N25 --> N26
  N36 --> N26
  N25 --> N27
  N36 --> N27
  N25 --> N28
  N27 --> N28
  N28 --> N29
  N28 --> N30
  N26 --> N30
  N27 --> N31
  N28 --> N31
  N31 --> N32
  N26 --> N33
  N27 --> N33
  N28 --> N33
  N29 --> N33
  N30 --> N33
  N34 --> N35
  N34 --> N36
  N36 --> N37
  N35 --> N37
  N36 --> N38
  N37 --> N39
  N39 --> N40
  N34 --> N41
  N41 --> N42
  N42 --> N43
  N43 --> N44
  N44 --> N45
  N45 --> N46
  N46 --> N47
  N47 --> N48
  N48 --> N49
  N49 --> N50
  N50 --> N51
  N51 --> N52
  N52 --> N53
  N43 --> N54
  N44 --> N54
  N45 --> N54
  N46 --> N54
  N47 --> N55
  N48 --> N55
  N49 --> N55
  N50 --> N55
  N53 --> N56
  N54 --> N56
  N55 --> N56
```

## Progress

| node | name | status | gate |
|---|---|---|---|
| `ma-m000` | Limity posloupností podle definice | locked | 0/4 solved, 0★ (need 2/0★) |
| `ma-m005` | Aritmetika limit | locked | 0/8 solved, 0★ (need 4/0★) |
| `ma-m010` | Dva policajti (sendvičová věta) | locked | 0/8 solved, 0★ (need 4/0★) |
| `ma-m015` | Rozdíly odmocnin a vybrané posloupnosti | locked | 0/10 solved, 0★ (need 4/1★) |
| `ma-m020` | Rekurentně zadané posloupnosti | locked | 0/9 solved, 0★ (need 4/2★) |
| `ma-m030` | Limes superior a limes inferior | locked | 0/9 solved, 0★ (need 4/1★) |
| `ma-m025` | Těžší limity a hromadné body | locked | 0/8 solved, 0★ (need 4/1★) |
| `ma-m035` | První zápočtová písemka (checkpoint) | locked | Sit the in-class 1st zápočtová písemka; target ≥ 50 % of its points. Record it under checkpoints in progress.yaml. |
| `ma-f000` | Limity funkcí: definice a jednostranné limity | locked | 0/3 solved, 0★ (need 2/0★) |
| `ma-f005` | Limity funkcí: standardní limity a algebra | locked | 0/25 solved, 0★ (need 6/1★) |
| `ma-f010` | Limity typu 1^∞ a exponenciální trik | locked | 0/6 solved, 0★ (need 3/1★) |
| `ma-f015` | Těžší limity funkcí a substituce | locked | 0/16 solved, 0★ (need 5/2★) |
| `ma-d000` | Derivace: pravidla a problémové body | locked | 0/22 solved, 0★ (need 5/1★) |
| `ma-d005` | l'Hospitalovo pravidlo | locked | 0/8 solved, 0★ (need 4/0★) |
| `ma-d010` | Druhá zápočtová písemka (checkpoint) | locked | Sit the in-class 2nd zápočtová písemka; target ≥ 50 % of its points. Record it under checkpoints in progress.yaml. |
| `ma-g005` | Průběh funkce a důkazy nerovností | locked | 0/11 solved, 0★ (need 4/1★) |
| `ma-T010` | Taylorův polynom 1 | locked | 0/9 solved, 0★ (need 4/0★) |
| `ma-T015` | Taylorův polynom 2 | locked | 0/7 solved, 0★ (need 4/0★) |
| `ma-x005` | Zkouškové písemky | locked | 0/8 solved, 0★ (need 4/0★) |
| `comp-A` | Soutěžní algebra a diskrétní struktury | locked | 0/4 solved, 0★ (need 3/2★) |
| `comp-M` | Soutěžní analýza a nerovnosti | locked | 0/4 solved, 0★ (need 3/2★) |
| `comp-C` | Soutěžní kombinatorika a pravděpodobnost | locked | 0/5 solved, 0★ (need 3/2★) |
| `comp-N` | Soutěžní teorie čísel | locked | 0/3 solved, 0★ (need 2/2★) |
| `comp-G` | Soutěžní geometrie | locked | 0/3 solved, 0★ (need 2/2★) |
| `comp-90` | 90minutový soutěžní formát | locked | Zvládnout 90minutový formát: vyřešit alespoň 2 úlohy v jedné živé soutěžní sérii (nebo ekvivalentní domácí prezentaci). Zapiš výsledek mezi checkpoints. |
| `dm-l000` | Výroková logika, množiny a základní důkazové triky | locked | 0/4 solved, 0★ (need 3/1★) |
| `dm-n000` | Dělitelnost, kongruence a diofantické úlohy | locked | 0/8 solved, 0★ (need 4/2★) |
| `dm-i000` | Invarianty, indukce a rekurentní úlohy | locked | 0/8 solved, 0★ (need 4/2★) |
| `dm-c005` | Počítání, binomická čísla a inkluze–exkluze | locked | 0/14 solved, 0★ (need 5/2★) |
| `dm-p000` | Uspořádání, permutace a multimomické koeficienty | locked | 0/5 solved, 0★ (need 3/2★) |
| `dm-e000` | Úvod do pravděpodobnosti | locked | 0/4 solved, 0★ (need 2/2★) |
| `dm-g100` | Grafy: stupně, regularita, souvislost a mosty | locked | 0/6 solved, 0★ (need 3/2★) |
| `dm-g200` | Stromy, eulerovské grafy a orientace | locked | 0/3 solved, 0★ (need 2/2★) |
| `dm-x000` | Zápočet NMIN105 | locked | Zápočet NMIN105: průběžné písemky (plán 10×10 b + 2 opravné), 4 DÚ sady a aktivita; cíl ≈ 2/3 plánu. Aktuální body viz vysledky.pdf (mforgo). Zapiš výsledek mezi checkpoints. |
| `t000-school-algebra` | Školská algebra: nerovnice, odmocniny, absolutní hodnota, inverze | available | 0/5 solved, 0★ (need 3/0★) |
| `t000-logic` | Výroky, kvantifikátory a negace | locked | 0/3 solved, 0★ (need 2/0★) |
| `t000-induction` | Matematická indukce | locked | 0/4 solved, 0★ (need 3/0★) |
| `t000-proof-techniques` | Metody důkazů: přímý, protipříklad, množiny a vzory | locked | 0/7 solved, 0★ (need 3/1★) |
| `t000-trig-sums` | Součty goniometrických řad (Moivre) | locked | 0/1 solved, 0★ (need 1/0★) |
| `t000-supremum` | Supremum a infimum | locked | 0/7 solved, 0★ (need 3/0★) |
| `t000-cardinality` | Mohutnosti množin (volitelná hloubka) | locked | 0/3 solved, 0★ (need 2/1★) |
| `la-g000` | Analytická geometrie: přímky, roviny a soustavy | locked | 0/12 solved, 0★ (need 5/1★) |
| `la-z000` | Zobrazení: vlastnosti a skládání | locked | 0/18 solved, 0★ (need 5/2★) |
| `la-s005` | Soustavy lineárních rovnic a Gaussova eliminace | locked | 0/13 solved, 0★ (need 4/2★) |
| `la-f000` | Tělesa a matice | locked | 0/10 solved, 0★ (need 4/2★) |
| `la-m005` | Matice soustavy a zobrazení daná maticí | locked | 0/14 solved, 0★ (need 5/2★) |
| `la-r005` | Regulární matice a jednostranné inverze | locked | 0/17 solved, 0★ (need 5/2★) |
| `la-v005` | Vektorové prostory, podprostory a lineární obal | locked | 0/12 solved, 0★ (need 5/2★) |
| `la-v007` | Lineární (ne)závislost | locked | 0/13 solved, 0★ (need 4/2★) |
| `la-v010` | Báze a dimenze | locked | 0/14 solved, 0★ (need 5/2★) |
| `la-v015` | Souřadnice vzhledem k bázi a matice přechodu | locked | 0/14 solved, 0★ (need 5/2★) |
| `la-l000` | Lineární zobrazení a jejich matice | locked | 0/10 solved, 0★ (need 4/2★) |
| `la-l005` | Typy lineárních zobrazení, jádro a obraz | locked | 0/11 solved, 0★ (need 4/2★) |
| `la-d000` | Permutace a determinanty | locked | 0/10 solved, 0★ (need 4/2★) |
| `la-x001` | 1. midterm (kapitoly 2–4) | locked | Simulate the 1st midterm (Wed 18. 11., 90 min, chapters 2–4) from the archived samples; target ≥ 50 % (NMAG111: 35/70). Sections: Ano/Ne, definitions, quick compute, formulate theorems, standard computation, short proofs, non-routine problem. Record the score under checkpoints in progress.yaml. |
| `la-x002` | 2. midterm (kapitoly 2–5) | locked | Simulate the 2nd midterm (Wed 16. 12., 90 min, chapters 2–5) from an archived sample; target ≥ 50 % (NMAG111: 35/70). Record the score under checkpoints in progress.yaml. |
| `la-x003` | Zápočtový test / zkoušková písemka | locked | Sit a full exam paper (NMAG111: 3 h, 100 pts, ≥ 55 for grade 3) or the zápočtový test (90 min, 8 items, ≥ 60 %). Blueprint: 4× Ano/Ne, 4× definitions, 5× quick compute, 4× formulate theorems, 3× computation with procedure, 4× short proofs, 3× hard problems. Record under checkpoints. |
