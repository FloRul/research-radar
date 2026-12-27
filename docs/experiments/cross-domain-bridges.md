# Experiment: bridges between domains

Status: **being rated**. The decision rules below were written on 27 December 2026, before any result.

## Question

Does searching other fields for a solution give better ideas than picking papers from those fields at random?

A **bridge** connects a limitation of AI agents to a mechanism that another field already uses for a similar problem.

## Why a random control

Finding analogies with language models is not new, and the benefit of the search itself is uncertain:

- [Cross-Pollination Retrieval](https://arxiv.org/pdf/2610.25678) uses a model to check whether a solution could transfer between fields.
- [Read, Grep, and Synthesize](https://arxiv.org/pdf/2605.11532) reports that cross-domain retrieval beat no retrieval on 30 problems, but only matched randomly chosen papers.
- [Towards a Science of AI Agent Reliability](https://arxiv.org/html/2602.16666) already takes its reliability metrics from safety-critical fields such as aviation and nuclear power.

These notes come from abstracts and search summaries. Read the papers before citing them elsewhere.

## Method

```mermaid
flowchart TD
  limits[5 limitations from the October analysis] --> neutral[Rewrite each one<br/>without AI vocabulary]
  neutral --> real[Real: search the 5 fields]
  neutral --> control[Control: random papers<br/>from the same 5 fields]
  real --> write1[Same model, same prompt]
  control --> write2[Same model, same prompt]
  write1 --> ten1[10 bridges]
  write2 --> ten2[10 bridges]
  ten1 --> shuffle[Shuffle and hide the labels]
  ten2 --> shuffle
  shuffle --> rate[A person rates each bridge]
  rate --> reveal[Reveal the labels and compare]
```

1. **Choose** 5 limitations found in the October papers, picked by hand from the groups.
2. **Rewrite** each one as a neutral problem. For example, "agents invent an answer when a tool fails" becomes "a decision-maker keeps acting with confidence after an information source silently fails".
3. **Find papers** in 5 fields: control engineering, distributed systems, human factors and aviation safety, economics, and medicine. Each limitation gets 2 papers from the search and 2 chosen at random. The papers come from OpenAlex, were published before 2023 and have at least 10 citations. The random papers come from the same two fields as the chosen ones, so that the field does not reveal the group.
4. **Write** the 20 bridges with [`bridge_experiment.py`](../../tools/bridge_experiment.py), with the same model and prompt, so that the style does not reveal the group.
5. **Rate** them, in two batches and in random order without knowing the group. The answer key stays closed until all 20 ratings are final.

Each bridge contains:

| Part | Content |
|---|---|
| Problem | The limitation and its neutral version |
| Mechanism | What the other field does about it, with the paper |
| Transfer | How it would apply to AI agents |
| Break point | Where the analogy stops working |
| Test | The smallest experiment that could prove it wrong |

## Ratings

| Rating | Meaning |
|---|---|
| Useful | Worth a day of work to test |
| Obvious | Correct, but already common practice for AI agents |
| Nonsense | The mechanism does not transfer |

## Decision rules

| Result | Decision |
|---|---|
| At least 5 of the 10 real bridges are useful, and at least twice as many as in the control | Continue: add the links between limitations and mechanisms to the index |
| More useful real bridges than in the control, but below that level | Improve the rewriting or the search, then test once more |
| No more than in the control | Drop this method |

## Limits

- With 20 bridges and one rater, only a large difference means anything. This is a cheap filter, not proof.
- The control is easy to beat: a random medical paper is often far from the problem. The first rule therefore also asks for 5 useful bridges.
- The model can write sensible general advice whatever the paper says. Raters should judge the idea that comes from the paper.
- A useful rating is an opinion. Only running the proposed test can show that a bridge works.
- A bridge may already exist in the literature. Search for prior work before testing one.

## Cost

Model calls: $0.48 for the first 8 bridges, including a trial and a failed run. The other 12 should cost about $0.15. It runs from a PC and adds nothing to the AWS infrastructure.

## Results

None yet. The rating sheets and answer key are not published while the test is blind.
