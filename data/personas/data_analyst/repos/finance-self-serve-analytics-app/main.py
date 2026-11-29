import pandas  # noqa
import sql  # noqa
import jupyter  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
