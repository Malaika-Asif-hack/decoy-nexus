"""Tunable constants shared by the whole project."""

DECOY_BUDGET = 2          # default number of decoys the defender may place

# Scoring weights (defender objective)
# Preventing a compromise matters more than catching an attacker, so a
# compromise is penalised 1.5x the reward for a capture. A missing route is a
# mild penalty (the attacker was neither caught nor successful). Every decoy
# has a small cost, which matters when the budget is allowed to vary.
W_CAPTURE = 100
W_COMPROMISE = -150
W_NO_ROUTE = -10
W_DECOY_COST = -5
