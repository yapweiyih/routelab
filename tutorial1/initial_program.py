# initial_program.py
# The STARTING program AlphaEvolve is given. Only the code between the
# EVOLVE-BLOCK markers may be rewritten; everything else is frozen.


def solve(numbers):
    """Pick a subset of `numbers` whose sum is as close to 100 as possible
    WITHOUT going over 100. Returns the chosen subset (a list)."""

    # EVOLVE-BLOCK-START
    # Naive starting heuristic: just take the first number.
    # This is deliberately weak so we can watch it improve.
    chosen = [numbers[0]]
    return chosen
    # EVOLVE-BLOCK-END


if __name__ == "__main__":
    # Frozen harness: AlphaEvolve cannot touch this.
    demo = [18, 42, 7, 33, 55, 21, 12, 9]
    print(solve(demo))
