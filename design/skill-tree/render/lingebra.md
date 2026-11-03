# Tier 1 — Lineární algebra 1

```mermaid
flowchart TD
  classDef mastered fill:#2e7d32,color:#fff,stroke:#1b5e20
  classDef available fill:#f9a825,color:#000,stroke:#f57f17
  classDef locked fill:#9e9e9e,color:#fff,stroke:#616161
  N0["la-g000<br/>Analytická geometrie: přímky, roviny a soustavy"]:::locked
  N1["la-z000<br/>Zobrazení: vlastnosti a skládání"]:::locked
  N2["la-s005<br/>Soustavy lineárních rovnic a Gaussova eliminace"]:::locked
  N3["la-f000<br/>Tělesa a matice"]:::locked
  N4["la-m005<br/>Matice soustavy a zobrazení daná maticí"]:::locked
  N5["la-r005<br/>Regulární matice a jednostranné inverze"]:::locked
  N6["la-v005<br/>Vektorové prostory, podprostory a lineární obal"]:::locked
  N7["la-v007<br/>Lineární (ne)závislost"]:::locked
  N8["la-v010<br/>Báze a dimenze"]:::locked
  N9["la-v015<br/>Souřadnice vzhledem k bázi a matice přechodu"]:::locked
  N10["la-l000<br/>Lineární zobrazení a jejich matice"]:::locked
  N11["la-l005<br/>Typy lineárních zobrazení, jádro a obraz"]:::locked
  N12["la-d000<br/>Permutace a determinanty"]:::locked
  N13["la-x001<br/>1. midterm (kapitoly 2–4)"]:::locked
  N14["la-x002<br/>2. midterm (kapitoly 2–5)"]:::locked
  N15["la-x003<br/>Zápočtový test / zkoušková písemka"]:::locked
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N4 --> N5
  N5 --> N6
  N6 --> N7
  N7 --> N8
  N8 --> N9
  N9 --> N10
  N10 --> N11
  N11 --> N12
  N2 --> N13
  N3 --> N13
  N4 --> N13
  N5 --> N13
  N6 --> N14
  N7 --> N14
  N8 --> N14
  N9 --> N14
  N12 --> N15
  N13 --> N15
  N14 --> N15
```

## Progress

| node | name | status | gate |
|---|---|---|---|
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
