"""Utility functions with a syntax error."""


def greet(name):
    """Return a greeting message."""
    return f"Hello, {name}"


def format_name(first, last):
    """Format a full name."""
    return f"{first.strip()} {last.strip()}"


# Bug: missing closing parenthesis - syntax error
def broken_function(x
    return x + 1
