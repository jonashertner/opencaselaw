"""swisscovery (SLSP) law-classified Swiss publications — catalogue only."""
from . import sru_alma


def harvest(*, max_records=None, **kwargs):
    return sru_alma.harvest("swisscovery_law", max_records=max_records, **kwargs)
