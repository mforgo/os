# Tier 0 — School foundations

```mermaid
flowchart TD
  classDef mastered fill:#2e7d32,color:#fff,stroke:#1b5e20
  classDef available fill:#f9a825,color:#000,stroke:#f57f17
  classDef locked fill:#9e9e9e,color:#fff,stroke:#616161
  N0["t000-school-algebra<br/>Školská algebra: nerovnice, odmocniny, absolutní hodnota, inverze"]:::available
  N1["t000-logic<br/>Výroky, kvantifikátory a negace"]:::locked
  N2["t000-induction<br/>Matematická indukce"]:::locked
  N3["t000-proof-techniques<br/>Metody důkazů: přímý, protipříklad, množiny a vzory"]:::locked
  N4["t000-trig-sums<br/>Součty goniometrických řad (Moivre)"]:::locked
  N5["t000-supremum<br/>Supremum a infimum"]:::locked
  N6["t000-cardinality<br/>Mohutnosti množin (volitelná hloubka)"]:::locked
  N0 --> N1
  N0 --> N2
  N2 --> N3
  N1 --> N3
  N2 --> N4
  N3 --> N5
  N5 --> N6
```

## Progress

| node | name | status | gate |
|---|---|---|---|
| `t000-school-algebra` | Školská algebra: nerovnice, odmocniny, absolutní hodnota, inverze | available | 0/5 solved, 0★ (need 3/0★) |
| `t000-logic` | Výroky, kvantifikátory a negace | locked | 0/3 solved, 0★ (need 2/0★) |
| `t000-induction` | Matematická indukce | locked | 0/4 solved, 0★ (need 3/0★) |
| `t000-proof-techniques` | Metody důkazů: přímý, protipříklad, množiny a vzory | locked | 0/7 solved, 0★ (need 3/1★) |
| `t000-trig-sums` | Součty goniometrických řad (Moivre) | locked | 0/1 solved, 0★ (need 1/0★) |
| `t000-supremum` | Supremum a infimum | locked | 0/7 solved, 0★ (need 3/0★) |
| `t000-cardinality` | Mohutnosti množin (volitelná hloubka) | locked | 0/3 solved, 0★ (need 2/1★) |
