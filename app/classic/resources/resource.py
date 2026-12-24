from pathlib import Path


def file(name):
    return Path(__file__).resolve().parent / name
