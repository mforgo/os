# Tier 1 — Diskrétní matematika (NMIN105)

```mermaid
flowchart TD
  classDef mastered fill:#2e7d32,color:#fff,stroke:#1b5e20
  classDef available fill:#f9a825,color:#000,stroke:#f57f17
  classDef locked fill:#9e9e9e,color:#fff,stroke:#616161
  N0["dm-l000<br/>Výroková logika, množiny a základní důkazové triky"]:::locked
  N1["dm-n000<br/>Dělitelnost, kongruence a diofantické úlohy"]:::locked
  N2["dm-i000<br/>Invarianty, indukce a rekurentní úlohy"]:::locked
  N3["dm-c005<br/>Počítání, binomická čísla a inkluze–exkluze"]:::locked
  N4["dm-p000<br/>Uspořádání, permutace a multimomické koeficienty"]:::locked
  N5["dm-e000<br/>Úvod do pravděpodobnosti"]:::locked
  N6["dm-g100<br/>Grafy: stupně, regularita, souvislost a mosty"]:::locked
  N7["dm-g200<br/>Stromy, eulerovské grafy a orientace"]:::locked
  N8["dm-x000<br/>Zápočet NMIN105"]:::locked
  N0 --> N1
  N0 --> N2
  N0 --> N3
  N2 --> N3
  N3 --> N4
  N3 --> N5
  N1 --> N5
  N2 --> N6
  N3 --> N6
  N6 --> N7
  N1 --> N8
  N2 --> N8
  N3 --> N8
  N4 --> N8
  N5 --> N8
```

## Progress

| node | name | status | gate |
|---|---|---|---|
| `dm-l000` | Výroková logika, množiny a základní důkazové triky | locked | 0/4 solved, 0★ (need 3/1★) |
| `dm-n000` | Dělitelnost, kongruence a diofantické úlohy | locked | 0/8 solved, 0★ (need 4/2★) |
| `dm-i000` | Invarianty, indukce a rekurentní úlohy | locked | 0/8 solved, 0★ (need 4/2★) |
| `dm-c005` | Počítání, binomická čísla a inkluze–exkluze | locked | 0/14 solved, 0★ (need 5/2★) |
| `dm-p000` | Uspořádání, permutace a multimomické koeficienty | locked | 0/5 solved, 0★ (need 3/2★) |
| `dm-e000` | Úvod do pravděpodobnosti | locked | 0/4 solved, 0★ (need 2/2★) |
| `dm-g100` | Grafy: stupně, regularita, souvislost a mosty | locked | 0/6 solved, 0★ (need 3/2★) |
| `dm-g200` | Stromy, eulerovské grafy a orientace | locked | 0/3 solved, 0★ (need 2/2★) |
| `dm-x000` | Zápočet NMIN105 | locked | Zápočet NMIN105: průběžné písemky (plán 10×10 b + 2 opravné), 4 DÚ sady a aktivita; cíl ≈ 2/3 plánu. Aktuální body viz vysledky.pdf (mforgo). Zapiš výsledek mezi checkpoints. |
