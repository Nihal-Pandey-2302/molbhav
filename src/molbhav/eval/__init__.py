"""Evaluation lane: scorers, judges, held-back measurement sets, the hold-out 2 pipeline and the F3 gate.

Everything here reads finished run files and writes under bench/results/; nothing imports the agent's decision code
and nothing in src imports this package except the CLI wiring and the shared spend ledger.
"""
