import python  # noqa
import looker  # noqa
import matplotlib  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
