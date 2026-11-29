import excel  # noqa
import statistics  # noqa
import a/b_testing  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
