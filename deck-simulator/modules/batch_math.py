"""The averages and margins of error behind the sims' answers.

Each sim's games are played in batches with their own seeds. The answer is
worked out from the batches' averaged results, and how much the batches
disagree gives its margin of error. A batch's results are a list: what each
game-playing call returned, in the order the calls were made.

Typical use:

    averaged = batch_math.combine([first_batch, second_batch])
    margin = batch_math.margin([26.1, 26.4, 25.9])
"""

import math
import statistics
from typing import Any

# Where an averaged result keeps the batches it's the average of.
BATCHES = "batches"

# Two-sided 95% t values by degrees of freedom (batches minus one); a
# handful of batches needs a wider margin than the normal 1.96.
T_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
    8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160,
    14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093,
    20: 2.086, 25: 2.060, 30: 2.042, 40: 2.021, 60: 2.000, 120: 1.980,
}  # fmt: skip


def average(results: list[Any]) -> Any:
    """Averages the batches' results, number by number.

    Dicts are averaged key by key and lists item by item; a value that isn't
    a number (a name, None) is the first batch's.
    """
    first = results[0]
    if isinstance(first, dict):
        return {
            key: average([result[key] for result in results if key in result])
            for key in first
        }
    if isinstance(first, (list, tuple)) and all(
        isinstance(result, (list, tuple)) and len(result) == len(first)
        for result in results
    ):
        return type(first)(
            average(list(items)) for items in zip(*results, strict=True)
        )
    numbers = [
        result
        for result in results
        if isinstance(result, (int, float)) and not isinstance(result, bool)
    ]
    if not numbers or isinstance(first, (bool, str)):
        return first
    return sum(numbers) / len(numbers)


def margin(values: list[Any]) -> float | None:
    """Returns the 95% margin of error of the batches' mean value."""
    numbers = [value for value in values if isinstance(value, (int, float))]
    if len(numbers) < 2 or len(numbers) != len(values):
        return None
    degrees = len(numbers) - 1
    t_value = next((T_95[df] for df in sorted(T_95) if df >= degrees), 1.96)
    return t_value * statistics.stdev(numbers) / math.sqrt(len(numbers))


def combine(batches: list[list[Any]]) -> list[Any]:
    """Averages each game-playing call's results across the batches.

    A game summary also keeps each batch's own, under BATCHES, so a question
    can say how far luck moves any number in it.
    """
    if len(batches) == 1:
        return batches[0]
    combined = []
    for results in zip(*batches, strict=True):
        averaged = average(list(results))
        if isinstance(averaged, dict):
            averaged[BATCHES] = list(results)
        combined.append(averaged)
    return combined
