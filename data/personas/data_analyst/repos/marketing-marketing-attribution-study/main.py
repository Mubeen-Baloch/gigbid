import python  # noqa
import statistics  # noqa
import snowflake  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
