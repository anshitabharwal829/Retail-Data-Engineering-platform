"""Clean website events: raw/events → processed/events, rejected/events (phase B5).

Late events are valid: they happened when event_timestamp says, and arrived later (received_at).
They are kept as they are; received_at is not cleaned or checked against the time window.
"""

from pipeline.cleaning.base_cleaner import BaseCleaner, Rule


class EventsCleaner(BaseCleaner):
    dataset = "events"
    key_columns = ("event_id",)
    timestamp_columns = ("event_timestamp", "updated_at")

    def rules(self) -> list[Rule]:
        return [self.malformed(), self.null_keys(), self.bad_types(), self.bad_timestamps(),
                self.allowed("event_type", "R13", "INVALID_EVENT_TYPE"),
                self.other_allowed(exclude=("event_type",)), self.required()]
