def add(a, b):
    """Return the sum of *a* and *b*.

    The original implementation used subtraction, which caused incorrect
    results for every call.
    """
    return a + b


def multiply(a, b):
    """Return the product of *a* and *b*.

    The original code added the operands, which is a clear logic bug.
    """
    return a * b


def divide(a, b):
    """Return *a* divided by *b*.

    * If *b* is ``0`` a ``ValueError`` is raised with a clear message instead of
      the ambiguous ``ZeroDivisionError`` that would arise from the original
      ``a / 0`` expression.
    * The function now uses the supplied ``b`` as the divisor.
    """
    if b == 0:
        raise ValueError("Division by zero is undefined")
    return a / b


if __name__ == "__main__":
    # Simple manual sanity-check when the file is run directly.
    print(add(10, 5))
    print(multiply(4, 5))
    print(divide(10, 2))
