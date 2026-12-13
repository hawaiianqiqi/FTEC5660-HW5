# Reflection

The first run of my loop scored 62% on `check.json`. I remember being relieved
that the starting point wasn't a disaster, and then sitting down to write better
instructions — which turned out to be the wrong instinct. The instructions were
never the problem. My first version of the mistake picker just took the first
eight wrong answers, and they were nearly all "change" questions, because that is
the order they come out of `learn.json`. A rewrite built from those would have
fixed "change" and nothing else, while the growth questions kept answering the
total instead of the rate per year. I had built a machine that only listened to
whatever I pointed it at, and I was pointing it at the wrong place.

The fix was almost embarrassingly small. Two mistakes per kind, and putting the
desk's number next to the analyst's number. The next rewrite moved check from 62%
to 91% in one round. What did the work was a
comparison I had not thought of: for L002 the analyst said +150.18% and the desk
said 58.1708, and 58.1708 is the square root of 2.5018, i.e. the compound annual
rate over two years. The model found that from two numbers. I did not write a
single rule about growth rates. That is the part of this homework I would tell
someone about.

Two things in the run annoy me more than they should. One, my first attempt died
in three and a half minutes on a wall of 429s and then a wall of 402s — I had set
16 parallel workers and never thought about the API's concurrency limit. It felt
like a stupid way to lose time, though the fix (eight requests in flight, retry
with backoff) is now the first thing I check when anything with an API
misbehaves. Two, in round 1 my analyst lost five test questions purely to a minus
sign: it answered -89.0 where the desk wanted 89.0 for "by how much did X
decrease". The round-2 rewrite patched that with a rule that reads the verb in
the question ("decrease" → earlier minus later). The rule is right on every
question in these files, and it still bothers me, because it trusts the wording
rather than the numbers. If a question says "decrease" and the row actually went
up, my analyst will be confidently wrong, and nothing in `learn.json` told the
loop what the desk does in that case.

The 100/100 on `test.json` is also worth less than it looks. `test.json` comes
from the same desk, the same question generator, the same style. My loop reached
100% on check in round 2 and stopped early; a private desk with a different
convention would still start at whatever plain instructions get there. And when I
read my own `best_instructions.txt` afterwards, I found a rule that no mistake
ever tested: "a share level is numerator over denominator times 100". There is no
share-level question in either file. The optimizer made it up, plausibly, and it
survived because nothing contradicted it. I kept it, but I know it is a guess. I
would not have found that, or the minus-sign rule, by looking at the score. I
found them by reading the artifact.

So, if I had to give someone my own guidelines, these are the ones I would
actually follow, roughly in the order I learned them.

**Put a number on what you want before you delegate.** Not "answer like the desk"
but "reproduce the desk's number within 0.5%, never round". Every time I left the
target vague, I got well-formatted work aimed at the wrong thing.

**Show it mistakes, not instructions.** A few, of different kinds, with the right
answer sitting next to the wrong one. That is how I would onboard a person too,
and I had never thought of it that way until I watched the optimizer do it.

**Don't change anything on one good result.** I set the keep rule at one full
point out of a hundred questions, and I threw away a rewrite that scored exactly
the same as the current one. That felt wasteful at the time. It is cheaper than
drifting.

**Make it show the arithmetic.** I ask for the formula and then compute it myself
with `calc()`. An agent that writes the right formula and slips on the division
is easy to repair; one that writes a confident sentence is not.

**Read a few outputs by hand, not just the score.** The score is an average over
the questions I happened to test, and it cannot see the rule that was never
tested.

**Keep the decisions that are expensive to be wrong about.** Which mistakes to
show, how much improvement counts, when to stop: those stay with me. I let the
model choose the formula; I choose what "better" means. The moment I can't
explain why my system's answer is right, I have stopped delegating the work and
started outsourcing the judgement.

And one more, the one I keep coming back to: stay able to do it without the tool.
I could have worked those six formulas out from the mistakes myself, and I
checked each one against the tables before I believed the loop. If all I had was
the score, I would have shipped a rule set I couldn't defend. Using the agent to
go faster is fine. Using it until I can't go alone is the quiet failure, because
from the outside it looks exactly like progress.
