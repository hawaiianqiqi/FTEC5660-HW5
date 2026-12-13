# Reflection: guidelines for human-AI collaboration

*Individual reflection for FTEC5660 Homework 5.*

## What this homework taught me about working with an agent

I built a loop that lets an analyst agent learn an unwritten house style from
being corrected. Building it changed how I think about my own work with AI,
because the hardest part of the assignment was never the model. The model
answered 62% of the questions out of the box and 100% at the end, and I never
wrote a single rule about percentages or growth rates. What I actually wrote
was the **setup for learning**: which mistakes to show, what counts as better,
when to stop, and how the answer gets checked.

Three things surprised me.

**The agent learned faster from the *shape* of the errors than from the
instructions I gave it.** My first version of the optimizer prompt showed ten
mistakes. Ten mistakes of the same kind produced a rule about that kind and
nothing else. Showing at most two mistakes per kind, and adding the desk's
number next to the analyst's number, changed everything: the model could
compare 150.18 with 58.17 and recognise a square root rather than guess at a
definition. The lesson transfers to me: when I ask a person or an AI for help,
the useful input is a **small, contrasted sample with the ground truth beside
it**, not a long description of what I want.

**"Better" is a decision, and it is mine.** A rewrite that gains one question
out of a hundred is indistinguishable from luck, so I required a full point of
improvement before keeping anything, and I refused to let the optimizer touch
rounding. Those two choices are not technical. They encode a judgement about
how much evidence I want before I change my mind — and they cost me nothing,
while a careless keep rule would have cost 30 points on the check set in the
course's own experiments.

**A metric can be satisfied and still be wrong.** My loop reached 100% on
`check.json` and 100% on `test.json`, which sounds like proof and is not: both
files share a desk, a question generator and a style. I found two soft spots by
reading my own instructions rather than the score — a sign rule that trusts the
word "decrease" in the question, and a share-level formula that no mistake ever
tested. The score could not see either. Someone had to read the artifact.

## My guidelines

1. **Write the objective down before you delegate.** The agent optimises what
   you measure. "Reproduce the desk's number within 0.5%, do not round" is a
   usable objective; "be a good analyst" is not. Ambiguity in the objective
   always comes back as confident, well-formatted work on the wrong target.

2. **Design the feedback, not just the prompt.** Show few, varied, contrasted
   examples with the ground truth attached. Ten examples of one kind teach one
   rule; six kinds with two each teach a system. This is true for a model and
   for a new colleague.

3. **Keep a margin, and keep a version history.** Never accept a change on a
   single good result, and never overwrite the version that worked. Both are
   cheap; both are the difference between iterating and drifting.

4. **Verify the arithmetic, not the prose.** Ask for the computation, then
   compute it yourself. An agent that writes the right formula and slips on the
   division is easy to fix; one that writes a beautiful paragraph is not.

5. **Read the artifact, not only the score.** Scores are aggregates over the
   distribution you tested. Before trusting one, I now ask: what did this
   metric never see? Then I read a handful of outputs by hand.

6. **Keep the judgement where it is expensive to be wrong.** The agent may
   choose the formula; I choose the tolerance, the keep rule and the stopping
   point. Delegation should move *labour*, not *accountability* — the moment I
   cannot explain why my system's answer is right, I have not delegated work,
   I have outsourced judgement.

7. **Stay the one who can still do it without the tool.** I let the model infer
   the six formulas, but I checked each one against the tables myself, and I
   could have derived them from the mistakes if it had failed. That is the test
   I want to keep applying: use the agent to go faster, not to become unable to
   go alone. Otherwise the tool expands my output while shrinking me.

## On partnership

The best version of this collaboration is not "AI does the work" or "human
checks the work". It is a loop with different jobs at each end: the human
decides what matters and what counts as evidence, the agent searches the space
of ways to get there far faster than I can, and the human reads the result back
into judgement. In this homework the loop converged in two rounds; a
collaboration with a person converges the same way — propose, show the
mistakes, correct the rule, keep what survives a test. What makes it a
partnership rather than a service is that both sides are allowed to be wrong
out loud, and neither side hides the mistake.
