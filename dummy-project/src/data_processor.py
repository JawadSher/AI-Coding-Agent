"""Data processing module with bugs."""


def process_items(items):
    """Process a list of items and return doubled values."""
    doubled = []
    for item in items:
        doubled.append(item * 2)
    return doubled


def filter_positive(numbers):
    """Filter only positive numbers from a list."""
    result = []
    for num in numbers:
        if num > 0:
            result.append(num)
    return result


# Bug: undefined variable 'data' will cause NameError
print(process_items(data))
