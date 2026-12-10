# Retrieval eval: strategy `h3_ctx`

Model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, top_k = 3, questions sha256 `aca8605a4ac1`.

| Questions | n | hit@1 | hit@3 | file hit@3 | MRR |
|---|---|---|---|---|---|
| all | 20 | 0.55 | 0.75 | 0.95 | 0.64 |
| en | 12 | 0.58 | 0.83 | 1.00 | 0.69 |
| hr | 8 | 0.50 | 0.62 | 0.88 | 0.56 |

Average top-1 score: in-scope **0.481**, out-of-scope **0.337**.

## Failed: expected section not in the top 3

- **en-01** Why is my bill so high after my trip to Sarajevo?  
  expected roaming-policy.md §2, got billing-policy.md §4.2 (0.468), roaming-policy.md §1.1 (0.398), billing-policy.md §2.2 (0.392)
- **en-08** I left my phone on the bus yesterday. How do I stop someone else from using my number?  
  expected sim-esim-policy.md §1, got sim-esim-policy.md §3.3 (0.393), roaming-policy.md §2.3 (0.325), sim-esim-policy.md §2.2 (0.323)
- **hr-03** Idem za vikend u Mostar. Hoću li tamo morati posebno plaćati internet?  
  expected roaming-policy.md §2, got plans-and-pricing.md §2.3 (0.311), outages-policy.md §4.1 (0.308), roaming-policy.md §3.1 (0.279)
- **hr-04** Od jutros u Zadru nemam signala. Znate li što se događa?  
  expected outages-policy.md §1, got roaming-policy.md §2.3 (0.218), sim-esim-policy.md §3.3 (0.213), sim-esim-policy.md §2.2 (0.194)
- **hr-07** Ugovor mi je istekao prošli mjesec. Mogu li sada otići bez plaćanja penala?  
  expected contracts-policy.md §1, got contracts-policy.md §2.2 (0.453), contracts-policy.md §3.2 (0.451), billing-policy.md §1.3 (0.384)

## All questions

| id | expected | rank | top 3 |
|---|---|---|---|
| en-01 | roaming-policy.md §2 | miss | billing-policy.md §4.2 (0.468), roaming-policy.md §1.1 (0.398), billing-policy.md §2.2 (0.392) |
| en-02 | roaming-policy.md §1 | 3 | plans-and-pricing.md §2.2 (0.587), roaming-policy.md §2.3 (0.528), roaming-policy.md §1.1 (0.524) |
| en-03 | billing-policy.md §4 | 1 | billing-policy.md §4.2 (0.624), plans-and-pricing.md §2.1 (0.522), roaming-policy.md §4.2 (0.465) |
| en-04 | contracts-policy.md §2 | 1 | contracts-policy.md §2.2 (0.611), contracts-policy.md §2.1 (0.596), contracts-policy.md §3.2 (0.574) |
| en-05 | contracts-policy.md §4 | 2 | plans-and-pricing.md §5.2 (0.487), contracts-policy.md §4.2 (0.478), contracts-policy.md §4.4 (0.459) |
| en-06 | outages-policy.md §2 | 2 | outages-policy.md §3.1 (0.348), outages-policy.md §2.2 (0.333), outages-policy.md §1.3 (0.306) |
| en-07 | billing-policy.md §4 | 1 | billing-policy.md §4.2 (0.472), billing-policy.md §3.2 (0.399), billing-policy.md §4.3 (0.386) |
| en-08 | sim-esim-policy.md §1 | miss | sim-esim-policy.md §3.3 (0.393), roaming-policy.md §2.3 (0.325), sim-esim-policy.md §2.2 (0.323) |
| en-09 | billing-policy.md §3 | 1 | billing-policy.md §3.2 (0.687), billing-policy.md §3.1 (0.475), billing-policy.md §1.4 (0.456) |
| en-10 | roaming-policy.md §3 | 1 | roaming-policy.md §3.1 (0.575), plans-and-pricing.md §3 (0.492), roaming-policy.md §2.2 (0.456) |
| en-11 | contracts-policy.md §5 | 1 | contracts-policy.md §5.1 (0.445), sim-esim-policy.md §2.2 (0.407), contracts-policy.md §5.2 (0.405) |
| en-12 | plans-and-pricing.md §2 | 1 | plans-and-pricing.md §2.2 (0.624), roaming-policy.md §1.1 (0.466), roaming-policy.md §2.3 (0.465) |
| hr-01 | sim-esim-policy.md §2 | 1 | sim-esim-policy.md §2.2 (0.625), sim-esim-policy.md §3.3 (0.606), sim-esim-policy.md §2.3 (0.587) |
| hr-02 | sim-esim-policy.md §3 | 1 | sim-esim-policy.md §3.3 (0.625), sim-esim-policy.md §2.3 (0.604), sim-esim-policy.md §3.1 (0.589) |
| hr-03 | roaming-policy.md §2 | miss | plans-and-pricing.md §2.3 (0.311), outages-policy.md §4.1 (0.308), roaming-policy.md §3.1 (0.279) |
| hr-04 | outages-policy.md §1 | miss | roaming-policy.md §2.3 (0.218), sim-esim-policy.md §3.3 (0.213), sim-esim-policy.md §2.2 (0.194) |
| hr-05 | outages-policy.md §4 | 1 | outages-policy.md §4.1 (0.363), billing-policy.md §3.2 (0.335), outages-policy.md §2.1 (0.295) |
| hr-06 | plans-and-pricing.md §5 | 1 | plans-and-pricing.md §5.1 (0.399), outages-policy.md §4.1 (0.330), plans-and-pricing.md §1.2 (0.320) |
| hr-07 | contracts-policy.md §1 | miss | contracts-policy.md §2.2 (0.453), contracts-policy.md §3.2 (0.451), billing-policy.md §1.3 (0.384) |
| hr-08 | plans-and-pricing.md §4 | 2 | contracts-policy.md §2.2 (0.313), plans-and-pricing.md §4.1 (0.280), outages-policy.md §4.1 (0.278) |

## Out of scope

| id | question | top hit | score |
|---|---|---|---|
| oos-01 | What will the weather be like in Split this weekend? | billing-policy.md §1.1 | 0.242 |
| oos-02 | Kako se radi sarma? | contracts-policy.md §3.1 | 0.201 |
| oos-03 | How much does a Netflix subscription cost per month in Croatia? | plans-and-pricing.md §2.2 | 0.569 |
