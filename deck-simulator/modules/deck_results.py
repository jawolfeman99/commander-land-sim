"""What one check of a deck found: all that its pages are drawn from.

analyze.py fills in a DeckResults as it checks a deck. results.py saves it in
the deck's folder and reads it back, and every page and section is drawn from
one, so a new fact about a deck goes here and nowhere in between.

Typical use:

    commanders = found.profile["commander_names"]
    details = ramp.QUESTION.details_in(found.by_folder)
"""

import dataclasses

from modules import classify, decklist, legality, rule_check, sim_rows


@dataclasses.dataclass
class DeckResults:
    """Everything one check of a deck found.

    Attributes:
        source: The deck's file or link, or "pasted list".
        short_name: What to call a deck with no name and no commander.
        commander: The commander name(s) as listed.
        listing: The deck by card type, with its own name and address.
        entries: How the sims count each card (classify.build).
        profile: The deck's counts, as the sims play it.
        checked: The rules it breaks (rule_check.check).
        legal: Its banned cards and bracket, or None without the lists.
        rows: Each sim's row (run_sims.run_all), or None if none were run.
    """

    source: str
    short_name: str
    commander: list[str]
    listing: decklist.Decklist
    entries: list[classify.Entry]
    profile: classify.Profile
    checked: rule_check.RuleCheck
    legal: legality.Result | None
    rows: list[sim_rows.Row] | None = None

    @property
    def title(self) -> str:
        """Names the deck: its own name, its commander's or its file's."""
        return (
            self.listing.name
            or " and ".join(self.profile.get("commander_names", []))
            or self.short_name
        )

    @property
    def by_folder(self) -> sim_rows.Rows:
        """Each sim's row by its folder; none if no sims were run."""
        return {row["folder"]: row for row in self.rows or []}

    @property
    def missed(self) -> list[str]:
        """What your commander does that can put the sims' advice off."""
        return self.profile.get("commander_missed", [])
