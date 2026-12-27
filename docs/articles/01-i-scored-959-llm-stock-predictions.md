---
title: I scored 959 LLM stock predictions. Every story I told along the way died.
description: Six months of dated, graded calls from an autonomous LLM fund. The model never separated from a constant answer, every confidence bucket was overconfident, and each flattering finding at a smaller N was gone by the next.
date: 2026-12-27
---

# I scored 959 LLM stock predictions. Every story I told along the way died.

*Six months of dated, graded calls, and the one claim that survived them.*

> Numbers are from `data/predictions.jsonl` as of 2026-12-24, scored by
> `src/scoring/prediction_scorer.py`. The live version of every table is on the
> [prediction accuracy page](../predictions.html), updated each trading day.

---

Every LLM application ships a confidence number. The model says "0.7" and the UI shows
a bar. Almost nobody checks whether 0.7 means anything.

I run a paper-trading fund where a language model makes the calls. Twice each trading
day it looks at 34 names and, for each one, says whether the stock will beat or lag the
S&P 500 over the next five days and over the next thirty, with a confidence. Every call
is written down with the date, the price at the time, and the model that made it. When
the window closes, a script grades it against what actually happened. Nothing is
edited. The whole thing publishes itself, right or wrong.

I have now graded 959 of those calls. Along the way I drafted this piece three times,
each time with a finding I liked. The first two findings did not survive the next
batch of data. This is the third draft, and it is mostly about that.

## The headline, at N=959

| | |
|---|---|
| Graded calls | 959 |
| Hit rate | 54.3% |
| Always say "lag the index" | 54.2% |
| Mean stated confidence | 62.9% |
| Brier score | 0.2542 |

The Brier score is the mean squared error between stated confidence and outcome. A
model that said "50%" to every question and was right half the time would score
exactly 0.25. This one scored 0.2542. **Six months of stated confidence carried no more
information than a shrug.**

The second row is the one I now consider mandatory next to any hit rate. Over the
whole period, 46% of the names beat the S&P and 54% lagged it. A model that said
"lag" to every question, without reading a headline, would have scored 54.2%. The
model that read all the headlines scored 54.3%. A tenth of a point on 959 calls is a
tie.

The calibration table says where the confidence goes wrong:

| stated confidence | n | actual hit rate | gap |
|---|---|---|---|
| 50 to 60% | 349 | 51.0% | −4.7 |
| 60 to 70% | 412 | 53.9% | −9.8 |
| 70 to 80% | 173 | 59.0% | −13.7 |
| 80 to 90% | 25 | 76.0% | −5.7 |

Every row is overconfident, and through the 70s the gap widens as the model gets
surer; the 80 to 90% row is 25 calls and gets its own paragraph below. The
calls it was most certain about did do better than the ones it shrugged at, which is
something. They just did not do as well as the number claimed.

That is the whole finding. The rest of this piece is about the two findings I nearly
published instead.

## Draft one, N=177: "It spots laggards"

In August, with 177 graded calls, I had a tidy paragraph. The model's "lag the index"
calls hit 67% and its "beat the index" calls hit 44%. The model is good at spotting
losers and bad at picking winners, the opposite of how a stock-picker markets itself.
I liked it a lot.

Here is what I had not checked. In July, **61% of the names in the universe lagged the
S&P**. The model mostly said "lag". A model that said "lag" every single time would
have hit 61.2% that month. The model hit 58.2%.

| gpt-4.1-mini, by month | n | model | always "lag" |
|---|---|---|---|
| July 2026 | 170 | 58.2% | 61.2% |
| August 2026 | 67 | 49.3% | 53.7% |

The laggard story was the July base rate wearing a trench coat. The direction
asymmetry is real in the data to this day (across all 959 calls, "lag" calls hit 57%
and "beat" calls 50%), but it is what you get when a model leans toward the majority
outcome in a market where most names lag. It is not skill. The predictions page now
prints the constant-call baseline next to the hit rate so I cannot make that mistake
in public again.

## Draft two, N=483: "I upgraded the model and the calibration got worse"

On 2026-08-08 I moved the fund from `gpt-4.1-mini` to `gpt-5.6-terra` for the
decision tier. I had a reason: I ran both through an eight-scenario eval with a fixed judge, and terra scored 4.08 and 4.21 out of 5 across two runs against mini's 3.79 and 3.71, at about eight times the cost per scenario. Better reasoning, on paper, for money I could afford. It was the responsible-looking choice.

By early October the new model had 239 graded calls, and they were bad. Terra had hit
46.4% against a constant call of 52.3%. Its Brier was 0.2815, worse than the cheap
model it replaced. Its 60 to 70% bucket, the single worst row in the dataset at the
time, had hit 37.4% on 91 calls. I had the title written: the newer, pricier,
better-reasoning model was wrong more often and more confidently. I had three
plausible mechanisms drafted. It was a good piece.

Then I kept grading. Terra now has 715 calls.

| gpt-5.6-terra | n | hit | always-majority call | Brier |
|---|---|---|---|---|
| through Sep 21 (the draft) | 273 | 47.3% | 52.4% | 0.2780 |
| Sep 22 onward | 442 | 57.9% | 55.9% | 0.2385 |
| all | 715 | 53.8% | 52.7% | 0.2536 |

Same model. Same prompt. Same pipeline. I checked the commit log between the two
windows for anything that could explain it: nothing touched the prompts, the agents or
the decision tier between September 10 and October 12 except the code that publishes
these very tables. The 60 to 70% bucket that hit 39.8% through September 21 hit 60.5%
after it, on nearly twice the calls. The 70 to 80% bucket went from 37.5% to 63.8%.

| gpt-5.6-terra, stated | through Sep 21 | after Sep 21 |
|---|---|---|
| 50 to 60% | 54.2% (n=144) | 47.3% (n=150) |
| 60 to 70% | 39.8% (n=103) | 60.5% (n=195) |
| 70 to 80% | 37.5% (n=24) | 63.8% (n=80) |
| 80 to 90% | n=2 | 94.1% (n=17) |

On the full 715 calls, terra's Brier is 0.2536 and mini's is 0.2550. They are the
same model as far as this scoreboard can tell. The upgrade did not make the
calibration worse. The upgrade happened to land in the model's worst six weeks, and
I nearly published the six weeks as the verdict.

By month, with the constant call beside each number:

| gpt-5.6-terra | n | model | always-majority | gap |
|---|---|---|---|---|
| August | 103 | 42.7% | 50.5% | −7.8 |
| September | 204 | 51.0% | 52.9% | −2.0 |
| October | 170 | 60.0% | 61.8% | −1.8 |
| November | 170 | 58.8% | 54.1% | **+4.7** |
| December (calls to Dec 16) | 68 | 51.5% | 52.9% | −1.5 |

November is the only month in which either model beat the constant call, and
December has so far gone back the other way. It is one month and 170 calls, so it
gets a row in this table and not a paragraph.

## What I think this means

A calibration curve is not a property of a model. It is a property of a model, a
market regime and a sample size, and at the sample sizes a single project can collect
in a few months, the last two dominate. The 91-call bucket that made terra look
reckless and the 195-call bucket that makes it look honest came from the same weights
and the same prompt, eight weeks apart.

Two things I now believe about scoring LLM confidence:

**The constant call is the only baseline that matters, and it moves.** "Always say
lag" was worth 61% in July, 52% in August and 62% in October. A hit rate that does not
print that number next to it is not a result. Mine did not, for two months.

**N=200 per bucket is where I stopped being fooled, and I am not sure it is enough.**
Both of my dead findings were built on buckets of 80 to 120 calls. The reversal on
terra's middle bucket was a swing of 21 points between two samples of 103 and 195. I
would not have believed that swing was noise if I had not watched it happen in my own
data.

## The receipts

Aggregates hide what a confidence looks like on the day. Three calls, all from the
newer model, all "lag the S&P over five days":

- **2026-08-10, SNDK, 81% confident.** Its first day and its most confident call of
  the summer. SNDK beat the index by 44 points that week.
- **2026-11-24, APLD, 76%.** Beat the index by 25 points.
- **2026-11-24, IREN, 80%.** Beat the index by 23 points.

And the other side, because the standing rule here is to publish the null result and
the flattering one with the same font size: the 25 calls made at 80% or higher have
hit 76.0%. Sixteen of the seventeen terra made since October were right, all of them
"lag" calls on five volatile names, eight of them on IREN. Twenty-five is not a
sample. It is a row to watch.

## Smaller things I found while doing this

**The two models have different confidence vocabularies.** Mini used 14 distinct
confidence values across 237 calls; 44% of them were exactly 0.6 or 0.7. Terra used
35 distinct values across 715 and its favourites were 0.56, 0.58, 0.55 and 0.57. Two
extra decimal places of apparent precision, and the second decimal carried no
information in either direction.

**The horizon did not matter much.** Five-day calls hit 54% and thirty-day calls hit
56%. The newer model's thirty-day calls ran four points ahead of its five-day ones, on
103 calls, which is not yet a finding.

**Check your buckets.** `int(0.7 / 0.1)` is 6, not 7, in floating point. Every call at
exactly 0.6 or 0.7, the cheap model's two favourite values, sat one row below where it
belonged on the public table for three months. The hit rate and Brier were unaffected.
The curve was mislabelled.

**Audit the sampler before the metric.** The first version of this system only
recorded a prediction when the fund actually bought something: about seven calls a
month, every one a name that had already cleared every risk gate. The sampler was
conditioned on the exact thing I was trying to measure. Now every researched name gets
a call every run, whether or not anything trades, with one open call per symbol and
horizon so the windows never overlap. That is the difference between 7 and 959.

## What I am not claiming

This is paper trading with simulated capital. The calls are directional, relative to
SPY, not return forecasts. Thirty-four names is a small universe. The two models ran
in sequence over different months, so every comparison between them is confounded by
regime, which is exactly why the fund is now set up to run several models on the same
prompt on the same day and publish one curve each. Only 13 of the 959 graded calls
became trades, so the "did the calls it acted on do better" curve has no sample and
does not appear here. The total estimated LLM spend for six months of this was
about $12 across 1,508 model calls from July to December, which says the models are cheap, not that the experiment is.

What I am claiming is narrower and, I think, holds: on 959 dated, graded calls, the
model's stated confidence was overconfident in every bucket, over the whole record it
tied a constant answer to within a tenth of a point and its best three-month stretch
beat one by two, and the two findings I would have led
with at N=177 and N=483 were both artifacts of the sample I happened to have. All of
it is on the predictions page, with per-model curves and the constant-call baseline,
and the raw JSONL is in the repository.

*Live scoreboard: [glasshousefund.com/predictions.html](../predictions.html) · Code
and data: [github.com/pradnyaw25/ai-portfolio-manager](https://github.com/pradnyaw25/ai-portfolio-manager)*
