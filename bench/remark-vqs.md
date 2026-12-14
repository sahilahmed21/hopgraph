# Judge agreement (re-mark with reversed prompt order)

Run vqs-test-1. 120 of 120 LLM-judged answers (20 per question type, seed 0) re-marked.

Agreement: 112/120 = 0.933. Flips: {"CORRECT->INCORRECT": 3, "INCORRECT->CORRECT": 5}.

Limit: both passes use the reader's own model family; this measures prompt-order stability, not bias against a second judge.
