# Correlations Brief — Why do we win or lose quotes?

_Generated 2026-12-07 09:31 UTC from `outputs/findings.json`. Dummy data (extract dated 2026-11-15)._

## 1. Baseline and definitions

- Quotes: **15,000**; decided (Won + Closed Lost): **13,262**; won: **5,335**.
- Decided quote win rate: **40.23%**. Decided part-line win rate: **33.80%** (60,683 lines).
- Decided win rate = Won (Closed Won, Invoiced, PO Received) / (Won + Closed Lost). Abandoned and open quotes are excluded from the denominator.
- Grains: `clean_quotes` (one row per quotation_number) and `clean_part_lines` (deduplicated part lines, charges removed). No flat table.

## 2. Data hygiene (outcome definition, join fan-out and five more traps)

| Trap | What we found | What we did |
|---|---|---|
| What counts as won or lost | Nine statuses across SAP and Salesforce. 1,411 closed quotes never reached a decision and 327 are still open. | Won = Closed Won, Invoiced, PO Received (5,335). Lost = Closed Lost (7,927). Win rate = won / (won + lost) = 40.23%; abandoned and open quotes are left out. 1,630 won quotes were only partly ordered. |
| Join fan-out | Joining quote lines to ships and their equipment on the IMO number copies every line about four times: 74,329 lines become 303,810 rows (4.09×). | Equipment joined only on equipment_number (one row per line); ship-level counts summed per IMO before joining quotes. Two tables: one row per quote and one row per part line. |
| SAP migration batch | 663 quotes (3,309 lines) carry creation date 2025-09-12: valid-to before creation on 3,158 lines, order before creation on 1,079, turnarounds up to 835 days. All turnarounds over 30 days come from this date. | Flagged and left out of every speed and time analysis; 21 lines with an order date after the 2026-11-15 extract also flagged. |
| Charges posing as parts | FREIGHT, HANDLING and DOC appear as materials on 5,245 lines. | Flagged as charges and left out of part counts, pricing and stock; 4,000 of 4,003 quoted materials then match stock. |
| Customer name variants | 469 spellings of 240 SAP customers (upper case, 'LIMITED.' vs 'Ltd.', 'AS' vs 'A/S'). | Resolved by rules to one name per SAP customer; 1 ambiguous name resolved per quote from the ship's manager (5 of 13 quotes reassigned). |
| Duplicate lines | 60 exact duplicate lines (same quote and line number). | Dropped: 74,329 → 74,269 lines. |
| Missing line values | 8,620 lines have no net value (8,611 after de-duplication). | Recomputed as quantity × net price; the rule reproduces every populated value exactly. |

## 3. Verdicts at a glance

| Ref | Business title | Simple pivot | Verdict | Key comparison | Effect | p |
|---|---|---|---|---|---:|---|
| H1 | Unit Price Premium (Same-Part Baseline) | Looks weak | **Confirmed** | Priced highest vs same part: 25.1% vs Priced lowest vs same part: 44.4% | -19.4 pp | p < 0.0001 |
| H2 | List-Price Discount Depth | Looks true | **Confirmed** | 10%+ above list (outside Compressors): 26.5% vs 10%+ below list (outside Compressors): 49.2% | -22.7 pp | p < 0.0001 |
| H3 | Quote Turnaround Speed | Looks true | **Confirmed** | Like for like: every quote answered in 12 days: 26.0% vs Like for like: every quote answered in 2 days: 42.5% | -16.5 pp | p < 0.0001 |
| H4 | Accounts That Rarely Order From Us | Looks true | **Confirmed** | What they actually won (10 accounts): 16.6% vs What similar quotes usually win: 36.9% | -20.4 pp | — |
| H5 | Aftermarket Copyability of Spare Parts | Looks true | **Real gap, wrong cause** | High copyability (outside Compressors): 36.1% vs Low copyability (outside Compressors): 34.7% | +1.4 pp | p = 0.041 |
| H6 | Line-Item Complexity | Looks true | **Confirmed** | Like for like: every quote with 13 part lines: 34.5% vs Like for like: every quote with 1 part line: 45.2% | -10.6 pp | p < 0.0001 |
| H7 | Shipboard Portfolio Coverage | Looks true | **Cannot test** | 3 types (non-compressor quotes): 39.8% vs 2 types (non-compressor quotes): 43.0% | -3.2 pp | p = 0.060 |
| H8 | Total Quote Value (EUR Size Illusion) | Looks true | **Real gap, wrong cause** | Like for like: every quote worth €23,289: 40.6% vs Like for like: every quote worth €572: 39.8% | +0.8 pp | p = 0.62 |
| H9 | Account Tier & Repeat Relationship | Looks true | **Confirmed** | Like for like: every quote to a first-time buyer: 33.7% vs Like for like: every quote to a customer with 31 earlier wins: 42.4% | -8.7 pp | p < 0.0001 |
| H10 | Salesperson & Team Performance | Looks true | **Cannot test** | Like for like: lowest-scoring team: 35.5% vs Like for like: highest-scoring team: 43.2% | -7.7 pp | p = 0.28 |
| H11 | Compressor Product-Line Gap | Looks true | **Confirmed** | Like for like: every quote as a Compressor quote: 31.8% vs Like for like: every quote as a standard Spare Parts quote: 42.5% | -10.7 pp | p < 0.0001 |
| H12 | Compounding Risk Factors | Looks true | **Confirmed** | Like for like: all three risks: 21.2% vs Like for like: none of the three: 46.5% | -25.2 pp | p < 0.0001 |
| H13 | Service Package Structure | Looks true | **Real gap, wrong cause** | Lowest of the other three (GSD Spare Parts): 42.5% vs Highest of the other three (GSD Spare Parts Express): 43.2% | -0.7 pp | p = 0.85 |
| H14 | Stock Availability (Stocked vs Bought-In) | Looks true | **Cannot test** | Not in stock table (non-compressor): 34.0% vs In stock (non-compressor): 36.9% | -2.8 pp | p < 0.0001 |
| H15 | Delivery Lead Time | Cannot test | **Cannot test** | GSD Spare Parts Express: 43.2% vs GSD Spare Parts (standard): 42.5% | +0.7 pp | p = 0.56 |
| H16 | Abandoned Projects in the 'Lost' Pile | Looks true | **Partly confirmed** | No reason defined (blank or 'not defined'): 49.6% vs Expired: 16.0% | — | — |

## 4. Belief by belief

### H1 · Unit Price Premium (Same-Part Baseline) — Confirmed

*Belief:* We lose because our price is too high. *Claim tested:* Part lines priced above what we normally charge for the same part are won less often.

*Grain:* clean_part_lines (decided quotes). Price is a property of a line. Comparing raw EUR mixes cheap O-rings with pumps, so each line is compared with the median price of the same material_number. *Population:* 60,683 part lines on decided quotes; line outcome = line has a sales order.

**Naive sales view — Raw EUR unit price (the pivot sales would build):** Most expensive fifth (EUR) 31.6% (n=12,137) vs Cheapest fifth (EUR) 35.3% (n=12,138); gap -3.7 pp, p < 0.0001.

**Like-for-like — Price compared with what we usually charge for the same part:** Priced highest vs same part 25.1% (n=12,137) vs Priced lowest vs same part 44.4% (n=12,137); gap -19.4 pp.
Method: Relative price = net_price_eur / median net_price_eur of the same material_number. Quote-level logistic regression controls for line count, quote value, product line, account tier and sales office.

| Bucket | n | Rate |
|---|---:|---:|
| Q1 · -37% to -9% | 12,137 | 44.4% |
| Q2 · -9% to -2% | 12,136 | 36.9% |
| Q3 · -2% to +2% | 12,137 | 32.8% |
| Q4 · +2% to +10% | 12,136 | 29.8% |
| Q5 · +10% to +69% | 12,137 | 25.1% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_quote_prem10 | 0.746 [0.720–0.772] | p < 0.0001 |
| logit_line_prem10 | 0.768 [0.738–0.799] | p < 0.0001 |

*What the data cannot say:* We never see the competitor's price, so this shows our price relative to ourselves, not to the market. A salesperson may price high where they already expect to lose (an urgent or one-off buyer), so part of this gap may run the other way: it does not prove a price cut alone would win the order. Unclassified accounts are quoted higher relative prices than classified ones, so some of the price effect overlaps with account type (the regression separates them).

*Action:* Before a quote goes out, flag any line priced 10% or more above that part's usual price and ask for a reason.

### H2 · List-Price Discount Depth — Confirmed

*Belief:* Our discount is too low. *Claim tested:* Lines sold at a deeper discount to the global list price are won more often.

*Grain:* clean_part_lines with a global base price (decided quotes). Discount is defined per line against that part's list price, and only exists where a list price exists. *Population:* 15,271 decided part lines with a list price (25.1% of part lines; 23.4% of all lines).

**Naive sales view — Discount vs global list price:** 10%+ above list 24.6% (n=3,587) vs 10%+ below list 46.9% (n=2,230); gap -22.3 pp, p < 0.0001.

**Like-for-like — Same comparison outside Compressors, plus a model with both price measures:** 10%+ above list (outside Compressors) 26.5% (n=2,826) vs 10%+ below list (outside Compressors) 49.2% (n=1,680); gap -22.7 pp.
Method: Bands re-tested outside GSD Compressors. A line-level logit (quote-clustered errors) holds discount-to-list and same-part premium together to see which one carries the signal.

| Bucket | n | Rate |
|---|---:|---:|
| 10%+ below list | 1,680 | 49.2% |
| 0–10% below list | 3,727 | 40.4% |
| 0–10% above list | 3,625 | 33.9% |
| 10%+ above list | 2,826 | 26.5% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_gap10_alone | 0.736 [0.702–0.772] | p < 0.0001 |
| logit_gap10_with_prem10 | 0.763 [0.685–0.851] | p < 0.0001 |
| logit_prem10_with_gap10 | 0.956 [0.860–1.062] | p = 0.40 |

*What the data cannot say:* Only 23.4% of lines carry a list price, and those parts may not be typical. Competitor discounts are not in the data, so 'our discount is too low compared with theirs' cannot be tested directly. Discount to list and premium to the same-part median move together almost perfectly, so the data cannot say which one customers react to.

*Action:* Where a part has a list price, check the discount to list; where it has none, use the part's usual price. It is the same check as H1.

### H3 · Quote Turnaround Speed — Confirmed

*Belief:* We quote too slowly. *Claim tested:* Quotes that take longer from customer request to quote creation are won less often.

*Grain:* clean_quotes (decided, with a logged request date, migration batch excluded). Turnaround is a property of the whole quote: request date and creation date are the same on every line. *Population:* 5,662 of 13,262 decided quotes have a logged request date and can be timed; the 2025-09-12 SAP migration batch (663 quotes, 609 of them decided) is left out.

**Naive sales view — Request-to-quote turnaround:** 11–30 days 22.2% (n=162) vs 0–3 days 42.7% (n=3,668); gap -20.4 pp, p < 0.0001.

**Like-for-like — Like-for-like estimate: typical slow vs typical fast answer:** Like for like: every quote answered in 12 days 26.0% (n=162) vs Like for like: every quote answered in 2 days 42.5% (n=3,668); gap -16.5 pp.
Method: Quote-level logistic regression on turnaround days with relative price, line count, value, product line, account tier and sales office. Adjusted rates = average predicted win probability if every quote had the given turnaround (median of the 0–3 and 11–30 day buckets).

| Bucket | n | Rate |
|---|---:|---:|
| GSD Compressors · fast | 811 | 36.2% |
| GSD Service Package · fast | 735 | 43.3% |
| GSD Spare Parts · fast | 1,412 | 44.3% |
| GSD Spare Parts Express · fast | 710 | 46.2% |
| GSD Compressors · slow | 120 | 16.7% |
| GSD Service Package · slow | 106 | 36.8% |
| GSD Spare Parts · slow | 229 | 31.4% |
| GSD Spare Parts Express · slow | 117 | 34.2% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_turnaround_per_day | 0.925 [0.905–0.946] | p < 0.0001 |

*What the data cannot say:* Only 5,662 of 13,262 decided quotes (42.7%) have a logged request date; quotes without it may behave differently. Hard requests (unusual parts, sourcing needed) take longer and may be harder to win anyway; the data cannot separate that from slowness itself. We do not know when the competitor answered, so 'whoever answers first wins' cannot be checked directly. The 2025-09-12 migration batch (663 quotes, 609 of them decided) has fake dates, with turnarounds up to 835 days; it is left out.

*Action:* Target: every quote out within 3 days of the request. Each morning, list open requests older than 3 days; anything older than 6 days goes to the office manager.

### H4 · Accounts That Rarely Order From Us — Confirmed

*Belief:* Certain customers prefer competitors. *Claim tested:* Some customers win far less often than their price, product mix and account tier would predict.

*Grain:* clean_quotes aggregated per SAP customer (accounts with 20+ decided quotes). Preference for a competitor is a property of the customer; 20 decided quotes is the minimum for a stable rate. *Population:* 214 accounts with 20+ decided quotes (12,858 decided quotes).

**Naive sales view — Spread of account win rates:** Lowest account (Zephyrine Maritime Co., Ltd.) 3.2% (n=31) vs Highest account (Dunmore Offshore Management Pte. Ltd.) 67.7% (n=31).

**Like-for-like — 10 accounts in 7 customer groups win far less than their prices and mix predict:** What they actually won (10 accounts) 16.6% (n=434) vs What similar quotes usually win 36.9% (n=434); gap -20.4 pp.
Method: Expected wins per account from the quote-level logit (price premium, line count, value, product line, account tier, office). z = (observed − expected) / binomial SD; |z| > 2.58 ≈ p < 0.01.

| Bucket | n | Rate |
|---|---:|---:|
| Zephyrine Maritime Co., Ltd. | 31 | 3.2% |
| Ostrander Bulk Fleet Pte. Ltd. | 57 | 15.8% |
| Vantor Carriers Fleet B.V. | 31 | 25.8% |
| Lumen Marine Europe S.A. | 34 | 8.8% |
| Halvard Maritime B.V. | 67 | 20.9% |
| Halvard Maritime Asia Inc. | 35 | 14.3% |
| Halvard Maritime Europe A/S | 26 | 11.5% |
| Halvard Maritime Management B.V. | 61 | 24.6% |
| Lumen Marine B.V. | 45 | 15.6% |
| Vellmar Lines Chartering Co., Ltd. | 47 | 14.9% |

*What the data cannot say:* We see that these customers rarely order from us, not who they buy from instead or why. A low rate can mean the customer uses our quote as a price benchmark (see H16 'budget quote'), not that they prefer a competitor. Accounts with fewer than 20 decided quotes are left out; their rates are too noisy to judge. With 214 accounts checked, about 1 would land on this list by chance; use it to start a conversation, not to judge the customer.

*Action:* This month, go through the 7 customer groups with their key account managers, starting with Halvard Maritime Group: are we a price check for them, and should we keep quoting at full effort?

### H5 · Aftermarket Copyability of Spare Parts — Real gap, wrong cause

*Belief:* Certain spare-part categories are structurally uncompetitive. *Claim tested:* Some part categories, especially easy-to-copy wear parts, are won much less often.

*Grain:* clean_part_lines (decided quotes) with the AI part taxonomy. Part category is a property of the line; the 177 descriptions were grouped into 29 families and a copyability tier by the audited AI taxonomy. *Population:* 60,683 decided part lines in 29 part families.

**Naive sales view — Lowest-winning part families vs the rest:** 5 lowest-winning part families 26.8% (n=13,683) vs All other families 35.8% (n=47,000); gap -9.1 pp, p < 0.0001.

**Like-for-like — Copyable vs proprietary parts, outside the Compressor product line:** High copyability (outside Compressors) 36.1% (n=25,800) vs Low copyability (outside Compressors) 34.7% (n=5,768); gap +1.4 pp.
Method: All five lowest families are compressor parts, so the test is repeated outside GSD Compressors, by copyability tier, with a line-level logit controlling for price premium and product line.

| Bucket | n | Rate |
|---|---:|---:|
| High - Commodity/Wear | 25,800 | 36.1% |
| Medium | 15,432 | 35.8% |
| Low - Proprietary/Complex | 5,768 | 34.7% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_high_vs_medium_nc | 1.016 [0.974–1.060] | p = 0.46 |
| logit_low_vs_medium_nc | 0.954 [0.894–1.017] | p = 0.15 |

*What the data cannot say:* Copyability is a judgement made by the AI part taxonomy (with a written reason for every family), not a measured market fact. We cannot see which competitor won or whether it sold a copied part. The compressor families are only sold in the Compressor product line, so 'compressor parts' and 'compressor business' cannot be separated.

*Action:* Stop treating wear parts as a lost cause; put the effort into the Compressor line (H11) where the real gap is.

### H6 · Line-Item Complexity — Confirmed

*Belief:* Complex quotes are harder to win. *Claim tested:* Quotes with more part lines are won less often.

*Grain:* clean_quotes (decided). Complexity is a property of the quote; charges (freight, handling, documents) are not counted as lines. *Population:* 13,262 decided quotes.

**Naive sales view — Number of part lines on the quote:** 11+ part lines 32.1% (n=1,130) vs 1 part line 43.9% (n=2,967); gap -11.8 pp, p < 0.0001.

**Like-for-like — Like-for-like estimate: same value, price, product line and account, different line count:** Like for like: every quote with 13 part lines 34.5% (n=1,130) vs Like for like: every quote with 1 part line 45.2% (n=2,967); gap -10.6 pp.
Method: Quote-level logistic regression with log2(part lines), log2(total value), same-part price premium, product line, account tier and sales office. Adjusted rates = average predicted win probability with every quote set to 1 line vs the median of the 11+ group.

| Bucket | n | Rate |
|---|---:|---:|
| Value group 1 · 1 line | 1,808 | 45.0% |
| Value group 2 · 1 line | 662 | 43.5% |
| Value group 3 · 1 line | 302 | 41.1% |
| Value group 4 · 1 line | 132 | 42.4% |
| Value group 5 · 1 line | 63 | 33.3% |
| Value group 4 · 11+ lines | 206 | 35.4% |
| Value group 5 · 11+ lines | 907 | 31.3% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_log2_lines_raw | 0.894 [0.869–0.921] | p < 0.0001 |
| logit_log2_lines_controlled | 0.882 [0.843–0.921] | p < 0.0001 |

*What the data cannot say:* Line count is a proxy for complexity; we do not know how many lines the customer compared item by item. Won quotes are often only partly ordered (see Data Trust: partial wins), so 'won' does not mean every line converted. The data never tested a remedy: whether a named owner or a follow-up call helps is a trial to run, not a finding.

*Action:* Quotes with 11+ part lines get a named owner and a follow-up call within a week. Run it as a one-office trial for a quarter and compare.

### H7 · Shipboard Portfolio Coverage — Cannot test

*Belief:* We don't offer enough of the portfolio. *Claim tested:* Ships where we cover more of the installed equipment are won more often (customers want one supplier).

*Grain:* clean_quotes (decided) with ship equipment aggregated per IMO before joining. Portfolio coverage is a property of the ship; equipment counts are aggregated per imo_number first, so no quote is duplicated. *Population:* 13,262 decided quotes on 1,376 ships.

**Naive sales view — Ships with more MacGregor equipment types:** Ships with 3 MacGregor equipment types 33.9% (n=3,124) vs Ships with 2 types 42.2% (n=10,138); gap -8.3 pp, p < 0.0001.

**Like-for-like — Same comparison outside the Compressor product line:** 3 types (non-compressor quotes) 39.8% (n=920) vs 2 types (non-compressor quotes) 43.0% (n=9,360); gap -3.2 pp.
Method: Every 3-type ship carries an air compressor, so 3-type ships attract compressor quotes. Re-tested outside GSD Compressors and in the quote-level logit with product line and other controls.

| Bucket | n | Rate |
|---|---:|---:|
| 2 types | 9,360 | 43.0% |
| 3 types | 920 | 39.8% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_eq3_raw | 0.703 [0.646–0.765] | p < 0.0001 |
| logit_eq3_controlled | 0.898 [0.803–1.005] | p = 0.061 |

*What the data cannot say:* The belief is about what we offer the customer. The data only shows which MacGregor equipment is installed on the ship, not what we offered or what the customer asked for. installed_equipment lists only MacGregor equipment; we cannot see the rest of the ship or what other suppliers already serve it. Every ship has 2 or 3 types, so there is no 'one supplier for everything' group to compare against, and bundling was never tested.

*Action:* No change to how you quote. When customers ask for items we don't supply, note it on the quote so the next audit can test this.

### H8 · Total Quote Value (EUR Size Illusion) — Real gap, wrong cause

*Belief:* Large quotes have lower win probability. *Claim tested:* Larger quotes (by EUR value) have a lower win probability.

*Grain:* clean_quotes (decided). Quote value is the sum of all lines on the quote. *Population:* 13,262 decided quotes.

**Naive sales view — Total quote value in EUR:** Largest fifth of quotes (EUR) 34.9% (n=2,653) vs Smallest fifth (EUR) 44.5% (n=2,653); gap -9.6 pp, p < 0.0001.

**Like-for-like — Like-for-like estimate: same line count, price, product line and account, different value:** Like for like: every quote worth €23,289 40.6% (n=2,653) vs Like for like: every quote worth €572 39.8% (n=2,653); gap +0.8 pp.
Method: Bigger quotes usually have more lines. The logit includes log2(value) and log2(lines) together. Adjusted rates = average predicted win probability with every quote set to the median value of the smallest vs the largest fifth.

| Bucket | n | Rate |
|---|---:|---:|
| Q1 · €9 to €1,203 | 2,653 | 39.8% |
| Q2 · €1,203 to €3,272 | 2,652 | 40.1% |
| Q3 · €3,272 to €6,984 | 2,652 | 40.3% |
| Q4 · €6,984 to €14,723 | 2,652 | 40.4% |
| Q5 · €14,723 to €299,217 | 2,653 | 40.6% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_log2_value_raw | 0.931 [0.915–0.946] | p < 0.0001 |
| logit_log2_value_controlled | 1.007 [0.981–1.033] | p = 0.62 |

*What the data cannot say:* We cannot see whether large quotes were formally tendered; 'negotiated harder' is not recorded. Value and line count are strongly linked, so the data supports 'many lines' as the risk, not 'big euros'.

*Action:* Do not discount a quote because it is large; manage it by its number of lines (H6) and its price premium (H1).

### H9 · Account Tier & Repeat Relationship — Confirmed

*Belief:* Existing customer relationships increase win rate. *Claim tested:* Customers with a stronger relationship (more past wins, higher account tier) are won more often.

*Grain:* clean_quotes (decided). Account tier and earlier wins are properties of the customer at the time of the quote. *Population:* 13,262 decided quotes; earlier wins = won quotes of the same SAP customer created on an earlier day.

**Naive sales view — Key-account tier (today's classification):** Unclassified accounts 33.6% (n=4,507) vs A · Priority accounts 53.4% (n=1,144); gap -19.8 pp, p < 0.0001.

**Like-for-like — Like-for-like estimate: same price, size, product line, tier and office, different number of earlier wins:** Like for like: every quote to a first-time buyer 33.7% (n=699) vs Like for like: every quote to a customer with 31 earlier wins 42.4% (n=7,030); gap -8.7 pp.
Method: Quote-level logit with log(1 + earlier wins) added to price, size, product line, account tier and office. Rates = average predicted win probability with every quote set to 0 earlier wins vs the median of the 11+ group.

| Bucket | n | Rate |
|---|---:|---:|
| 0 earlier wins | 699 | 34.5% |
| 1–2 | 1,367 | 34.5% |
| 3–5 | 1,856 | 35.6% |
| 6–10 | 2,310 | 38.3% |
| 11+ | 7,030 | 43.8% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_prior_wins | 1.119 [1.087–1.152] | p < 0.0001 |

*What the data cannot say:* The account classification is today's; we do not know each customer's tier on the day of each quote. Earlier wins only count quotes in this extract (from 2023); older history is invisible. Part of this runs the other way: customers become Priority accounts and pile up wins because they buy from us.

*Action:* Make it easier for new customers to start buying: quote unclassified customers at the part's usual price, not above it. Today they are quoted 3.8% above it on average, Priority accounts 0.9% below.

### H10 · Salesperson & Team Performance — Cannot test

*Belief:* Some salespeople perform differently. *Claim tested:* Win rates depend on who handles the quote.

*Grain:* clean_quotes (decided); sales_group = most frequent group on the quote's lines. There is no salesperson field. sales_group is the closest proxy, but it changes between lines on many quotes. *Population:* 13,262 decided quotes across 16 sales groups.

**Naive sales view — Sales team win rates (lowest vs highest):** Lowest-scoring team 29.8% (n=215) vs Highest-scoring team 43.7% (n=563); gap -13.9 pp, p = 0.0004.

**Like-for-like — Like-for-like estimate: same two teams, same price, size, product line, account and office:** Like for like: lowest-scoring team 35.5% (n=215) vs Like for like: highest-scoring team 43.2% (n=563); gap -7.7 pp.
Method: Likelihood-ratio test: quote-level logit with office (plant) vs with sales group in its place (each group belongs to one office, so this tests the extra team-within-office variation). Rates = average predicted win probability with every quote assigned to the team.

| Bucket | n | Rate |
|---|---:|---:|
| M01-A | 3,754 | 41.6% |
| M01-B | 2,539 | 40.2% |
| M02-A | 904 | 40.5% |
| M02-B | 628 | 37.1% |
| M03-A | 532 | 43.2% |
| M03-B | 343 | 43.4% |
| M04-A | 585 | 39.3% |
| M04-B | 391 | 35.3% |
| M05-A | 245 | 41.6% |
| M05-B | 190 | 35.3% |

*What the data cannot say:* The export has no salesperson ID, so individual performance cannot be measured at all. The sales team changes between lines on 71% of quotes, so it does not identify one owner per quote. Key account managers differ because each one owns different customers, not because of how they quote.

*Action:* Do not use team or KAM win rates from this report in performance reviews. Ask Sales Ops to add the quote owner to the export.

### H11 · Compressor Product-Line Gap — Confirmed

*Belief:* We are structurally uncompetitive on certain products. *Claim tested:* One product line loses no matter what we do.

*Grain:* clean_quotes (decided) and clean_part_lines. Product line (service_package) is set per quote; line-level rates are shown as a cross-check. *Population:* 13,262 decided quotes; 60,683 decided part lines.

**Naive sales view — Compressors vs every other product line (quote level):** GSD Compressors 31.7% (n=2,982) vs All other product lines 42.7% (n=10,280); gap -11.0 pp, p < 0.0001.

**Like-for-like — Like-for-like estimate: same price, size, account and office, different product line:** Like for like: every quote as a Compressor quote 31.8% (n=2,982) vs Like for like: every quote as a standard Spare Parts quote 42.5% (n=5,080); gap -10.7 pp.
Method: Compressor coefficient in the quote-level logit (reference: GSD Spare Parts). Rates = average predicted win probability with every quote assigned to the product line. Compressor parts are not priced higher than other parts, so price does not explain the gap.

| Bucket | n | Rate |
|---|---:|---:|
| GSD Spare Parts | 22,941 | 35.8% |
| GSD Spare Parts Express | 12,168 | 36.6% |
| GSD Service Package | 11,891 | 35.1% |
| GSD Compressors | 13,683 | 26.8% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_compressors_vs_spare_parts | 0.620 [0.560–0.685] | p < 0.0001 |

*What the data cannot say:* The data shows that Compressors lose more, not why: competitor strength, part quality or customer base are not recorded. Compressor parts are only sold in this product line, so 'compressor parts' and 'compressor business' are the same group.

*Action:* Do not cut compressor prices across the board. Send last quarter's lost compressor quotes to the Compressor product line manager, and ask office M08, where the gap is smallest, what it does differently.

### H12 · Compounding Risk Factors — Confirmed

*Belief:* Combinations of factors drive losses. *Claim tested:* Losses come from combinations of factors that make each other worse.

*Grain:* clean_quotes (decided, with request date, migration batch excluded). All three factors (speed, price, line count) are quote properties; speed is only known where the request date was logged. *Population:* 5,662 of 13,262 decided quotes (42.7%): those with a logged request date, excluding the 2025-09-12 migration batch.

**Naive sales view — All three risks vs none of them:** Late + a line 10%+ above usual price + 11+ lines 19.7% (n=71) vs None of the three 46.5% (n=2,521); gap -26.7 pp, p < 0.0001.

**Like-for-like — Like-for-like estimate: same product line, account and office:** Like for like: all three risks 21.2% (n=71) vs Like for like: none of the three 46.5% (n=2,521); gap -25.2 pp.
Method: Additive logit (late, priced 10%+ above usual on at least one line, 11+ part lines, plus product line, account tier, office). Rates switch all three risks on vs off for every quote. A full three-way interaction model is compared with the additive one by likelihood-ratio test on the 4 interaction terms.

| Bucket | n | Rate |
|---|---:|---:|
| on time + usual price + up to 10 lines | 2,521 | 46.5% |
| on time + usual price + 11+ lines | 191 | 40.3% |
| late + usual price + up to 10 lines | 1,331 | 39.1% |
| on time + 10%+ above usual price + up to 10 lines | 845 | 33.9% |
| late + 10%+ above usual price + up to 10 lines | 472 | 29.0% |
| late + usual price + 11+ lines | 120 | 28.3% |
| on time + 10%+ above usual price + 11+ lines | 111 | 27.9% |
| late + 10%+ above usual price + 11+ lines | 71 | 19.7% |

*What the data cannot say:* Speed is only known for 5,662 of 13,262 decided quotes (42.7%), those with a logged request date; the 2025-09-12 migration batch is left out because its dates are fake. The three cut-offs (3 days, 10% above usual price, 11 lines) are simple rules of thumb, not optimised thresholds.

*Action:* A quote that is late (over 3 days), has a line 10%+ above its usual price, or has 11+ part lines gets a second look; two of the three means the office manager signs it off.

### H13 · Service Package Structure — Real gap, wrong cause

*Belief:* Service package type changes the outcome. *Claim tested:* How the offer is packaged (spare parts, express, service package) changes the outcome.

*Grain:* clean_quotes (decided). The package is set per quote. *Population:* 13,262 decided quotes.

**Naive sales view — Spread across all four packages:** GSD Compressors 31.7% (n=2,982) vs Best package (GSD Spare Parts Express) 43.2% (n=2,613); gap -11.5 pp, p < 0.0001.

**Like-for-like — Spread across the three packages other than Compressors:** Lowest of the other three (GSD Spare Parts) 42.5% (n=5,080) vs Highest of the other three (GSD Spare Parts Express) 43.2% (n=2,613); gap -0.7 pp.
Method: Chi-square across the three non-compressor packages (the p-value shown); the two-proportion z-test of lowest vs highest is kept in the statistics. Package terms in the quote-level logit (reference GSD Spare Parts) as a cross-check.

| Bucket | n | Rate |
|---|---:|---:|
| GSD Spare Parts | 5,080 | 42.5% |
| GSD Spare Parts Express | 2,613 | 43.2% |
| GSD Service Package | 2,587 | 42.7% |

*What the data cannot say:* Package is not assigned at random: the office and the customer's request decide it, so this is not an A/B test of packaging.

*Action:* Keep offering whichever package the customer asks for; changing the package will not change the win rate. Compressors are handled under H11.

### H14 · Stock Availability (Stocked vs Bought-In) — Cannot test

*Belief:* Bought-in items lose more than stocked items. *Claim tested:* Parts we must buy in (not stocked) lose more than stocked parts.

*Grain:* clean_part_lines (decided) joined to stock on material_number + plant. Stock is held per part and sales office; charges are excluded from the join. *Population:* 60,683 decided part lines.

**Naive sales view — Stock status today (snapshot):** Not in stock table (bought-in) 32.3% (n=11,335) vs In stock (qty > 0) 34.7% (n=32,548); gap -2.5 pp, p < 0.0001.

**Like-for-like — Same comparison outside Compressors:** Not in stock table (non-compressor) 34.0% (n=8,832) vs In stock (non-compressor) 36.9% (n=25,140); gap -2.8 pp.
Method: Line-level logit with stock status, same-part price premium, product line and office (quote-clustered errors).

| Bucket | n | Rate |
|---|---:|---:|
| In stock (qty > 0) | 25,140 | 36.9% |
| Listed, zero stock | 13,028 | 35.1% |
| Not in stock table | 8,832 | 34.0% |

| Model term | Odds ratio [95% CI] | p |
|---|---:|---|
| logit_not_in_table_vs_in_stock | 0.890 [0.849–0.932] | p < 0.0001 |

*What the data cannot say:* stock.csv is a single snapshot from 2026-11-15, taken after every quote was decided. It shows stock today, not stock on the day we quoted. Winning an order can itself empty or refill the shelf, so the direction of cause is unclear.

*Action:* Ask Sales Ops for a monthly stock snapshot per part and office. Nothing changes in quoting yet.

### H15 · Delivery Lead Time — Cannot test

*Belief:* Long delivery times lose quotes. *Claim tested:* Long delivery times lose quotes.

*Grain:* Not testable directly: no quoted lead-time column. Proxies at quote and line level.. The export has no promised delivery date or lead time on the quote. *Population:* 7,927 Closed Lost quotes; 38,135 part lines on them.

**Naive sales view — How often 'delivery' is given as the loss reason:** Lost quotes with Salesforce reason 'Delivery time or location' 9.0% (n=713) vs Lost part lines with SAP code 'Y2 Delivery time too long' 13.4% (n=5,092).

**Like-for-like — Indirect proxy: does the express product line win more?:** GSD Spare Parts Express 43.2% (n=2,613) vs GSD Spare Parts (standard) 42.5% (n=5,080); gap +0.7 pp.
Method: Spare Parts Express promises faster delivery than standard Spare Parts; if speed of delivery decided outcomes, Express should win clearly more.

| Bucket | n | Rate |
|---|---:|---:|
| (no code) | 19,071 | 50.0% |
| Y1 Price too high | 7,549 | 19.8% |
| Y2 Delivery time too long | 5,092 | 13.4% |
| Y9 Validity expired | 3,932 | 10.3% |
| Y8 Lost to competitor | 2,491 | 6.5% |

*What the data cannot say:* No quoted lead time or promised delivery date exists in the export, so delivery speed cannot be linked to outcomes. Loss reasons are picked by the salesperson after the fact, so they record what the salesperson believes, not what the customer said; half of them are blank or 'not defined'.

*Action:* From Monday, write the promised delivery date on every quote, and ask Sales Ops to include it in the export.

### H16 · Abandoned Projects in the 'Lost' Pile — Partly confirmed

*Belief:* Many 'lost' quotes are abandoned projects. *Claim tested:* A large part of what is recorded as 'lost' was never a real purchase decision.

*Grain:* clean_quotes (all 15,000). Status and loss reason are quote-level fields. *Population:* 15,000 quotes: 5,335 won, 7,927 Closed Lost, 1,411 abandoned, 327 open.

**Naive sales view — Closed quotes that never reached a decision:** Abandoned (Inactive, closed Quote Follow-up, Cancelled) 15.1% (n=1,411) vs Closed Lost that are Expired or Budget quotes 22.7% (n=1,802).

**Like-for-like — Closed Lost quotes with no usable reason:** No reason defined (blank or 'not defined') 49.6% (n=3,929) vs Expired 16.0% (n=1,267).
Method: Descriptive: Salesforce loss_reason on Closed Lost quotes.

| Bucket | n | Rate |
|---|---:|---:|
| Reason not defined in Salesforce | 2,993 | 37.8% |
| Expired | 1,267 | 16.0% |
| (blank) | 936 | 11.8% |
| Price | 859 | 10.8% |
| Delivery time or location | 713 | 9.0% |
| Budget quote (no purchase made) | 535 | 6.8% |
| Time to quote | 347 | 4.4% |
| Other reason | 277 | 3.5% |

*What the data cannot say:* Whether an 'Expired' quote was a real purchase that went elsewhere or a price check cannot be told apart. Loss reasons are optional and filled in after the fact; half of Closed Lost quotes have none.

*Action:* Make the loss reason mandatory when closing a quote as Closed Lost, and close stale follow-ups as 'Inactive', not 'Closed Lost'.

## 5. Multivariate logistic regression (quote level)

`won ~ prem10 + log2_lines + log2_value + C(service_package, Treatment('GSD Spare Parts')) + C(account_tier, Treatment('C')) + C(plant)` — n = 13,262, pseudo-R² = 0.0385

| Term | Odds ratio [95% CI] | p |
|---|---:|---|
| Product line: GSD Compressors | 0.620 [0.560–0.685] | p < 0.0001 |
| Product line: GSD Service Package | 0.996 [0.903–1.098] | p = 0.93 |
| Product line: GSD Spare Parts Express | 1.031 [0.935–1.136] | p = 0.54 |
| Account tier: A | 1.578 [1.379–1.805] | p < 0.0001 |
| Account tier: B | 1.228 [1.102–1.368] | p = 0.0002 |
| Account tier: D | 0.715 [0.614–0.833] | p < 0.0001 |
| Account tier: Unclassified | 0.794 [0.725–0.869] | p < 0.0001 |
| Sales office: M02 | 0.984 [0.874–1.109] | p = 0.80 |
| Sales office: M03 | 1.042 [0.899–1.208] | p = 0.58 |
| Sales office: M04 | 0.839 [0.727–0.968] | p = 0.016 |
| Sales office: M05 | 0.985 [0.803–1.209] | p = 0.89 |
| Sales office: M06 | 0.979 [0.865–1.107] | p = 0.73 |
| Sales office: M07 | 0.845 [0.660–1.082] | p = 0.18 |
| Sales office: M08 | 0.924 [0.817–1.046] | p = 0.21 |
| Same-part price premium (+10 pts vs part median) | 0.746 [0.720–0.772] | p < 0.0001 |
| Part lines on quote (per doubling) | 0.882 [0.843–0.921] | p < 0.0001 |
| Total quote value EUR (per doubling) | 1.007 [0.981–1.033] | p = 0.62 |

Turnaround model (n = 5,662): Request-to-quote turnaround (per extra day) OR 0.925 (p < 0.0001); Same-part price premium (+10 pts vs part median) OR 0.740 (p < 0.0001); Part lines on quote (per doubling) OR 0.878 (p = 0.0002); Total quote value EUR (per doubling) OR 1.017 (p = 0.41)

### Likelihood-ratio tests

| Test | LR | df | p |
|---|---:|---:|---|
| sales_group | 9.77 | 8 | p = 0.28 |
| key_account_manager | 28.36 | 10 | p = 0.002 |
| total_value | 0.24 | 1 | p = 0.62 |
| h12_interactions | 1.26 | 4 | p = 0.87 |

## 6. Confounders that explain the myths

- **GSD Compressors** is the single biggest confounder: it explains the 'uncompetitive part categories' (H5), the 'portfolio coverage' gap (H7: every 3-equipment-type ship carries an air compressor) and the packaging spread (H13).
- **Line count** explains the 'large quotes lose' belief (H8): value has no effect once the number of part lines is in the model.
- **Account type and price** overlap: unclassified customers are quoted above the same-part median (H1/H9), so part of the tier gap is a price gap.

## 7. What the data cannot say (overall)

- No competitor prices, no competitor identity, no quoted lead time, no salesperson ID.
- Stock is a single snapshot taken after every quote was decided (look-ahead bias).
- Loss reasons are chosen after the fact by the salesperson and are blank or undefined for about half of Closed Lost quotes.
- All results are associations in observational data; none is a controlled experiment.
