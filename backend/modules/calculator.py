"""
VYOM Calculator – safe math evaluation using AST (no eval).
"""
import ast
import operator
import math


SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

SAFE_FUNCTIONS = {
    'sqrt': math.sqrt,
    'abs': abs,
    'round': round,
    'sin': math.sin,
    'cos': math.cos,
    'tan': math.tan,
    'log': math.log,
    'log10': math.log10,
    'ceil': math.ceil,
    'floor': math.floor,
    'pi': math.pi,
    'e': math.e,
}


class CalculatorModule:

    @staticmethod
    def evaluate(expression: str) -> str:
        """Safely evaluate a mathematical expression string."""
        try:
            # Clean up expression
            expr = expression.strip()
            expr = expr.replace('^', '**')  # Allow ^ for power

            # Parse to AST
            tree = ast.parse(expr, mode='eval')
            result = CalculatorModule._eval_node(tree.body)

            # Format result
            if isinstance(result, float):
                if result == int(result):
                    return str(int(result))
                return f"{result:.6g}"
            return str(result)
        except ZeroDivisionError:
            return "Error: Division by zero"
        except Exception as e:
            return f"Error: Cannot evaluate '{expression}'"

    @staticmethod
    def _eval_node(node):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return node.value
            raise ValueError("Unsupported constant type")
        elif isinstance(node, ast.Name):
            if node.id in SAFE_FUNCTIONS:
                return SAFE_FUNCTIONS[node.id]
            raise ValueError(f"Unknown name: {node.id}")
        elif isinstance(node, ast.BinOp):
            op_type = type(node.op)
            if op_type not in SAFE_OPERATORS:
                raise ValueError(f"Unsupported operator: {op_type}")
            left = CalculatorModule._eval_node(node.left)
            right = CalculatorModule._eval_node(node.right)
            return SAFE_OPERATORS[op_type](left, right)
        elif isinstance(node, ast.UnaryOp):
            op_type = type(node.op)
            if op_type not in SAFE_OPERATORS:
                raise ValueError(f"Unsupported unary op: {op_type}")
            operand = CalculatorModule._eval_node(node.operand)
            return SAFE_OPERATORS[op_type](operand)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in SAFE_FUNCTIONS:
                func = SAFE_FUNCTIONS[node.func.id]
                if callable(func):
                    args = [CalculatorModule._eval_node(a) for a in node.args]
                    return func(*args)
            raise ValueError("Unsupported function call")
        else:
            raise ValueError(f"Unsupported AST node: {type(node)}")
