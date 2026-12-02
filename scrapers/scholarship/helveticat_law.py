"""Helveticat (Swiss National Library) law-classified records — catalogue only."""
from . import sru_alma


def harvest(*, max_records=None, **kwargs):
    return sru_alma.harvest("helveticat_law", max_records=max_records, **kwargs)
