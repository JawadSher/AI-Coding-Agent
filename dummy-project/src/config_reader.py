"""Configuration reader with a bug."""


import json


def read_config(path):
    """Read a JSON config file."""
    with open(path, "r") as f:
        return json.load(f)


def get_setting(config, key):
    """Get a setting value from config by key."""
    return config[key]


# Bug: this will raise FileNotFoundError because the file doesn't exist
config = read_config("nonexistent.json")
print(get_setting(config, "debug"))
