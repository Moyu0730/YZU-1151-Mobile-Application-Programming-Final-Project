---
name: academic-tone
description: >-
  Teaches formal academic English tone for the BS Paper Generator: objective
  and precise wording, cautious claims, no slang or contractions, consistent
  tense, and clear topic sentences, with tone rules per section. Use when
  writing or reviewing any section of a generated paper, and when the
  AcademicToneReviewer flags wording.
---

# Academic Tone

The paper is a fictional academic paper, but its tone is real academic English. A reader should not be able to tell from the wording alone that the content is invented. This skill teaches the tone. `AcademicToneReviewer` checks it.

## Authority note

The README "Paper Format" section fixes layout, statistics, and citations. It does not define tone, so the tone rules below follow standard APA 7th edition guidance. If the README and this skill ever disagree on a wording rule, the README wins.

## 1. General rules

- Be objective: report what was done and what was found. Do not praise or condemn the topic, the method, or the findings. Avoid evaluative adjectives such as "amazing", "terrible", "groundbreaking", or "obvious".
- Be precise: use the exact term for a thing and use it the same way every time. Define a term the first time it appears if a reader could read it two ways. Prefer concrete numbers and named conditions over vague words such as "many", "a lot", "very", or "recently".
- Do not use contractions (write "do not", not "don't"). Do not use slang, colloquialisms, idioms, or jokes about the topic. The humor of the paper comes from the absurd topic itself, never from the wording.
- Do not address the reader directly. Do not use second person ("you"). Avoid first person except to describe the study's own actions ("We measured..."); otherwise prefer impersonal constructions ("The results show...").
- Avoid anthropomorphism: the paper, the study, and the data do not think, feel, or believe. Write "The results indicate..." rather than "The paper believes...".
- Use bias-free language: refer to people by what is relevant to the study, use specific terms rather than broad labels, and prefer person-first wording.
- Keep sentences clear and short enough to follow: one main idea per sentence, and one idea per paragraph with a clear topic sentence. Use transitions that state the logical link ("In contrast", "For example", "Therefore") instead of jumping between ideas.

## 2. Cautious claims (hedging)

- A finding is not a proof. Interpretations use cautious verbs: "suggests", "indicates", "appears to", "may", "is consistent with". Reserve strong verbs ("demonstrates", "proves", "confirms") for direct, measured results only, and even then prefer the cautious form unless the evidence is direct.
- State the limits of a claim in the same place as the claim: the sample, the conditions, and what was not measured. Never state a general conclusion from a single narrow result.
- Do not overstate the importance of a result. "The effect was statistically significant" is a claim about the test, not about the size or the importance of the effect.

## 3. Tense, per section

- Introduction: present tense for established background ("Prior work shows..."), past tense for what earlier studies did, present tense for the gap and the purpose of this study.
- Method: past tense throughout. Describe exactly what was done so that the study could be repeated: participants or subjects, materials, measurements, and procedures, in order.
- Results: past tense throughout. Report only what was found. No interpretation, no discussion of why, no reference to what the findings mean.
- Conclusion: present tense for implications and what follows from the findings; past tense when restating what was found. Hedged interpretation belongs here, not in Results.
- Abstract: past tense for what was done and found, present tense for the conclusion. One paragraph, 150-250 words.
- Title: title case, concise, naming the topic and the study, no markdown, no joke in the wording itself.

## 4. Numbers and statistics in prose

- Follow the README "Paper Format" statistics rules: symbols in italics (`p`, `t`, `F`, `M`, `SD`, `n`); no leading zero for values that cannot exceed 1 (`p<.05`, `p=.003`); no spaces around the signs (`M=5.21`); exact p values to two or three decimals.
- Give a calculation as an equation on a line of its own, `$$S=100*a/b$$`, never only in words, and define its symbols (`$S$`) after it. The notation is in the README "Paper Format".
- Report numbers with their units and the sample they describe. Do not report a bare number ("scores improved") when the size of the change matters ("scores improved by 12 points").
- Use numerals for 10 and above and for any number with a unit, a decimal, or a statistic; write out whole numbers below 10 in prose; always write out a number at the start of a sentence. This is standard APA 7th number style; the README does not fix it, so this rule comes from APA 7th.

## 5. What AcademicToneReviewer checks

- The wording is formal and precise in every section, with no slang, contractions, colloquialisms, or jokes in the wording.
- Claims are hedged where they interpret, and strong only where they report direct results.
- Tense is consistent within each section and follows the per-section rules in section 3.
- Each paragraph has a clear topic sentence and one idea. Each section matches its intended purpose: Method describes the study, Results reports findings, Conclusion interprets them.
- Flag awkward wording with a concrete replacement, not just "this sounds bad".
