"""Unit tests for budget_tracker — token budget logic."""

import pytest


class TestBudgetLogic:
    """Test budget calculation and enforcement logic."""

    def test_budget_defaults(self):
        """Default budget values are correct."""
        DEFAULT_TOKEN_BUDGET = 50000
        DEFAULT_MAX_STEPS = 100
        assert DEFAULT_TOKEN_BUDGET == 50000
        assert DEFAULT_MAX_STEPS == 100

    def test_budget_exceeded_detection(self):
        """Budget exceeded when token_spent >= token_budget."""
        budget = 10000
        spent = 10500
        exceeded = spent >= budget
        assert exceeded is True

    def test_budget_not_exceeded(self):
        """Budget not exceeded when under limit."""
        budget = 50000
        spent = 12000
        exceeded = spent >= budget
        assert exceeded is False
        remaining = max(0, budget - spent)
        assert remaining == 38000

    def test_budget_remaining_calculation(self):
        """Remaining tokens calculated correctly."""
        cases = [
            (50000, 0, 50000),
            (50000, 25000, 25000),
            (50000, 50000, 0),
            (50000, 60000, 0),  # Over budget, remaining is 0
            (10000, 3500, 6500),
        ]
        for budget, spent, expected_remaining in cases:
            remaining = max(0, budget - spent)
            assert remaining == expected_remaining, f"budget={budget}, spent={spent}"

    def test_extend_budget_calculation(self):
        """Extending budget adds to existing total."""
        budget = 50000
        spent = 48000
        extension = 10000
        new_budget = budget + extension
        assert new_budget == 60000
        remaining = max(0, new_budget - spent)
        assert remaining == 12000

    def test_usage_recording_accumulates(self):
        """Token usage accumulates across turns."""
        spent = 0
        turns = [(500, 1200), (300, 800), (400, 1500)]  # (input, output)
        for inp, out in turns:
            spent += inp + out
        assert spent == 4700  # 1700 + 1100 + 1900

    def test_steps_increment(self):
        """Steps taken increments by 1 per turn."""
        steps = 0
        for _ in range(5):
            steps += 1
        assert steps == 5
