"""
VYOM Tests – Calculator module
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from backend.modules.calculator import CalculatorModule


class TestCalculator:
    def test_addition(self):
        assert CalculatorModule.evaluate('2 + 3') == '5'

    def test_subtraction(self):
        assert CalculatorModule.evaluate('10 - 4') == '6'

    def test_multiplication(self):
        assert CalculatorModule.evaluate('3 * 7') == '21'

    def test_division(self):
        result = CalculatorModule.evaluate('10 / 4')
        assert '2.5' in result

    def test_power_caret(self):
        assert CalculatorModule.evaluate('2 ^ 8') == '256'

    def test_power_double_star(self):
        assert CalculatorModule.evaluate('2 ** 10') == '1024'

    def test_parentheses(self):
        assert CalculatorModule.evaluate('(2 + 3) * 4') == '20'

    def test_modulo(self):
        assert CalculatorModule.evaluate('17 % 5') == '2'

    def test_floor_division(self):
        assert CalculatorModule.evaluate('17 // 5') == '3'

    def test_sqrt_function(self):
        result = CalculatorModule.evaluate('sqrt(144)')
        assert result == '12'

    def test_abs_function(self):
        assert CalculatorModule.evaluate('abs(-15)') == '15'

    def test_round_function(self):
        assert CalculatorModule.evaluate('round(3.7)') == '4'

    def test_pi_constant(self):
        result = float(CalculatorModule.evaluate('pi'))
        assert abs(result - 3.14159) < 0.001

    def test_nested_expression(self):
        # sqrt(16 + 9 + 7) = sqrt(32) ≈ 5.65685
        result = CalculatorModule.evaluate('sqrt(2 ** 4 + 3 ** 2 + 7)')
        assert float(result) > 5.6 and float(result) < 5.7

    def test_zero_division(self):
        result = CalculatorModule.evaluate('1 / 0')
        assert 'Error' in result or 'Division' in result

    def test_invalid_expression(self):
        result = CalculatorModule.evaluate('open("/etc/passwd")')
        assert 'Error' in result

    def test_import_blocked(self):
        result = CalculatorModule.evaluate('__import__("os").system("dir")')
        assert 'Error' in result

    def test_negative_number(self):
        assert CalculatorModule.evaluate('-5 + 10') == '5'

    def test_large_number(self):
        result = CalculatorModule.evaluate('1000000 * 1000000')
        assert '1000000000000' in result or '1e+12' in result
