# How the analysis works

## Conclusion

**Stopped on 27 December 2026.** Three ways of ranking and one extra check did not produce a list of gaps worth acting on, for about $2.60 in model calls, including the bridge experiment.

- **Similar is not the same.** Vector distance groups statements that share a theme, not a problem.
- **The judge does not filter.** It passed 19 of the 20 most specific groups.
- **The last check failed.** The judge was asked whether at least 3 papers of a group state the same problem. The pass rule was set before the run: keep at least 4 of the 6 groups worth reading, and at most 5 of the 14 others. It kept 1 of the 6 and 1 of the 14. Six calls failed, two of them on groups worth reading, so 3 of 6 was the best possible result. An AI assistant chose the 6 groups, not a domain expert.

The comparison with limitations picked at random was never run, so the idea is not disproven. The [bridge experiment](experiments/cross-domain-bridges.md) is separate and still waits for its ratings.

## Overview

The analysis looks for limitations that several papers state and that no paper seems to have solved. It runs in [`analyze.py`](../src/radar/analyze.py), after [`process.py`](../src/radar/process.py) has extracted the problem, claims and limitations of each item.

```mermaid
flowchart TD
  all[Limitations from the last 180 days] --> filter{Real open problem,<br/>or limit of one study?}
  filter -->|limit of one study| out[Dropped]
  filter -->|open problem| group[Group similar limitations<br/>no model, vector distance only]
  group -->|stated by 3 items or more| first{Judge, 1st pass<br/>Do the closest claims<br/>in our index solve it?}
  group -->|fewer than 3| out
  first -->|solved or vague| out
  first -->|open or partly| second{Judge, 2nd pass<br/>Do the closest arXiv<br/>papers solve it?}
  second -->|solved or vague| out
  second -->|open or partly| report[Report<br/>5 at most]
```

## Steps

1. **Filter.** Almost every paper says something like "we only tested two models". A small linear classifier drops these limits of a single study. It learned from 195 limitations labelled by the judge model, in [`filter_labels.json`](../tools/filter_labels.json), and is trained by [`train_filter.py`](../tools/train_filter.py).
2. **Group.** Each remaining limitation is compared with all the others. Two limitations count as the same when their cosine distance is at most `max_distance` (0.5). A group is kept when at least `min_items` (3) different items state it.
3. **Rank.** The most specific groups come first. The score, called separation, is how much closer the members of a group are to each other than to the 20 closest statements of other items. Vague statements are close to everything, so their groups score near 0. The first 20 groups are judged.
4. **First pass.** The judge receives the limitation and the 10 closest claims in our index, published since the limitation first appeared. It answers "open", "partly", "solved" or "vague", and suggests search terms.
5. **Second pass.** Those terms are searched on the whole of arXiv. A paper matches when it contains every word of one term. The judge answers the same question with the 10 most relevant papers as evidence. If the search finds nothing, the first answer stands and the report says so.
6. **Report.** Of the groups that pass, the open ones come first, then the most specific. At most 5 are reported. Each entry has a research question, a status, the reason, the items that state the limitation and the closest prior work.

For example, these three made-up statements would form one group:

- "Agents invent results when a tool fails."
- "Tool errors are rarely noticed by agents."
- "Silent API failures mislead the agent."

## Checking the method on the past

With a `cutoff` date, the analysis ignores everything published later, including in the arXiv search. This makes it possible to compare its report with what happened next.

### October 2026 results

Both runs used the same 1,031 items, with a cutoff on 31 October.

| | First version | Second version |
|---|---|---|
| Limitations read | 3,606 | 3,606 |
| Kept by the filter | no filter | 1,008 |
| Recurring | 8 | 28 |
| Judged | 5 | 7, of which 2 too vague |
| Reported | 5 | 5, all "partly solved" |

**The first version failed.** Its five entries were variations of "our evaluation was limited". Limits of single studies hid the real problems, a distance of 0.35 grouped almost nothing, and searching arXiv for exact phrases returned no paper.

**The second version reports specific problems,** such as separating the effect of the model from the effect of the software around it, or proving that a repair fixed the cause of a failure. This is not independent proof: the settings were chosen on the same papers.

**The original pass criterion was a poor one.** The report was expected to list "agents fabricate answers when tools fail", addressed by [a paper in November](https://arxiv.org/abs/2611.28341). Neither version lists it. October papers mention it as the subject they study, not as a limitation, and [one of them](https://arxiv.org/abs/2610.08097) had already studied silent tool failures.

**A better test** is to load November and December, count how many October entries later papers address, and compare that with limitations picked at random. It has not been run.

### December 2026 results

Both runs used the same 2,561 items from October to December, with a cutoff on 27 December. The first is the second version above, unchanged. The other ranks by separation and judges 20 groups. It ran from a PC and is not deployed.

| | Ranked by size | Ranked by separation |
|---|---|---|
| Recurring | 131 | 131 |
| Judged | 6, of which 1 too vague | 20, of which 1 too vague |
| Reported | 5, of which 3 "open" | 5, all "open" |
| Items per reported group | 11 to 28 | 3 |
| Cost of the judge | $0.08 | $0.25 |

**Ranking by size fails on a larger archive.** Its five entries were variations of "agents do not check their work or gather enough evidence", and two of them shared most of their sources.

**Ranking by separation finds specific problems but does not report the best ones.** Verifiers that share the blind spots of the agents they check came 13th and 16th. Three of the five reported entries join weakly related statements into one long question.

**The judge hardly filters.** It passed 19 of the 20 groups. A question made of several unrelated conditions is almost always "open", because no paper answers all of it.

Louvain and Leiden communities on a nearest-neighbour graph were also tried. They removed the overlap between groups, but surfaced the same leads as ranking by separation alone, so they were not kept.

## Known limits

- **Leads, not proof.** The judge reads abstracts and short claims, not full papers. Check every entry by hand.
- **Small groups come first.** Ranking by separation favours groups of exactly 3 items.
- **The filter makes mistakes.** In cross-validation, 82% of the limitations it kept were real problems, and it kept 68% of the real problems. This is measured against the judge model's labels, not a person's.
- **Groups can overlap.** Two entries of the same report may describe nearly the same problem.
- **The cutoff does not cover what the models already know.** A judge trained on later papers could be influenced by them.
- **The settings were chosen on the papers used to test them.** The distance and the filter come from October 2026, and the ranking from October to December. They need checking on other months.
