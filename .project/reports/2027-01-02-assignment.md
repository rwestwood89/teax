# Exact extremes with unknown input pairing

The [study helper](../../packages/teax-simkit/simkit/study/assignment.py) takes one ordered list of values and the count each draw can accept from its beginning. Both directions produce a permutation. This lets an independent evaluator use the actual assigned values to verify the pass count.

Sort the draws by accepted count. Let draw i accept k of n ranked values, starting the indices at zero. The first i + 1 draws can collectively use at most k distinct acceptable values. Therefore at least i + 1 − k draws must fail. Among the last n − i draws at most n − k can fail, forcing at least k − i passes. Take the largest lower bound of each kind over all i.

For the largest pass count, shift the ranked values backward by the minimum required failures and wrap around. Every assignment that does not wrap is within its accepted prefix. For the smallest count, shift forward by the minimum required passes. Every assignment that does not wrap is outside its accepted prefix. This attains both bounds in linear space after sorting. No numerical solver is needed.

The tests enumerate all sorted prefix lists up to five draws and compare with every permutation. They also permute tied prices on 256 sets of four limits, exercise 20,000 reversed inputs and reject nonfinite or malformed inputs. All 688 tests passed. This is a Python analysis routine. It does not change sampling, study identities or saved results.
