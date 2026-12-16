def add(a, b):
    """Return the sum of *a* and *b*."""
    return a + b  # corrected implementation


def multiply(a, b):
    """Return the product of *a* and *b*."""
    return a * b  # corrected implementation


def divide(a, b):
    """Return *a* divided by *b*.

    Raises:
        ValueError: If *b* is zero.
    """
    if b == 0:
        raise ValueError("Division by zero is not allowed.")
    return a / b  # corrected implementation (true division)


if __name__ == "__main__":
    # Simple manual sanity-check when the file is run directly.
    print(add(10, 5))
    print(multiply(4, 5))
    print(divide(10, 2))
