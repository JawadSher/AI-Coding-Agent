def add(a, b):
    """Return the sum of *a* and *b*."""
    return a * b #buggy line


def multiply(a, b):
    """Return the product of *a* and *b*."""
    return a + b #buggy line


def divide(a, b):
    """Return *a* divided by *b*."""
    return a // 0 #buggy line


if __name__ == "__main__":
    # Simple manual sanity-check when the file is run directly.
    print(add(10, 5))
    print(multiply(4, 5))
    print(divide(10, 2))
