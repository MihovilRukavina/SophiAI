# Retrieval eval: strategy `h2`

Model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, top_k = 3, questions sha256 `aca8605a4ac1`.

| Questions | n | hit@1 | hit@3 | file hit@3 | MRR |
|---|---|---|---|---|---|
| all | 20 | 0.55 | 0.70 | 1.00 | 0.62 |
| en | 12 | 0.58 | 0.75 | 1.00 | 0.67 |
| hr | 8 | 0.50 | 0.62 | 1.00 | 0.56 |

Average top-1 score: in-scope **0.469**, out-of-scope **0.331**.

## Failed: expected section not in the top 3

- **en-01** Why is my bill so high after my trip to Sarajevo?  
  expected roaming-policy.md §2, got plans-and-pricing.md §2 (0.444), roaming-policy.md §1 (0.422), roaming-policy.md §3 (0.368)
- **en-03** My last bill was three times the normal amount because of roaming. Can I get some of that money back?  
  expected billing-policy.md §4, got plans-and-pricing.md §2 (0.539), billing-policy.md §2 (0.489), roaming-policy.md §4 (0.467)
- **en-06** Your website says there's no network problem in my town, but I still have no signal. What happens now?  
  expected outages-policy.md §2, got outages-policy.md §3 (0.319), outages-policy.md §1 (0.311), sim-esim-policy.md §3 (0.270)
- **hr-03** Idem za vikend u Mostar. Hoću li tamo morati posebno plaćati internet?  
  expected roaming-policy.md §2, got roaming-policy.md §1 (0.293), roaming-policy.md §3 (0.292), billing-policy.md §3 (0.270)
- **hr-04** Od jutros u Zadru nemam signala. Znate li što se događa?  
  expected outages-policy.md §1, got outages-policy.md §3 (0.204), sim-esim-policy.md §3 (0.193), sim-esim-policy.md §1 (0.185)
- **hr-07** Ugovor mi je istekao prošli mjesec. Mogu li sada otići bez plaćanja penala?  
  expected contracts-policy.md §1, got contracts-policy.md §2 (0.413), outages-policy.md §4 (0.402), plans-and-pricing.md §2 (0.335)

## All questions

| id | expected | rank | top 3 |
|---|---|---|---|
| en-01 | roaming-policy.md §2 | miss | plans-and-pricing.md §2 (0.444), roaming-policy.md §1 (0.422), roaming-policy.md §3 (0.368) |
| en-02 | roaming-policy.md §1 | 1 | roaming-policy.md §1 (0.510), roaming-policy.md §3 (0.478), roaming-policy.md §2 (0.435) |
| en-03 | billing-policy.md §4 | miss | plans-and-pricing.md §2 (0.539), billing-policy.md §2 (0.489), roaming-policy.md §4 (0.467) |
| en-04 | contracts-policy.md §2 | 1 | contracts-policy.md §2 (0.628), contracts-policy.md §3 (0.464), contracts-policy.md §4 (0.454) |
| en-05 | contracts-policy.md §4 | 1 | contracts-policy.md §4 (0.486), plans-and-pricing.md §1 (0.349), plans-and-pricing.md §5 (0.348) |
| en-06 | outages-policy.md §2 | miss | outages-policy.md §3 (0.319), outages-policy.md §1 (0.311), sim-esim-policy.md §3 (0.270) |
| en-07 | billing-policy.md §4 | 2 | plans-and-pricing.md §2 (0.412), billing-policy.md §4 (0.383), billing-policy.md §3 (0.381) |
| en-08 | sim-esim-policy.md §1 | 1 | sim-esim-policy.md §1 (0.405), outages-policy.md §2 (0.399), contracts-policy.md §5 (0.377) |
| en-09 | billing-policy.md §3 | 1 | billing-policy.md §3 (0.675), outages-policy.md §4 (0.455), plans-and-pricing.md §2 (0.410) |
| en-10 | roaming-policy.md §3 | 1 | roaming-policy.md §3 (0.628), plans-and-pricing.md §3 (0.558), plans-and-pricing.md §2 (0.467) |
| en-11 | contracts-policy.md §5 | 1 | contracts-policy.md §5 (0.479), billing-policy.md §3 (0.385), outages-policy.md §2 (0.335) |
| en-12 | plans-and-pricing.md §2 | 2 | roaming-policy.md §1 (0.564), plans-and-pricing.md §2 (0.468), roaming-policy.md §2 (0.421) |
| hr-01 | sim-esim-policy.md §2 | 1 | sim-esim-policy.md §2 (0.633), sim-esim-policy.md §3 (0.538), sim-esim-policy.md §1 (0.447) |
| hr-02 | sim-esim-policy.md §3 | 1 | sim-esim-policy.md §3 (0.721), sim-esim-policy.md §2 (0.610), sim-esim-policy.md §1 (0.454) |
| hr-03 | roaming-policy.md §2 | miss | roaming-policy.md §1 (0.293), roaming-policy.md §3 (0.292), billing-policy.md §3 (0.270) |
| hr-04 | outages-policy.md §1 | miss | outages-policy.md §3 (0.204), sim-esim-policy.md §3 (0.193), sim-esim-policy.md §1 (0.185) |
| hr-05 | outages-policy.md §4 | 2 | billing-policy.md §3 (0.309), outages-policy.md §4 (0.269), sim-esim-policy.md §1 (0.249) |
| hr-06 | plans-and-pricing.md §5 | 1 | plans-and-pricing.md §5 (0.417), plans-and-pricing.md §2 (0.323), plans-and-pricing.md §1 (0.320) |
| hr-07 | contracts-policy.md §1 | miss | contracts-policy.md §2 (0.413), outages-policy.md §4 (0.402), plans-and-pricing.md §2 (0.335) |
| hr-08 | plans-and-pricing.md §4 | 1 | plans-and-pricing.md §4 (0.309), outages-policy.md §4 (0.291), contracts-policy.md §2 (0.290) |

## Out of scope

| id | question | top hit | score |
|---|---|---|---|
| oos-01 | What will the weather be like in Split this weekend? | outages-policy.md §3 | 0.242 |
| oos-02 | Kako se radi sarma? | contracts-policy.md §3 | 0.226 |
| oos-03 | How much does a Netflix subscription cost per month in Croatia? | roaming-policy.md §1 | 0.526 |
