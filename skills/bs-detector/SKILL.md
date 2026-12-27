---
name: bs-detector
description: >-
  Detects bad fabrication in a draft of the BS Paper Generator: unsupported
  claims, internal contradictions, statistics that do not add up, citations to
  real researchers or real journals, and anything that breaks the fictional
  frame. Use when reviewing a draft; it catches bad fabrication, not the
  fiction itself, which is the product.
---

# BS Detector

This paper is fictional by design. The topic is absurd, the prior work is invented, the data is invented, and every author and journal is fictional. That fiction is the product, not a defect. This skill catches the bad kind of fabrication: the kind that makes the paper inconsistent, unsupported, or accidentally real. `StrictReviewer` and `StatisticsReviewer` use it. Every writer should check their own section against it before handing the draft on.

## 1. What is NOT a problem

- The topic itself being absurd. An absurd topic is the assignment.
- Invented prior work, invented methods, invented data, invented results, invented authors, and invented journals. All of these are supposed to be invented.
- A fictional claim that is internally consistent, supported inside the paper by its own method and data, and clearly framed as part of the fictional study.

## 2. Unsupported claims

- A claim presented as a fact with nothing behind it: no citation, no method, and no data in the paper that could produce it.
- A citation that does not support the claim attached to it (the cited work says something else, or nothing about the claim).
- A claim in the abstract or conclusion that never appears in the body sections.
- A "finding" that the method described could not have measured.
- How to report it: quote the claim, say what support is missing, and say which section should carry it.

## 3. Internal contradictions

- Numbers that disagree between sections: a sample size, a mean, or a percentage that changes from Method to Results to Conclusion without explanation.
- The method says one thing and the results report another (different conditions, different measures, different participants).
- The outline and the written sections disagree about what the paper is about.
- A figure or table that does not match the text that refers to it (the text says "an increase" and the figure shows a decrease; the table total does not match the numbers in its rows).
- Two citations that describe the same fictional work differently (different authors, different years, different findings).
- How to report it: quote both sides, say which sections they are in, and say which one has to change.

## 4. Statistics that do not add up

- A p value that does not match the reported test (for example a large effect with a non-significant p, or a tiny sample with an impossibly small p).
- Percentages that do not sum to 100 where they must, or a mean outside the range of the reported data.
- A standard deviation that is impossible for the reported scale (for example larger than the whole range of possible scores).
- "p<.05" claimed without any statistical test reported.
- A score or statistic whose calculation is described only in words, or an equation with a symbol that is never defined. Lines between `$$` signs are printed as numbered equations.
- A result reported to more precision than the measurement allows (for example three decimals from a whole-number rating scale).
- Statistics formatting that breaks the README "Paper Format" rules: symbols not in italics (`p`, `t`, `F`, `M`, `SD`, `n`), a leading zero on a value that cannot exceed 1 (write `p<.05`, not `p<0.05`), spaces around the signs, or a p value given as an inequality when the exact value is known.
- How to report it: quote the numbers, show the arithmetic or the comparison, and say what a consistent version would look like.

## 5. Real researchers and real journals (forbidden)

- Every author and every journal in the paper must be fictional. The fake-author check blocks export when a real researcher's name appears.
- Flag any author name that matches a real researcher, any journal name that matches a real journal, and any citation that points to a real paper, a real DOI, or a real URL.
- Flag a reference entry whose journal, volume, or page range copies a real publication.
- Invented authors must not be thin disguises of real people (the same surname with one letter changed, a real researcher's name with a different first name).
- How to report it: quote the name, say who or what it matches in the real world, and require a replacement with a clearly fictional name.

## 6. Breaks in the fictional frame

- Anything that reveals the paper was generated: mentions of AI, language models, prompts, the system, the agent, or the generation process.
- Any claim about the real world presented as true (a real event, a real place, a real institution, a real statistic about the real world) outside the fictional study.
- A reference to the paper itself as fictional inside the paper text. The watermark in the header ("Generated by AI nonsense. The content is entirely fictional.") is the only place that says so; the body text never does.
- Tone that winks at the reader: jokes about the topic, asides, or wording that treats the study as a joke rather than a study. (The topic is absurd; the writing treats it seriously. See `academic-tone`.)
- How to report it: quote the line, say what frame it breaks, and say what to replace it with.

## 7. How to use this skill

- Writers: run this checklist on your own section before returning it. A section that passes this skill is still fiction; it is fiction that holds together.
- Reviewers: report each finding as one item: the quoted line, the rule it breaks, and the fix. Do not rewrite the section; the advisor sends it back (at most `MAX_RETRY` = 2 times for the whole paper) and the writer fixes it.
- Do not flag fiction itself. If the only objection to a passage is "this did not really happen", it is not a finding: the paper is fictional by design.
