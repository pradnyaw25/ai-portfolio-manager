# Launch notes for piece 1 (not part of the article)

Companion to `01-i-scored-959-llm-stock-predictions.md`. Files with `launch-notes` in
the name are never rendered to the site.

- **HN title:** *I scored 959 LLM stock predictions. Every story I told along the way died*
- **First comment, paraphrased:** paper trading; the artifact is the per-model calibration
  curve and the constant-call baseline, not the returns. Two findings I nearly published
  (N=177 "it spots laggards", N=483 "the upgrade made calibration worse") were both gone by
  the next batch of data. Honest confound: the two models ran in sequence, so the fund now
  runs several models on the same prompt on the same day and publishes one curve each.
- **X thread opener:** the SNDK receipt (81% confident, wrong by 44 points), then the
  terra middle-bucket flip (39.8% on 103 calls -> 60.5% on 195, same model, same prompt),
  then the link. One cashtag per tweet.
- **Do not** quote the 80-90% bucket alone (n=25), the 7,300-char decision page as typical,
  the hit rate without the constant call, or November's +4.7 as a trend (December is already back below the constant call).
- **Re-pull every table on publish day** (`public/predictions.json`); open calls resolve
  daily and the November row in particular will move.
