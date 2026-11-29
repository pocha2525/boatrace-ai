# Combined forecast notifications (2026-11-28)

## Superseding user correction, 2026-11-29

Live delivery now uses `consensus-anchor-cover-v1`: one shared anchor satisfying the existing top-four, probability >=12% and EV >=1 conditions, plus one different, supported pick from the saved four rule picks, ordered by model probability. Cover need not meet the anchor's probability or EV floor and may be outside model top four. It must have positive finite model probability and odds. No anchor or no supported cover means skip. Exactly two picks are delivered. The title and body explicitly label 本命 and 押さえ and disclose the different criteria. This supersedes the interim two-individually-qualified requirement above.

Research `select()` and stored historical comparisons remain unchanged. Live CSV policy distinguishes the new rule; the durable daily notification key remains consensus-v1-YYYYMMDD and old/new receipts both consume the same slot. Today's already sent one-pick notice is not resent, supplemented, or rewritten. No new forecast is generated for the past Tokuyama race. No return improvement is claimed from this policy change.


2026-11-29 update (user instruction): the once-per-day cap is removed. Every race whose shared picks pass the rule is notified. The duplicate-prevention key is now per race: consensus-v1-YYYYMMDD-JJ-RR. A candidate skip notice that fails to send is not logged as final and is retried in the next cycle while at least two minutes remain; its HTTP status and error are recorded.
