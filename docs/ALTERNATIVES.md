# Pharmetix AI: Smart Medicine Alternatives
**Exact-match rule (deterministic).** Each medicine stores structured ingredients with amounts normalised to mg (`0.65 g` = `650 mg`). A `composition_key` is built from sorted `ingredient:amount` pairs + dosage form + route + release type. Two products are an *exact composition match* only if the keys are identical. 650 mg never matches 500 mg; immediate-release never matches extended-release.

**Three sections returned by `GET /alternatives`**
1. `exact_composition`: every catalogue product with the same key (in stock or not).
2. `brand_alternatives`: the subset in stock in this branch (non-expired batches only), different brand or manufacturer, sorted by selling price, with stock, batch expiry, purchase price, selling price, MRP, price difference, saving per unit and %, and a generated plain-language explanation of differences (manufacturer, brand, pack).
3. `therapeutic_alternatives`: same `therapeutic_class`, different composition. Always flagged `requires_pharmacist_review` and never described as generic equivalents.

**What "AI" means here today.** Typo-tolerant search (`difflib` similarity plus substring match) finds the requested product. The explanations are template text built from catalogue fields. No language model is called and no live availability or price is ever invented: figures come from the catalogue and the stock ledger. An LLM explanation layer, if added later, must only paraphrase these structured results.

**Data quality warning.** Each result carries `data_source` and `verified`. Seed data is synthetic (fictional brands). Imported data is `verified=false` until a person verifies it. Therapeutic classes are free-text labels that must come from a reviewed source.
